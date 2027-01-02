//! Fixed public settings, hand-size rules, trigger multipliers, leveler bands, creature-type removal, land types, and experience.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod ascend;
pub mod combat_assignment;
pub mod exert;
pub mod prohibitions_static_ascend_init;
pub mod turn_step_skip;
pub mod untap;

pub mod characteristic_definition;
pub mod legend;
pub mod nonowner;
pub mod prohibitions;
pub mod trigger_participation;

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    exact_u64, is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{
    lower_modifier_keywords, lower_public_condition_ext, lower_public_query,
};

use np_card_program::artifacts::{
    AbilityKind, CardType, CounterProhibitionRule, HandSizeScope, LegendRuleExemption,
    TriggerMultiplierPredicate,
};
use np_card_program::artifacts::continuous::{
    AttachedFormChange, ContinuousModifier, LevelerBand, LevelerBands,
    QualifiedContinuousModifier, RecipientBinding, StationSymbol, StationSymbols,
};
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::quantity::{
    PublicCondition, QuantityModifier, QueryDomain, QueryQuantity, QueryReduction,
};
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;

use super::{
    CAP_BASIC_LAND_TYPE_ADDITION, CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS,
    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION, CAP_CONDITIONAL_TYPE_REMOVAL,
    CAP_CONTROLLER_EXPERIENCE, CAP_FIXED_ANTHEM, CAP_FIXED_HAND_SIZE_ADJUSTMENT,
    CAP_FIXED_SETTING, CAP_LEVELER_BANDS, CAP_QTY_CONTROLLER_EXPERIENCE, CAP_UNLIMITED_HAND_SIZE,
    EVENT_CONTINUOUS, EVENT_EVALUATE, HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS,
    HANDLER_COMPONENT_SCOPE, HANDLER_CONDITIONAL_TYPE_REMOVAL, HANDLER_CONTROLLER_EXPERIENCE,
    HANDLER_FIXED_SETTING_V1, HANDLER_FIXED_SETTING_V2, HANDLER_LEVELER_BANDS,
};
use super::common::{
    ATTACHMENT_MODIFIER_KEYS, ContinuousQualifiers, bare_creature_predicate, build_envelope,
    empty_modifier, has_exact_keys, is_attached_source, parse_controller_or_owner,
    require_capabilities,
    require_handler, require_static_shell, source_face_types,
};
use super::attachment::{parse_form_changes_and_grants, require_attachment_defaults};

pub fn lower_opponent_base_toughness(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler, "continuous.characteristics.fixed-opponent-base-toughness.v1", 1,
        EVENT_EVALUATE, &["event", "handler_id", "schema_version", "predicate", "toughness"],
    )?;
    require_capabilities(ability, &[CAP_FIXED_SETTING, "continuous.characteristics.fixed_opponent_base_toughness"])?;
    let value = exact_i32(&map["toughness"], "fixed opponent base toughness")?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"], Some(&[Zone::Battlefield]), Some(ControllerRelation::Opponent),
        Some(false), ctx.schema_version, true, false, false,
    )?;
    if ctx.schema_version < 6 || value != 1
        || predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::Opponent, ..ObjectPredicate::default()
        })
    {
        return Err(LoweringError::native("fixed opponent setting requires base toughness one on all opposing creatures"));
    }
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate },
        empty_modifier(),
        ContinuousQualifiers {
            form_changes: vec![AttachedFormChange::SetBaseToughness { base_toughness: value }],
            ..ContinuousQualifiers::default()
        },
    )
}

pub fn lower_aura_count_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::quantity::ConditionSubject;
    let map = require_handler(handler, "continuous.characteristics.fixed-aura-count-setting.v3", 3,
        EVENT_EVALUATE, &["event","schema_version","handler_id","target","modifier","source_condition"])?;
    require_capabilities(ability, &[CAP_FIXED_SETTING, "continuous.characteristics.fixed_public_state"])?;
    let target = has_exact_keys(&map["target"], &["kind","predicate","controller","exclude_source"],
        "Aura band source setting")?;
    if ctx.schema_version < 6 || target["kind"] != "source" || !target["controller"].is_null()
        || target["exclude_source"].as_bool() != Some(false)
        || !source_face_types(ctx)?.0.iter().any(|t| t == "creature")
    {
        return Err(LoweringError::native("Aura band requires the source creature"));
    }
    let guard = lower_public_condition_ext(&map["source_condition"], ctx.schema_version, false)?;
    let aura_count = |quantity: &QueryQuantity| {
        quantity.domain == QueryDomain::AttachedToSource && quantity.reduction == QueryReduction::Count
            && [ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment], subtypes_all: vec!["aura".into()],
                ..ObjectPredicate::default()
            }, ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Enchantment], subtypes_any: vec!["aura".into()],
                ..ObjectPredicate::default()
            }].contains(&quantity.predicate)
    };
    let has_bound = match guard {
        PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum } =>
            minimum > 0 && aura_count(&quantity),
        PublicCondition::All { conditions } => matches!(conditions.as_slice(), [
            PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum },
            PublicCondition::QuantityAtMost { quantity: upper, maximum }
        ] if minimum == maximum && *minimum > 0 && quantity == upper && aura_count(quantity)),
        _ => false,
    };
    if !has_bound {
        return Err(LoweringError::native("Aura band must count only Auras attached to its exact source"));
    }
    let mut normalized = map.clone();
    normalized.insert("handler_id".into(), HANDLER_FIXED_SETTING_V2.into());
    normalized.insert("schema_version".into(), Value::from(2));
    lower_fixed_setting(
        ctx,
        ability,
        &Value::Object(normalized),
        true,
        is_attached_source_fn,
        is_fragment_marker_label,
        lower_granted_activated,
        lower_granted_triggered,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn lower_fixed_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_v2: bool,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
    is_fragment_marker_label: crate::IsFragmentMarkerLabelFn<'_>,
    lower_granted_activated: crate::LowerGrantedFragmentFn<'_>,
    lower_granted_triggered: crate::LowerGrantedFragmentFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "fixed public characteristic setting requires schema-v6",
        ));
    }
    let map = if is_v2 {
        require_handler(
            handler,
            HANDLER_FIXED_SETTING_V2,
            2,
            EVENT_EVALUATE,
            &[
                "handler_id",
                "schema_version",
                "event",
                "source_condition",
                "target",
                "modifier",
            ],
        )?
    } else {
        require_handler(
            handler,
            HANDLER_FIXED_SETTING_V1,
            1,
            EVENT_EVALUATE,
            &[
                "handler_id",
                "schema_version",
                "event",
                "target",
                "modifier",
            ],
        )?
    };
    require_capabilities(ability, &[CAP_FIXED_SETTING])?;
    let condition = if is_v2 && !map["source_condition"].is_null() {
        Some(lower_public_condition_ext(
            &map["source_condition"],
            ctx.schema_version,
            false,
        )?)
    } else {
        None
    };

    let target = has_exact_keys(
        &map["target"],
        &["kind", "controller", "predicate", "exclude_source"],
        "unsupported fixed public setting target",
    )?;
    let target_kind = exact_str(&target["kind"], "target.kind")?;
    let exclude_source = exact_bool(&target["exclude_source"], "target.exclude_source")?;
    let predicate = match target_kind {
        "source" => {
            if !target["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "source fixed setting cannot carry controller or exclude_source",
                ));
            }
            let (face_types, _) = source_face_types(ctx)?;
            if face_types
                .iter()
                .any(|t| matches!(t.as_str(), "instant" | "sorcery"))
                && !face_types.iter().any(|t| {
                    matches!(
                        t.as_str(),
                        "artifact" | "battle" | "creature" | "enchantment" | "land" | "planeswalker"
                    )
                })
            {
                return characteristic_definition::lower_colorless_spell(ctx, ability, map, target, is_v2);
            }
            bare_creature_predicate()
        }
        "attached" => {
            if !is_attached_source(ctx, is_attached_source_fn)? || !target["controller"].is_null() || exclude_source {
                return Err(LoweringError::native(
                    "attached fixed setting requires an attachment source without controller overrides",
                ));
            }
            lower_object_predicate_ext(
                &target["predicate"],
                Some(&[Zone::Battlefield]),
                Some(ControllerRelation::Any),
                Some(false),
                ctx.schema_version,
                true,
                false,
                false,
            )?
        }
        "fixed_query" => {
            let ctrl_raw = exact_str(&target["controller"], "target.controller")?;
            let (controller, owner) = parse_controller_or_owner(ctrl_raw)?;
            let mut predicate = lower_object_predicate_ext(
                &target["predicate"],
                Some(&[Zone::Battlefield]),
                Some(controller),
                Some(exclude_source),
                ctx.schema_version,
                true,
                false,
                false,
            )?;
            if let Some(owner_rel) = owner {
                predicate.owner = Some(owner_rel);
            }
            predicate
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported fixed public setting target kind {other:?}"
            )));
        }
    };
    let recipients = match target_kind {
        "source" => RecipientBinding::SourceObject { predicate },
        "attached" => RecipientBinding::AttachedObject { predicate },
        "fixed_query" => RecipientBinding::Battlefield { predicate },
        _ => unreachable!(),
    };

    let mod_map = has_exact_keys(
        &map["modifier"],
        ATTACHMENT_MODIFIER_KEYS,
        "unsupported fixed public setting modifier",
    )?;
    require_attachment_defaults(
        mod_map,
        &[
            "base_power",
            "base_toughness",
            "color_operations",
            "remove_abilities",
            "remove_all_abilities",
            "type_operations",
        ],
        "fixed public setting carries unsupported modifier operand",
    )?;
    let (power, toughness, keywords, protection, granted_abilities, form_changes) =
        parse_form_changes_and_grants(
            mod_map,
            ctx.schema_version,
            is_fragment_marker_label,
            lower_granted_activated,
            lower_granted_triggered,
        )?;
    // A Vehicle can receive the keyword before it becomes a creature.
    // Keep the layer 7 grant independently scoped to creature incarnations.
    if let RecipientBinding::AttachedObject { predicate } = &recipients
        && predicate == &(ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
        && (power != 0 || toughness != 0) && !keywords.is_empty()
        && form_changes.is_empty() && protection.is_empty() && granted_abilities.is_empty()
        && !is_v2 && condition.is_none()
        && ctx.program.abilities.iter().any(|other| {
            ctx.is_current_face(other) && other.target_schema.as_ref().is_some_and(|target| {
                target.get("characteristic_forms_any") == Some(&serde_json::json!([
                    {"subtypes_any":[], "supertypes_any":[], "types_all":["creature"]},
                    {"subtypes_any":["vehicle"], "supertypes_any":[], "types_all":[]}
                ]))
            }) && other.handlers.iter().any(|h| {
                h.get("handler_id").and_then(Value::as_str) == Some("ability.static.enchant.typed.v2")
            })
        })
    {
        let stats = super::common::qualified_from_parts(
            ContinuousModifier {
                recipients: RecipientBinding::AttachedObject { predicate: bare_creature_predicate() },
                modifier: Modifier { power, toughness, ..empty_modifier() },
            },
            ContinuousQualifiers::default(),
        );
        let grant = super::common::qualified_from_parts(
            ContinuousModifier {
                recipients,
                modifier: Modifier { keywords, ..empty_modifier() },
            },
            ContinuousQualifiers::default(),
        );
        let modifiers = vec![stats, grant];
        QualifiedContinuousModifier::validate_group(&modifiers, ctx.schema_version)
            .map_err(|e| LoweringError::native(e.to_string()))?;
        return Ok(AbilityKind::QualifiedContinuousGroup { modifiers });
    }
    if form_changes.is_empty()
        && power == 0
        && toughness == 0
        && keywords.is_empty()
        && protection.is_empty()
        && granted_abilities.is_empty()
    {
        return Err(LoweringError::native(
            "fixed public setting modifier has no operations",
        ));
    }
    build_envelope(
        ctx,
        recipients,
        Modifier {
            granted_abilities: Vec::new(),
            power,
            toughness,
            keywords,
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        ContinuousQualifiers {
            condition,
            protection,
            granted_abilities,
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn lower_unlimited_hand_size(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "spec"],
        "unlimited hand size requires its exact continuous source",
    )?;
    require_capabilities(ability, &[CAP_UNLIMITED_HAND_SIZE])?;
    let spec = &map["spec"];
    if spec == &serde_json::json!({"schema_version": 1}) {
        return Ok(AbilityKind::UnlimitedHandSize);
    }
    if schema_version >= 6
        && spec == &serde_json::json!({"schema_version": 2, "player_scope": "all_players"})
    {
        return Ok(AbilityKind::UnlimitedHandSizeAllPlayers);
    }
    Err(LoweringError::native(
        "unlimited hand size requires its exact continuous source",
    ))
}


pub fn lower_fixed_hand_size_adjustment(
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "spec"],
        "fixed hand size adjustment requires its exact continuous source",
    )?;
    let spec = has_exact_keys(
        &map["spec"],
        &["amount", "player_scope", "schema_version"],
        "fixed hand size adjustment spec requires exact keys",
    )?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "fixed hand size adjustment requires spec.schema_version == 1",
        ));
    }
    let amount = spec["amount"].as_i64().ok_or_else(|| {
        LoweringError::native("fixed hand size adjustment amount must be an integer")
    })?;
    if amount == 0 {
        return Err(LoweringError::native(
            "fixed hand size adjustment amount must be non-zero",
        ));
    }
    let player_scope = match exact_str(&spec["player_scope"], "hand_size_adjustment.player_scope")?
    {
        "controller" => HandSizeScope::Controller,
        "opponents" => HandSizeScope::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported fixed hand size adjustment player_scope {other:?}"
            )));
        }
    };
    require_capabilities(ability, &[CAP_FIXED_HAND_SIZE_ADJUSTMENT])?;
    Ok(AbilityKind::HandSizeAdjustment {
        delta: amount,
        player_scope,
    })
}


pub fn lower_trigger_multiplier(handler: &Value) -> LoweringResult<AbilityKind> {
    let map = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "fragment"],
        "trigger multiplier requires its exact continuous handler",
    )?;
    if exact_str(&map["event"], "trigger_multiplier.event")? != "continuous" {
        return Err(LoweringError::native(
            "trigger multiplier requires event == \"continuous\"",
        ));
    }
    let fragment = has_exact_keys(
        &map["fragment"],
        &["kind", "value"],
        "trigger multiplier fragment requires exact keys",
    )?;
    if exact_str(&fragment["kind"], "trigger_multiplier.fragment.kind")? != "trigger_multiplier" {
        return Err(LoweringError::native(
            "trigger multiplier requires fragment.kind == \"trigger_multiplier\"",
        ));
    }
    let value = has_exact_keys(
        &fragment["value"],
        &[
            "additional_count",
            "exclude_self",
            "predicate",
            "schema_version",
        ],
        "trigger multiplier value requires exact keys",
    )?;
    if !is_version_one(&value["schema_version"]) {
        return Err(LoweringError::native(
            "trigger multiplier requires value.schema_version == 1",
        ));
    }
    let additional_count = value["additional_count"]
        .as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .filter(|&n| (1..=16).contains(&n))
        .ok_or_else(|| {
            LoweringError::native("trigger multiplier additional_count must be in 1..=16")
        })?;
    let exclude_self = value["exclude_self"].as_bool().ok_or_else(|| {
        LoweringError::native("trigger multiplier exclude_self must be a boolean")
    })?;
    let predicate = match exact_str(&value["predicate"], "trigger_multiplier.predicate")? {
        "another_creature_of_chosen_type" => {
            TriggerMultiplierPredicate::AnotherCreatureOfChosenType
        }
        "artifact_or_creature_enters" => TriggerMultiplierPredicate::ArtifactOrCreatureEnters,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported trigger multiplier predicate {other:?}"
            )));
        }
    };
    Ok(AbilityKind::TriggerMultiplier {
        additional_count,
        exclude_self,
        predicate,
    })
}


fn parse_leveler_band(raw: &Value, schema_version: u16) -> LoweringResult<LevelerBand> {
    let map = has_exact_keys(
        raw,
        &[
            "minimum_level",
            "maximum_level",
            "power",
            "toughness",
            "keywords",
            "semantic_keys",
        ],
        "unsupported leveler band entry",
    )?;
    let minimum_level = exact_u32(&map["minimum_level"], "band.minimum_level")?;
    let maximum_level = match &map["maximum_level"] {
        Value::Null => None,
        v => Some(exact_u32(v, "band.maximum_level")?),
    };
    let power = exact_i32(&map["power"], "band.power")?;
    let toughness = exact_i32(&map["toughness"], "band.toughness")?;
    let keywords = lower_modifier_keywords(&map["keywords"], schema_version)?;
    let raw_keys = map["semantic_keys"]
        .as_array()
        .ok_or_else(|| LoweringError::native("band.semantic_keys must be an array"))?;
    let mut semantic_keys = Vec::with_capacity(raw_keys.len());
    for entry in raw_keys {
        semantic_keys.push(exact_str(entry, "band.semantic_keys[]")?.to_string());
    }
    let band = LevelerBand {
        minimum_level,
        maximum_level,
        power,
        toughness,
        keywords,
        semantic_keys,
    };
    band.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(band)
}


pub fn lower_leveler_bands(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("leveler-bands-v1 requires schema-v6"));
    }
    require_static_shell(ability, EVENT_EVALUATE)?;
    require_capabilities(ability, &[CAP_LEVELER_BANDS])?;

    let mut band_handler: Option<&Map<String, Value>> = None;
    for handler in &ability.handlers {
        let id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("leveler handler missing handler_id"))?;
        match id {
            HANDLER_LEVELER_BANDS => {
                if band_handler.is_some() {
                    return Err(LoweringError::native(
                        "leveler-bands-v1 requires a single band handler descriptor",
                    ));
                }
                band_handler = Some(require_handler(
                    handler,
                    HANDLER_LEVELER_BANDS,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "bands"],
                )?);
            }
            HANDLER_COMPONENT_SCOPE => {
                let _ = require_handler(
                    handler,
                    HANDLER_COMPONENT_SCOPE,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "fragment"],
                )?;
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unexpected sibling handler {other:?} in leveler-bands-v1"
                )));
            }
        }
    }

    let map = band_handler.ok_or_else(|| {
        LoweringError::native("leveler-bands ability is missing its band handler descriptor")
    })?;
    let bands_arr = map["bands"]
        .as_array()
        .ok_or_else(|| LoweringError::native("leveler-bands bands must be an array"))?;
    if bands_arr.len() != 2 {
        return Err(LoweringError::native(
            "leveler-bands-v1 requires exactly two bands",
        ));
    }
    let lower = parse_leveler_band(&bands_arr[0], ctx.schema_version)?;
    let upper = parse_leveler_band(&bands_arr[1], ctx.schema_version)?;
    let leveler_bands = LevelerBands {
        bands: [lower, upper],
    };
    leveler_bands
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;

    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            leveler_bands: Some(leveler_bands),
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn lower_conditional_creature_type_removal(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "conditional creature type removal requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_CONDITIONAL_TYPE_REMOVAL,
        1,
        EVENT_EVALUATE,
        &["event", "handler_id", "schema_version", "source_condition"],
    )?;
    let sc = map["source_condition"].as_object().ok_or_else(|| {
        LoweringError::native(
            "conditional creature type removal source_condition must be an object",
        )
    })?;
    let kind = exact_str(
        sc.get("kind").unwrap_or(&Value::Null),
        "source_condition.kind",
    )?;
    if kind == "public_fact_at_least" {
        return Err(LoweringError::native(
            "impending conditional creature type removal awaits an impending cast-state primitive",
        ));
    }
    if kind != "query_count_at_most" {
        return Err(LoweringError::native(format!(
            "unsupported conditional creature type removal source_condition kind {kind:?}"
        )));
    }
    let sc_obj = has_exact_keys(
        &map["source_condition"],
        &[
            "amount",
            "counter_name",
            "kind",
            "predicate",
            "quantity",
            "schema_version",
        ],
        "unsupported conditional creature type removal source_condition",
    )?;
    if exact_u64(&sc_obj["schema_version"], "source_condition.schema_version")? != 2
        || !sc_obj["counter_name"].is_null()
        || !sc_obj["predicate"].is_null()
    {
        return Err(LoweringError::native(
            "conditional creature type removal requires a schema-v2 query_count_at_most condition",
        ));
    }
    let maximum = exact_i32(&sc_obj["amount"], "source_condition.amount")?;
    if maximum < 0 {
        return Err(LoweringError::native(
            "conditional creature type removal threshold must be non-negative",
        ));
    }
    require_capabilities(ability, &[CAP_CONDITIONAL_TYPE_REMOVAL])?;
    let quantity = lower_public_query(&sc_obj["quantity"], ctx.schema_version)?;
    build_envelope(
        ctx,
        RecipientBinding::SourceObject {
            predicate: bare_creature_predicate(),
        },
        empty_modifier(),
        ContinuousQualifiers {
            condition: Some(PublicCondition::QuantityAtMost { quantity, maximum }),
            form_changes: vec![AttachedFormChange::RemoveCreature],
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn lower_basic_land_type_add_all_lands(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_BASIC_LAND_TYPE_ADD_ALL_LANDS,
        1,
        EVENT_EVALUATE,
        &["condition", "event", "handler_id", "modifier", "schema_version"],
    )?;
    require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADD_ALL_LANDS])?;
    let cond = has_exact_keys(
        &map["condition"],
        &["target_types_all"],
        "unsupported basic_land_type.add_all_lands condition",
    )?;
    let target_types = cond["target_types_all"].as_array().ok_or_else(|| {
        LoweringError::native("basic_land_type.add_all_lands target_types_all must be an array")
    })?;
    if target_types.len() != 1 || target_types[0].as_str() != Some("land") {
        return Err(LoweringError::native(
            "basic_land_type.add_all_lands requires exact target_types_all == [\"land\"]",
        ));
    }
    let modifier = has_exact_keys(
        &map["modifier"],
        &["basic_land_type"],
        "unsupported basic_land_type.add_all_lands modifier",
    )?;
    let name = exact_str(&modifier["basic_land_type"], "modifier.basic_land_type")?;
    let parsed = BasicLandType::parse(name).ok_or_else(|| {
        LoweringError::native(format!("unsupported basic land type {name:?}"))
    })?;
    build_envelope(
        ctx,
        RecipientBinding::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        },
        empty_modifier(),
        ContinuousQualifiers {
            form_changes: vec![AttachedFormChange::AddBasicLandTypes {
                basic_types: vec![parsed],
            }],
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn lower_controller_experience(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_CONTROLLER_EXPERIENCE,
        1,
        EVENT_EVALUATE,
        &["event", "handler_id", "schema_version", "scope"],
    )?;
    require_capabilities(
        ability,
        &[
            CAP_CONTROLLER_EXPERIENCE,
            CAP_QTY_CONTROLLER_EXPERIENCE,
            CAP_FIXED_ANTHEM,
        ],
    )?;
    let scope = exact_str(&map["scope"], "controller_experience.scope")?;
    let (recipients, power_per, toughness_per) = match scope {
        "source_power_toughness" => {
            let (types, _subtypes) = source_face_types(ctx)?;
            if !types.iter().any(|t| t == "creature") {
                return Err(LoweringError::native(
                    "source_power_toughness controller-experience modifier requires a creature source",
                ));
            }
            (
                RecipientBinding::SourceObject {
                    predicate: bare_creature_predicate(),
                },
                1,
                1,
            )
        }
        "controlled_creature_power" => (
            RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            1,
            0,
        ),
        other => {
            return Err(LoweringError::native(format!(
                "unsupported controller-experience scope {other:?}"
            )));
        }
    };
    let quantity = QueryQuantity {
        domain: QueryDomain::ControllerExperienceCounters,
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            quantity: Some(QuantityModifier {
                quantity,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}


pub fn lower_basic_land_type_addition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "basic land type addition requires schema-v6",
        ));
    }
    let env = has_exact_keys(
        handler,
        &["addition", "event", "handler_id", "schema_version"],
        "unsupported basic land type addition handler envelope",
    )?;
    let add_obj = env["addition"].as_object().ok_or_else(|| {
        LoweringError::native("basic land type addition payload must be an object")
    })?;
    let scope = exact_str(
        add_obj.get("scope").unwrap_or(&Value::Null),
        "basic_land_type.addition.scope",
    )?;
    let raw_types = add_obj
        .get("basic_types")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("basic_land_type.addition.basic_types must be an array")
        })?;
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "basic_land_type.addition.basic_types cannot be empty",
        ));
    }
    let mut basic_types = Vec::with_capacity(raw_types.len());
    for entry in raw_types {
        let name = exact_str(entry, "basic_land_type.addition.basic_types[]")?;
        let parsed = BasicLandType::parse(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported basic land type {name:?}"))
        })?;
        if basic_types.contains(&parsed) {
            return Err(LoweringError::native(format!(
                "duplicate basic land type {name:?}"
            )));
        }
        basic_types.push(parsed);
    }
    let (recipients, form_changes) = match scope {
        "all_lands" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported all_lands basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "controller_lands" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported controller_lands basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "attached_land" => {
            has_exact_keys(
                &env["addition"],
                &["basic_types", "scope"],
                "unsupported attached_land basic land type addition payload",
            )?;
            require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_ADDITION])?;
            if !is_attached_source(ctx, is_attached_source_fn)? {
                return Err(LoweringError::native(
                    "attached_land basic land type addition requires an admitted attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::AddBasicLandTypes { basic_types }],
            )
        }
        "controller_nontoken_creatures" => {
            let add_map = has_exact_keys(
                &env["addition"],
                &["basic_types", "schema_version", "scope"],
                "unsupported controller_nontoken_creatures basic land type addition payload",
            )?;
            if exact_u64(
                &add_map["schema_version"],
                "basic_land_type.addition.schema_version",
            )? != 2
            {
                return Err(LoweringError::native(
                    "controller_nontoken_creatures basic land type addition requires schema_version 2",
                ));
            }
            require_capabilities(
                ability,
                &[
                    CAP_BASIC_LAND_TYPE_ADDITION,
                    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION,
                ],
            )?;
            (
                RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        token: Some(false),
                        ..ObjectPredicate::default()
                    },
                },
                vec![
                    AttachedFormChange::AddCardType {
                        card_type: CardType::Land,
                    },
                    AttachedFormChange::AddBasicLandTypes { basic_types },
                ],
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported basic land type addition scope {other:?}"
            )));
        }
    };
    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients,
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: Vec::new(),
        form: None,
        form_changes,
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        station_symbols: None,
        control_change: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

pub const HANDLER_STATION_SYMBOLS: &str = "continuous.characteristics.station-symbols.v1";

fn parse_station_symbol(raw: &Value, schema_version: u16) -> LoweringResult<StationSymbol> {
    let map = has_exact_keys(
        raw,
        &[
            "minimum",
            "power",
            "toughness",
            "keywords",
            "semantic_keys",
        ],
        "unsupported station symbol entry",
    )?;
    let minimum = exact_u32(&map["minimum"], "symbol.minimum")?;
    let power = match &map["power"] {
        Value::Null => None,
        v => Some(exact_i32(v, "symbol.power")?),
    };
    let toughness = match &map["toughness"] {
        Value::Null => None,
        v => Some(exact_i32(v, "symbol.toughness")?),
    };
    let keywords = lower_modifier_keywords(&map["keywords"], schema_version)?;
    let raw_keys = map["semantic_keys"]
        .as_array()
        .ok_or_else(|| LoweringError::native("symbol.semantic_keys must be an array"))?;
    // Empty `semantic_keys` is valid (e.g. Synthesizer Labship base-stat/keyword threshold).
    let mut semantic_keys = Vec::with_capacity(raw_keys.len());
    for entry in raw_keys {
        let key = exact_str(entry, "symbol.semantic_keys[]")?;
        if key.trim().is_empty() {
            return Err(LoweringError::native(
                "symbol.semantic_keys[] must be non-empty strings",
            ));
        }
        semantic_keys.push(key.to_string());
    }
    let symbol = StationSymbol {
        minimum,
        power,
        toughness,
        keywords,
        semantic_keys,
    };
    symbol
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(symbol)
}

/// Lower `continuous.characteristics.station-symbols.v1` -> `AbilityKind::QualifiedContinuous`
/// carrying `StationSymbols` (schema-v6+, strictly fail-closed on pre-v6 and malformed siblings).
pub fn lower_station_symbols(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "station-symbols-v1 requires schema-v6",
        ));
    }
    require_static_shell(ability, EVENT_EVALUATE)?;

    let mut symbols_handler: Option<&Map<String, Value>> = None;
    for handler in &ability.handlers {
        let id = handler
            .get("handler_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("station-symbols handler missing handler_id"))?;
        match id {
            HANDLER_STATION_SYMBOLS => {
                if symbols_handler.is_some() {
                    return Err(LoweringError::native(
                        "station-symbols-v1 requires a single station-symbols handler descriptor",
                    ));
                }
                symbols_handler = Some(require_handler(
                    handler,
                    HANDLER_STATION_SYMBOLS,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "symbols"],
                )?);
            }
            HANDLER_COMPONENT_SCOPE => {
                let _ = require_handler(
                    handler,
                    HANDLER_COMPONENT_SCOPE,
                    1,
                    EVENT_EVALUATE,
                    &["handler_id", "schema_version", "event", "fragment"],
                )?;
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unexpected sibling handler {other:?} in station-symbols-v1"
                )));
            }
        }
    }

    let map = symbols_handler.ok_or_else(|| {
        LoweringError::native("station-symbols ability is missing its handler descriptor")
    })?;
    let raw_symbols = map["symbols"]
        .as_array()
        .ok_or_else(|| LoweringError::native("station-symbols `symbols` must be an array"))?;
    let mut symbols = Vec::with_capacity(raw_symbols.len());
    for entry in raw_symbols {
        symbols.push(parse_station_symbol(entry, ctx.schema_version)?);
    }
    let station_symbols = StationSymbols { symbols };
    station_symbols
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;

    let qualified = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            },
            modifier: empty_modifier(),
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: Vec::new(),
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        station_symbols: Some(station_symbols),
        control_change: None,
    };
    qualified
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous {
        modifier: qualified,
    })
}

/// Lower `ability.static.legend-rule-exemption.v1` -> `AbilityKind::LegendRuleExemption`
/// (schema-v6+, delegating exact envelope/predicate validation to `w8_static_rules`).
pub fn lower_legend_rule_exemption(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "legend-rule-exemption.v1 requires schema-v6",
        ));
    }
    let spec = legend::lower_legend_rule_exemption_v1(ctx, ability)?;
    let value = serde_json::to_value(&spec).map_err(|err| {
        LoweringError::native(format!("serialize legend-rule-exemption spec: {err}"))
    })?;
    let rule: LegendRuleExemption = serde_json::from_value(value).map_err(|err| {
        LoweringError::native(format!("convert legend-rule-exemption rule: {err}"))
    })?;
    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::LegendRuleExemption { rule })
}

/// Lower `ability.static.counter-prohibition.v1` -> `AbilityKind::CounterProhibition`
/// (schema-v6+, delegating exact envelope/relation validation to `w8_static_rules`).
pub fn lower_counter_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "counter-prohibition.v1 requires schema-v6",
        ));
    }
    let spec = prohibitions::lower_counter_prohibition_v1(ctx, ability)?;
    let value = serde_json::to_value(&spec).map_err(|err| {
        LoweringError::native(format!("serialize counter-prohibition spec: {err}"))
    })?;
    let rule: CounterProhibitionRule = serde_json::from_value(value).map_err(|err| {
        LoweringError::native(format!("convert counter-prohibition rule: {err}"))
    })?;
    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::CounterProhibition { rule })
}

pub const TEMPLATE_DAYBOUND_STATIC: &str = "daybound-static-v1";
pub const TEMPLATE_NIGHTBOUND_STATIC: &str = "nightbound-static-v1";
pub const CAP_DAY_NIGHT: &str = "card_form.day_night";

const DAYBOUND_COVERAGE: &[&str] = &[
    "activated_ability",
    "current_ability_fragment_required",
    "daybound",
    "daybound-and-nightbound",
    "generated_oracle_ir",
];

const NIGHTBOUND_COVERAGE: &[&str] = &[
    "activated_ability",
    "current_ability_fragment_required",
    "daybound-and-nightbound",
    "generated_oracle_ir",
    "nightbound",
];

fn has_exact_sorted_coverage(actual: &[String], expected: &[&str]) -> bool {
    if actual.len() != expected.len() {
        return false;
    }
    let mut sorted: Vec<&str> = actual.iter().map(String::as_str).collect();
    sorted.sort_unstable();
    sorted.as_slice() == expected
}

/// Lower `daybound-static-v1` -> `AbilityKind::Daybound` and
/// `nightbound-static-v1` -> `AbilityKind::Nightbound` (schema-v6+, strict exact shell/keys).
///
/// Corpus shape (`corpus_enriched_jsonl`, 36/36 each; `phase6_wave6_mega_3_final`, 29/29 each):
/// - `event == "continuous"`, `active_zone == "battlefield"`, empty `effects` / `handlers`
/// - `capability_dependencies == ["card_form.day_night"]`
/// - exact coverage tags for daybound/nightbound static templates
pub fn lower_daybound_nightbound_static(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let (template_id, expected_coverage, kind) = match ability.template_id() {
        Some(TEMPLATE_DAYBOUND_STATIC) => (
            TEMPLATE_DAYBOUND_STATIC,
            DAYBOUND_COVERAGE,
            AbilityKind::Daybound,
        ),
        Some(TEMPLATE_NIGHTBOUND_STATIC) => (
            TEMPLATE_NIGHTBOUND_STATIC,
            NIGHTBOUND_COVERAGE,
            AbilityKind::Nightbound,
        ),
        _ => return Ok(None),
    };
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{template_id} requires schema-v6"
        )));
    }
    require_static_shell(ability, EVENT_CONTINUOUS)?;
    if !ability.handlers.is_empty() {
        return Err(LoweringError::native(format!(
            "{template_id} does not accept handler descriptors"
        )));
    }
    require_capabilities(ability, &[CAP_DAY_NIGHT])?;
    if ability.capability_dependencies.len() != 1 {
        return Err(LoweringError::native(format!(
            "{template_id} requires exact capability_dependencies == [\"{CAP_DAY_NIGHT}\"]"
        )));
    }
    if !has_exact_sorted_coverage(&ability.coverage, expected_coverage) {
        return Err(LoweringError::native(format!(
            "{template_id} has unexpected coverage tags"
        )));
    }
    Ok(Some(kind))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
    use self::{legend, prohibitions};
    use serde_json::json;

    fn test_ctx() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "test-df".into(),
            name: "Shady Traveler // Stalking Predator".into(),
            layout: "transform".into(),
            type_line: "Creature — Human Werewolf // Creature — Werewolf".into(),
            oracle_text: "Daybound".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "test-df".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Shady Traveler".into(),
                type_line: "Creature — Human Werewolf".into(),
                oracle_text: "Daybound".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn day_night_ability(template_id: &str, keyword_tag: &str) -> AbilityIR {
        AbilityIR {
            key: format!("ab:{template_id}"),
            ability_id: format!("static:face:{template_id}"),
            event: EVENT_CONTINUOUS.into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "activated_ability".into(),
                "current_ability_fragment_required".into(),
                keyword_tag.into(),
                "daybound-and-nightbound".into(),
            ],
            capability_dependencies: vec![CAP_DAY_NIGHT.into()],
            provenance: json!({ "template_id": template_id }),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_daybound_and_nightbound_static_v6() {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);

        let day = day_night_ability(TEMPLATE_DAYBOUND_STATIC, "daybound");
        assert_eq!(
            lower_daybound_nightbound_static(&ctx, &day).expect("daybound lowers"),
            Some(AbilityKind::Daybound)
        );

        let night = day_night_ability(TEMPLATE_NIGHTBOUND_STATIC, "nightbound");
        assert_eq!(
            lower_daybound_nightbound_static(&ctx, &night).expect("nightbound lowers"),
            Some(AbilityKind::Nightbound)
        );
    }

    #[test]
    fn ignores_unrelated_template_ids() {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let other = AbilityIR {
            event: EVENT_CONTINUOUS.into(),
            active_zone: "battlefield".into(),
            provenance: json!({ "template_id": "other-static-v1" }),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_daybound_nightbound_static(&ctx, &other).expect("unrelated ignored"),
            None
        );
    }

    #[test]
    fn rejects_pre_v6_and_adjacent_shapes() {
        let (record, program) = test_ctx();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let day = day_night_ability(TEMPLATE_DAYBOUND_STATIC, "daybound");
        assert!(lower_daybound_nightbound_static(&ctx_v5, &day).is_err());

        let mut with_handler = day.clone();
        with_handler
            .handlers
            .push(json!({"handler_id": "unexpected", "schema_version": 1, "event": "continuous"}));
        assert!(lower_daybound_nightbound_static(&ctx_v6, &with_handler).is_err());

        let mut bad_zone = day.clone();
        bad_zone.active_zone = "all".into();
        assert!(lower_daybound_nightbound_static(&ctx_v6, &bad_zone).is_err());

        let mut bad_event = day.clone();
        bad_event.event = EVENT_EVALUATE.into();
        assert!(lower_daybound_nightbound_static(&ctx_v6, &bad_event).is_err());

        let mut bad_cap = day.clone();
        bad_cap.capability_dependencies.push("extra.cap".into());
        assert!(lower_daybound_nightbound_static(&ctx_v6, &bad_cap).is_err());

        let mut bad_cov = day.clone();
        bad_cov.coverage.push("flying".into());
        assert!(lower_daybound_nightbound_static(&ctx_v6, &bad_cov).is_err());

        let mismatched_night = day_night_ability(TEMPLATE_NIGHTBOUND_STATIC, "daybound");
        assert!(lower_daybound_nightbound_static(&ctx_v6, &mismatched_night).is_err());
    }

    fn leveler_ability(bands: Value) -> AbilityIR {
        AbilityIR {
            key: "ab:leveler".into(),
            ability_id: "static:front:n2".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![CAP_LEVELER_BANDS.into()],
            handlers: vec![json!({
                "handler_id": HANDLER_LEVELER_BANDS,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "bands": bands,
            })],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_leveler_bands_with_keywords_v6() {
        let (record, program) = test_ctx();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let ability = leveler_ability(json!([
            {
                "minimum_level": 2,
                "maximum_level": 6,
                "power": 3,
                "toughness": 3,
                "keywords": ["First strike"],
                "semantic_keys": ["card:static:front:n4"]
            },
            {
                "minimum_level": 7,
                "maximum_level": null,
                "power": 4,
                "toughness": 4,
                "keywords": ["Double strike", "Flying", "Islandwalk", "Shroud"],
                "semantic_keys": ["card:static:front:n7"]
            }
        ]));

        assert!(lower_leveler_bands(&ctx_v5, &ability).is_err());
        let lowered = lower_leveler_bands(&ctx_v6, &ability).expect("leveler bands lower");
        assert!(matches!(
            lowered,
            AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    leveler_bands: Some(_),
                    ..
                }
            }
        ));
    }

    #[test]
    fn conditional_creature_type_removal_reports_exact_ast_gaps() {
        let (record, program) = test_ctx();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let devotion_handler = json!({
            "handler_id": HANDLER_CONDITIONAL_TYPE_REMOVAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": {
                "kind": "query_count_at_most",
                "schema_version": 2,
                "amount": 4,
                "counter_name": null,
                "predicate": null,
                "quantity": {
                    "schema_version": 2,
                    "scope": "controller_zone",
                    "reduction": "devotion",
                    "mana_colors": ["B"],
                    "multiplier": 1,
                    "offset": 0,
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "zones": ["battlefield"],
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": []
                    }
                }
            }
        });
        let ability = AbilityIR {
            key: "ab:devotion".into(),
            ability_id: "static:front:n2".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![CAP_CONDITIONAL_TYPE_REMOVAL.into()],
            handlers: vec![devotion_handler.clone()],
            ..AbilityIR::default()
        };

        assert!(lower_conditional_creature_type_removal(&ctx_v5, &ability, &devotion_handler).is_err());
        let lowered = lower_conditional_creature_type_removal(&ctx_v6, &ability, &devotion_handler)
            .expect("devotion conditional type removal lowers");
        match lowered {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert_eq!(
                    modifier.form_changes,
                    vec![AttachedFormChange::RemoveCreature]
                );
                assert!(matches!(
                    modifier.condition,
                    Some(PublicCondition::QuantityAtMost { maximum: 4, .. })
                ));
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        let impending_handler = json!({
            "handler_id": HANDLER_CONDITIONAL_TYPE_REMOVAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": {
                "kind": "public_fact_at_least",
                "schema_version": 4,
                "amount": 1,
                "counter_name": null,
                "fact": "source_paid_impending_with_time_counter",
                "fact_parameter": null,
                "predicate": null,
                "quantity": null
            }
        });
        let imp_err = lower_conditional_creature_type_removal(&ctx_v6, &ability, &impending_handler)
            .expect_err("awaits impending primitive");
        assert!(imp_err.to_string().contains("impending"));
    }

    #[test]
    fn unlimited_hand_size_v2_binds_all_players_and_rejects_another_scope() {
        let ability = AbilityIR {
            capability_dependencies: vec![CAP_UNLIMITED_HAND_SIZE.into()],
            ..AbilityIR::default()
        };
        let mut handler = json!({
            "handler_id":"rule.cleanup.no-maximum-hand-size.v1",
            "event":EVENT_EVALUATE, "schema_version":1,
            "spec":{"schema_version":2,"player_scope":"all_players"}
        });
        assert_eq!(lower_unlimited_hand_size(6, &ability, &handler).unwrap(),
            AbilityKind::UnlimitedHandSizeAllPlayers);
        assert!(lower_unlimited_hand_size(5, &ability, &handler).is_err());
        handler["spec"]["player_scope"] = json!("opponents");
        assert!(lower_unlimited_hand_size(6, &ability, &handler).is_err());
        handler["spec"] = json!({"schema_version":1});
        assert_eq!(lower_unlimited_hand_size(5, &ability, &handler).unwrap(),
            AbilityKind::UnlimitedHandSize);
    }

    #[test]
    fn lowers_station_symbols_v6_and_allows_empty_semantic_keys() {
        let (record, program) = test_ctx();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let ability = AbilityIR {
            key: "ab:station".into(),
            ability_id: "static:front:station".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            handlers: vec![
                json!({
                    "handler_id": HANDLER_STATION_SYMBOLS,
                    "schema_version": 1,
                    "event": EVENT_EVALUATE,
                    "symbols": [
                        {
                            "minimum": 2,
                            "power": null,
                            "toughness": null,
                            "keywords": [],
                            "semantic_keys": ["k:combat_animate"]
                        },
                        {
                            "minimum": 9,
                            "power": 4,
                            "toughness": 4,
                            "keywords": ["Flying", "Vigilance"],
                            "semantic_keys": []
                        }
                    ]
                }),
                json!({
                    "handler_id": HANDLER_COMPONENT_SCOPE,
                    "schema_version": 1,
                    "event": EVENT_EVALUATE,
                    "fragment": { "kind": "component_scope", "value": { "schema_version": 1 } }
                }),
            ],
            ..AbilityIR::default()
        };

        assert!(lower_station_symbols(&ctx_v5, &ability).is_err());
        let lowered = lower_station_symbols(&ctx_v6, &ability).expect("station symbols lower");
        match lowered {
            AbilityKind::QualifiedContinuous { modifier } => {
                let symbols = modifier.station_symbols.expect("station_symbols present");
                assert_eq!(symbols.symbols.len(), 2);
                assert_eq!(symbols.symbols[0].minimum, 2);
                assert_eq!(symbols.symbols[1].minimum, 9);
                assert_eq!(symbols.symbols[1].power, Some(4));
                assert_eq!(symbols.symbols[1].toughness, Some(4));
                assert!(symbols.symbols[1].semantic_keys.is_empty());
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }

        let bad_key = AbilityIR {
            handlers: vec![json!({
                "handler_id": HANDLER_STATION_SYMBOLS,
                "schema_version": 1,
                "event": EVENT_EVALUATE,
                "symbols": [{
                    "minimum": 2,
                    "power": 2,
                    "toughness": 2,
                    "keywords": [],
                    "semantic_keys": ["   "]
                }]
            })],
            ..ability
        };
        assert!(lower_station_symbols(&ctx_v6, &bad_key).is_err());
    }

    #[test]
    fn lowers_legend_rule_exemption_and_counter_prohibition_v6() {
        let (record, program) = test_ctx();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let legend_ability = AbilityIR {
            key: "ab:legend".into(),
            ability_id: "static:front:legend".into(),
            event: EVENT_CONTINUOUS.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![
                legend::CAP_LEGEND_RULE_EXEMPTION.into(),
            ],
            handlers: vec![json!({
                "handler_id": legend::HANDLER_LEGEND_RULE_EXEMPTION_V1,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "legend_rule_exemption",
                    "value": {
                        "schema_version": 1,
                        "scope": "global",
                        "predicate": {
                            "zones": ["battlefield"],
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": []
                        }
                    }
                }
            })],
            ..AbilityIR::default()
        };

        assert!(lower_legend_rule_exemption(&ctx_v5, &legend_ability).is_err());
        let lowered_legend = lower_legend_rule_exemption(&ctx_v6, &legend_ability)
            .expect("legend rule exemption lowers");
        assert!(matches!(
            lowered_legend,
            AbilityKind::LegendRuleExemption { .. }
        ));

        let counter_ability = AbilityIR {
            key: "ab:counter".into(),
            ability_id: "static:front:counter".into(),
            event: EVENT_CONTINUOUS.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![
                prohibitions::CAP_COUNTER_PROHIBITION.into(),
            ],
            handlers: vec![json!({
                "handler_id": prohibitions::HANDLER_COUNTER_PROHIBITION_V1,
                "schema_version": 1,
                "event": EVENT_CONTINUOUS,
                "fragment": {
                    "kind": "counter_prohibition",
                    "value": {
                        "schema_version": 1,
                        "relation": "self",
                        "target_kind": "permanent",
                        "counter_name": null,
                        "types_any": []
                    }
                }
            })],
            ..AbilityIR::default()
        };

        assert!(lower_counter_prohibition(&ctx_v5, &counter_ability).is_err());
        let lowered_counter = lower_counter_prohibition(&ctx_v6, &counter_ability)
            .expect("counter prohibition lowers");
        assert!(matches!(
            lowered_counter,
            AbilityKind::CounterProhibition { .. }
        ));
    }

    #[test]
    fn fixed_setting_v2_accepts_null_source_condition() {
        let (record, program) = test_ctx();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ability = AbilityIR {
            key: "static:awaken".into(),
            ability_id: "static:awaken".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![CAP_FIXED_SETTING.into()],
            handlers: vec![json!({
                "handler_id": HANDLER_FIXED_SETTING_V2,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "source_condition": null,
                "target": {
                    "kind": "source",
                    "controller": null,
                    "exclude_source": false,
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": ["battlefield"]
                    }
                },
                "modifier": {
                    "add_abilities": [],
                    "add_ability_fragments": [],
                    "add_rules_text": [],
                    "base_power": null,
                    "base_toughness": null,
                    "color_operations": [],
                    "power": 0,
                    "quantity": null,
                    "quantity_power": 0,
                    "quantity_toughness": 0,
                    "remove_abilities": [],
                    "remove_all_abilities": false,
                    "toughness": 0,
                    "type_operations": [{"field": "card_types", "op": "add_types", "values": ["Land"]}]
                }
            })],
            ..AbilityIR::default()
        };
        let reject = |_: &Value| Err(LoweringError::native("unexpected granted fragment in test"));
        let lowered = lower_fixed_setting(
            &ctx_v6,
            &ability,
            &ability.handlers[0],
            true,
            &crate::common::test_is_attached_source,
            &|_| false,
            &reject,
            &reject,
        )
            .expect("fixed_setting_v2 with null source_condition should lower");
        assert!(matches!(lowered, AbilityKind::QualifiedContinuous { modifier } if modifier.condition.is_none()));
    }
}
