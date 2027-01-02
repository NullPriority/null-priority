//! Anthem, public-query, recipient-quantity, shared-type/name, chosen-designation, and fixed-query grant lowering.

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u32,
    exact_u64, is_version_one,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::normalize_counter_name;
use np_lower_queries::quantities::lower_counter_kind;

use np_card_program::artifacts::{AbilityKind, CardType};
use np_card_program::artifacts::continuous::{
    RecipientBinding, RecipientQuantityKind, RecipientQuantityModifier,
};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::quantity::{
    QuantityModifier, QueryDomain, QueryQuantity, QueryReduction,
};
use np_game_types::object::Zone;

use crate::{ContinuousHooks,
    CAP_CHOSEN_DESIGNATION, CAP_COMMANDER_DESIGNATION, CAP_FIXED_ANTHEM, CAP_FIXED_QUERY_GRANT,
    CAP_KEYWORD_GRANT, CAP_QUANTIFIED_ANTHEM, CAP_RECIPIENT_ANTHEM, CAP_SHARED_NAME_ANTHEM,
    CAP_SHARED_TYPE_ANTHEM, EVENT_EVALUATE, HANDLER_ANTHEM, HANDLER_ANTHEM_V1,
    HANDLER_CHOSEN_DESIGNATION, HANDLER_COMMANDER_KEYWORD_GRANT, HANDLER_DISJOINT_NEGATIVE_GRANT,
    HANDLER_FIXED_QUERY_ABILITY_GRANT, HANDLER_FIXED_QUERY_CHAR_GRANT,
    HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, HANDLER_FIXED_QUERY_PROTECTION_GRANT,
    HANDLER_KEYWORD_GRANT, HANDLER_SHARED_CREATURE_TYPE_ANTHEM,
    HANDLER_SOURCE_COUNTER_ANTHEM_V3,
};
use crate::adapters::is_attached_source;
use crate::common::{
    ContinuousQualifiers, RecipientKind, bare_creature_predicate, build_envelope, build_modifier,
    empty_modifier, has_exact_keys, parse_controller,
    parse_controller_or_owner, parse_non_colorless_color, require_capabilities, require_handler,
};
use crate::adapters::{lower_fixed_query_modifier, lower_fixed_query_modifier_with_decl};
use crate::query::{
    build_sum_quantity_group, lower_continuous_query, lower_receivers, try_lower_sum_quantity_terms,
};
use crate::adapters::lower_attached_grants;
use crate::declarations::extract_declaration_restriction_fragments;

pub(crate) fn lower_subtype_goad_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    use np_card_program::combat_spec::declaration::DeclarationRestriction;
    ctx.require_version(6, "subtype goad anthem")?;
    let map = require_handler(handler, "continuous.anthem.subtype-goad.v1", 1, EVENT_EVALUATE,
        &["schema_version", "handler_id", "event", "subtype", "power", "toughness"])?;
    require_capabilities(ability, &[
        "combat.goad.fixed_instruction",
        "continuous.characteristics.fixed_public_state",
        "continuous.power_toughness.fixed_anthem",
    ])?;
    let subtype = exact_str(&map["subtype"], "goad anthem subtype")?;
    if subtype.is_empty() || subtype.trim() != subtype || subtype != subtype.to_lowercase()
        || subtype.chars().any(char::is_control)
    {
        return Err(LoweringError::native("subtype goad anthem requires a canonical subtype"));
    }
    build_envelope(
        ctx,
        RecipientBinding::Battlefield {
            predicate: ObjectPredicate {
                subtypes_any: vec![subtype.into()],
                ..bare_creature_predicate()
            },
        },
        np_card_program::layer_spec::Modifier {
            power: exact_i32(&map["power"], "goad anthem power")?,
            toughness: exact_i32(&map["toughness"], "goad anthem toughness")?,
            ..empty_modifier()
        },
        ContinuousQualifiers {
            declaration_rules: vec![DeclarationRestriction::GoadedWithoutGoader],
            ..Default::default()
        },
    )
}

pub(super) const HANDLER_DRAWN_THIS_TURN: &str = "p2.b2.05.knowledge-is-power-anthem.v1";

pub(crate) fn lower_drawn_this_turn_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::quantity::{TurnMetric, ZoneScope};

    ctx.require_version(6, "cards-drawn anthem")?;
    require_handler(
        handler, HANDLER_DRAWN_THIS_TURN, 1, EVENT_EVALUATE,
        &["handler_id", "schema_version", "event"],
    )?;
    require_capabilities(ability, &[
        "continuous.anthem.cards_drawn_this_turn", "continuous.power_toughness.fixed_anthem",
        "zone.draw.library_to_hand",
    ])?;
    if ability.template_id() != Some("p2-b2-05-knowledge-is-power-draw-anthem-v1") {
        return Err(LoweringError::native("cards-drawn anthem lacks its source template"));
    }
    build_envelope(
        ctx,
        RecipientBinding::Battlefield {
            predicate: ObjectPredicate {
                controller: ControllerRelation::ContextController,
                ..bare_creature_predicate()
            },
        },
        empty_modifier(),
        ContinuousQualifiers {
            quantity: Some(QuantityModifier {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn { scope: ZoneScope::Controller }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                power_per: 1, toughness_per: 1,
            }),
            ..Default::default()
        },
    )
}

pub(crate) fn lower_anthem_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_ANTHEM_V1,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    let cond = has_exact_keys(
        &map["condition"],
        &["target_controller", "target_subtypes_all"],
        "unsupported fixed anthem v1 condition",
    )?;
    let (controller, owner) = parse_controller_or_owner(exact_str(
        &cond["target_controller"],
        "anthem.target_controller",
    )?)?;
    let raw_subtypes = cond["target_subtypes_all"]
        .as_array()
        .filter(|arr| !arr.is_empty())
        .ok_or_else(|| LoweringError::native("anthem v1 requires non-empty target_subtypes_all"))?;
    let mut subtypes_all = Vec::with_capacity(raw_subtypes.len());
    for item in raw_subtypes {
        let s = exact_str(item, "anthem.target_subtypes_all[]")?
            .trim()
            .to_lowercase();
        if s.is_empty() {
            return Err(LoweringError::native("anthem v1 subtype cannot be empty"));
        }
        if !subtypes_all.contains(&s) {
            subtypes_all.push(s);
        }
    }
    subtypes_all.sort();
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["power", "toughness"],
        "unsupported fixed anthem v1 modifier",
    )?;
    let power = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller,
        types_all: vec![CardType::Creature],
        subtypes_all,
        ..ObjectPredicate::default()
    };
    if let Some(owner_rel) = owner {
        predicate.owner = Some(owner_rel);
    }
    let modifier = build_modifier(power, toughness, Vec::new(), &[], &[])?;
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate },
        modifier,
        ContinuousQualifiers::default(),
    )
}


pub(crate) fn lower_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    condition: &Value,
    modifier: &Value,
    recipient_kind: RecipientKind,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let mod_map = has_exact_keys(
        modifier,
        &["power", "toughness"],
        "unsupported fixed-query anthem descriptor",
    )?;
    let power = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    lower_fixed_query_modifier(
        ctx,
        ability,
        condition,
        power,
        toughness,
        Vec::new(),
        Vec::new(),
        Vec::new(),
        recipient_kind,
        false,
        None,
        hooks,
    )
}


pub(crate) fn lower_public_query_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, &[CAP_FIXED_ANTHEM, CAP_QUANTIFIED_ANTHEM])?;
    let mod_val = &handler["modifier"];
    let mod_map = has_exact_keys(
        mod_val,
        &["power", "toughness", "quantity", "exclude_recipient"],
        "unsupported public-query anthem modifier",
    )?;
    let power_per = exact_i32(&mod_map["power"], "anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "anthem.toughness")?;
    let exclude_recipient = exact_bool(&mod_map["exclude_recipient"], "anthem.exclude_recipient")?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
        true,
    )?;
    if let Some(terms) = try_lower_sum_quantity_terms(&mod_map["quantity"], ctx.schema_version)? {
        return build_sum_quantity_group(
            ctx,
            recipients,
            guard,
            power_per,
            toughness_per,
            exclude_recipient,
            Vec::new(),
            terms,
        );
    }
    let quantity = lower_continuous_query(&mod_map["quantity"], ctx.schema_version)?;
    let scaled = QuantityModifier {
        quantity,
        power_per,
        toughness_per,
    };
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            quantity: Some(scaled),
            exclude_recipient_from_quantity: exclude_recipient,
            ..ContinuousQualifiers::default()
        },
    )
}


pub(crate) fn lower_recipient_quantity_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, &[CAP_FIXED_ANTHEM, CAP_RECIPIENT_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["schema_version", "quantity", "power", "toughness"],
        "unsupported recipient-quantity anthem modifier",
    )?;
    if !is_version_one(&mod_map["schema_version"]) {
        return Err(LoweringError::native(
            "recipient-quantity anthem requires schema_version 1",
        ));
    }
    let power_per = exact_i32(&mod_map["power"], "recipient_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "recipient_anthem.toughness")?;
    let qty_val = &mod_map["quantity"];
    let qty_obj = qty_val
        .as_object()
        .ok_or_else(|| LoweringError::native("recipient quantity must be an object"))?;
    let kind_name = exact_str(
        qty_obj.get("kind").unwrap_or(&Value::Null),
        "recipient_quantity.kind",
    )?;
    let maximum = match qty_obj.get("maximum") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_u32(v, "recipient_quantity.maximum")?),
    };
    let kind = match kind_name {
        "colors" => RecipientQuantityKind::Colors,
        "creature_types" => RecipientQuantityKind::CreatureTypes,
        "counters" => {
            let raw = exact_str(
                qty_obj.get("counter").unwrap_or(&Value::Null),
                "recipient_quantity.counter",
            )?;
            let counter = normalize_counter_name(raw)?;
            RecipientQuantityKind::Counters { counter }
        }
        "mana_symbols" => {
            let sym = exact_str(
                qty_obj.get("mana_color").unwrap_or(&Value::Null),
                "recipient_quantity.mana_color",
            )?;
            let color = parse_non_colorless_color(sym, "recipient_quantity.mana_color")?;
            RecipientQuantityKind::ManaSymbols { color }
        }
        "shared_creature_types" => {
            let rel = exact_str(
                qty_obj.get("controller_relation").unwrap_or(&Value::Null),
                "recipient_quantity.controller_relation",
            )?;
            RecipientQuantityKind::SharedCreatureTypes {
                controller: parse_controller(rel)?,
            }
        }
        "other_same_name_creatures" => {
            let rel = exact_str(
                qty_obj.get("controller_relation").unwrap_or(&Value::Null),
                "recipient_quantity.controller_relation",
            )?;
            RecipientQuantityKind::OtherSameNameCreatures {
                controller: parse_controller(rel)?,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported recipient quantity kind {other:?}"
            )));
        }
    };
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
        false,
    )?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind,
                maximum,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}


pub(crate) fn lower_source_total_counter_anthem(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    require_capabilities(ability, &[CAP_FIXED_ANTHEM, "quantity_expression.public_counter_total"])?;
    let modifier = has_exact_keys(&handler["modifier"],
        &["power", "toughness", "source_counter_total"], "unsupported total-counter anthem modifier")?;
    if modifier["source_counter_total"].as_bool() != Some(true) {
        return Err(LoweringError::native("total-counter anthem requires its explicit total"));
    }
    lower_source_counter_anthem_quantity(
        ctx, &handler["condition"], RecipientKind::Battlefield, modifier, QueryDomain::SourceTotalCounters,
    )
}

pub(crate) fn lower_source_counter_anthem_v3(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_source_counter_anthem_v3_with_recipient(
        ctx,
        ability,
        handler,
        RecipientKind::Battlefield,
    )
}

fn lower_source_counter_anthem_v3_with_recipient(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    recipient_kind: RecipientKind,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "source-counter anthem v3 requires schema-v6",
        ));
    }
    require_capabilities(ability, &[CAP_FIXED_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["power", "source_counter", "toughness"],
        "unsupported source-counter anthem v3 modifier",
    )?;
    let counter_name = exact_str(
        &mod_map["source_counter"],
        "source_counter_anthem.source_counter",
    )?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
    lower_source_counter_anthem_quantity(
        ctx, &handler["condition"], recipient_kind, mod_map, QueryDomain::SourceCounter { counter },
    )
}

fn lower_source_counter_anthem_quantity(
    ctx: &LoweringContext<'_>, condition: &Value, recipient_kind: RecipientKind,
    modifier: &Map<String, Value>, domain: QueryDomain,
) -> LoweringResult<AbilityKind> {
    let power_per = exact_i32(&modifier["power"], "source_counter_anthem.power")?;
    let toughness_per = exact_i32(&modifier["toughness"], "source_counter_anthem.toughness")?;
    let (recipients, guard) = lower_receivers(ctx, condition, recipient_kind, true, true, true)?;
    let quantity = QueryQuantity {
        domain,
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    quantity
        .validate_stable()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            quantity: Some(QuantityModifier {
                quantity,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}


pub(crate) fn lower_shared_creature_name_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "shared-creature-name anthem requires schema-v6",
        ));
    }
    require_capabilities(ability, &[CAP_SHARED_NAME_ANTHEM])?;
    let mod_map = has_exact_keys(
        &handler["modifier"],
        &["power", "toughness"],
        "unsupported shared-creature-name anthem modifier",
    )?;
    let power_per = exact_i32(&mod_map["power"], "shared_name_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "shared_name_anthem.toughness")?;
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        RecipientKind::Battlefield,
        true,
        true,
        false,
    )?;
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind: RecipientQuantityKind::OtherSameNameCreatures {
                    controller: ControllerRelation::ContextController,
                },
                maximum: None,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}


pub(crate) fn lower_shared_creature_type_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "shared creature-type anthem requires schema-v6",
        ));
    }
    let map = require_handler(
        handler,
        HANDLER_SHARED_CREATURE_TYPE_ANTHEM,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
            "relation",
        ],
    )?;
    require_capabilities(ability, &[CAP_SHARED_TYPE_ANTHEM])?;
    let mod_map = has_exact_keys(
        &map["modifier"],
        &["schema_version", "quantity", "power", "toughness"],
        "unsupported shared creature-type anthem modifier",
    )?;
    if !is_version_one(&mod_map["schema_version"]) {
        return Err(LoweringError::native(
            "shared creature-type anthem modifier requires schema_version 1",
        ));
    }
    let power_per = exact_i32(&mod_map["power"], "shared_type_anthem.power")?;
    let toughness_per = exact_i32(&mod_map["toughness"], "shared_type_anthem.toughness")?;
    let qty_map = has_exact_keys(
        &mod_map["quantity"],
        &[
            "schema_version",
            "kind",
            "controller_relation",
            "counter",
            "mana_color",
            "maximum",
        ],
        "unsupported shared creature-type quantity",
    )?;
    if exact_u64(
        &qty_map["schema_version"],
        "shared_type_anthem.quantity.schema_version",
    )? != 2
        || exact_str(&qty_map["kind"], "shared_type_anthem.quantity.kind")?
            != "shared_creature_types"
        || !qty_map["counter"].is_null()
        || !qty_map["mana_color"].is_null()
    {
        return Err(LoweringError::native(
            "unsupported shared creature-type quantity descriptor",
        ));
    }
    let maximum = if qty_map["maximum"].is_null() {
        None
    } else {
        Some(exact_u32(
            &qty_map["maximum"],
            "shared_type_anthem.quantity.maximum",
        )?)
    };
    let controller = parse_controller(exact_str(
        &qty_map["controller_relation"],
        "shared_type_anthem.quantity.controller_relation",
    )?)?;
    let (recipients, guard) = match exact_str(&map["relation"], "shared_type_anthem.relation")? {
        "none" => lower_receivers(
            ctx,
            &map["condition"],
            RecipientKind::Battlefield,
            true,
            true,
            false,
        )?,
        "source_attached_to_object" => {
            if !is_attached_source(ctx, hooks)? {
                return Err(LoweringError::native(
                    "attached shared creature-type anthem requires an attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: bare_creature_predicate(),
                },
                None,
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported shared creature-type anthem relation {other:?}"
            )));
        }
    };
    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            condition: guard,
            recipient_quantity: Some(RecipientQuantityModifier {
                kind: RecipientQuantityKind::SharedCreatureTypes { controller },
                maximum,
                power_per,
                toughness_per,
            }),
            ..ContinuousQualifiers::default()
        },
    )
}


pub(crate) fn lower_fixed_query_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    handler_id: &str,
    recipient_kind: RecipientKind,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let modifier = &handler["modifier"];
    let mod_obj = modifier
        .as_object()
        .ok_or_else(|| LoweringError::native("unsupported fixed-query grant modifier"))?;
    let has_fragments = mod_obj.contains_key("add_ability_fragments");
    let has_stats = mod_obj.contains_key("power") || mod_obj.contains_key("toughness");
    if handler_id == HANDLER_KEYWORD_GRANT
        && mod_obj.get("add_abilities").and_then(Value::as_array).is_some_and(|keywords|
            keywords.iter().any(|keyword| keyword.as_str().is_some_and(|keyword|
                keyword.eq_ignore_ascii_case("bands with other legendary creatures"))))
    {
        return crate::banding::lower_legendary_banding_grant(ctx, ability, handler, recipient_kind);
    }

    if handler_id == HANDLER_FIXED_QUERY_PROTECTION_GRANT
        || handler_id == HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT
    {
        if ctx.schema_version < 4 {
            return Err(LoweringError::native(
                "unsupported fixed-query protection grant descriptor",
            ));
        }
        let expected: &[&str] = if handler_id == HANDLER_FIXED_QUERY_PROTECTION_GRANT {
            &["add_abilities", "add_ability_fragments"]
        } else {
            &[
                "add_abilities",
                "add_ability_fragments",
                "power",
                "toughness",
            ]
        };
        let mod_map = has_exact_keys(
            modifier,
            expected,
            "unsupported fixed-query protection grant descriptor",
        )?;
        require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
        let (keywords, protection, granted_abilities) = lower_attached_grants(
&mod_map["add_abilities"],
            &mod_map["add_ability_fragments"],
            ctx.schema_version,
hooks
)?;
        let power = if has_stats {
            exact_i32(&mod_map["power"], "grant.power")?
        } else {
            0
        };
        let toughness = if has_stats {
            exact_i32(&mod_map["toughness"], "grant.toughness")?
        } else {
            0
        };
        return lower_fixed_query_modifier(
            ctx,
            ability,
            &handler["condition"],
            power,
            toughness,
            keywords,
            protection,
            granted_abilities,
            recipient_kind,
            true,
            None,
        hooks,
    );
    }

    let keyword_only = handler_id == HANDLER_KEYWORD_GRANT
        || handler_id == HANDLER_DISJOINT_NEGATIVE_GRANT
        || handler_id == HANDLER_COMMANDER_KEYWORD_GRANT;
    if handler_id == HANDLER_COMMANDER_KEYWORD_GRANT {
        if ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "commander keyword grant requires schema-v6",
            ));
        }
        require_capabilities(ability, &[CAP_COMMANDER_DESIGNATION])?;
        if handler["condition"]
            .get("predicate")
            .and_then(|p| p.get("commander"))
            .and_then(Value::as_bool)
            != Some(true)
        {
            return Err(LoweringError::native(
                "commander keyword grant requires predicate.commander == true",
            ));
        }
    }
    let empty_arr = Value::Array(Vec::new());
    let allowed: &[&str] = if keyword_only {
        &["add_abilities", "add_ability_fragments"]
    } else {
        &[
            "add_abilities",
            "add_ability_fragments",
            "power",
            "toughness",
        ]
    };
    if !mod_obj.keys().all(|k| allowed.contains(&k.as_str()))
        || !mod_obj.contains_key("add_abilities")
    {
        return Err(LoweringError::native(
            "unsupported fixed-query characteristic grant",
        ));
    }
    if !keyword_only && (!mod_obj.contains_key("power") || !mod_obj.contains_key("toughness")) {
        return Err(LoweringError::native(
            "unsupported fixed-query characteristic grant",
        ));
    }
    require_capabilities(ability, &[CAP_KEYWORD_GRANT])?;
    let fragments_val = if has_fragments {
        &mod_obj["add_ability_fragments"]
    } else {
        &empty_arr
    };
    let (declaration_rules, remaining_frags) =
        extract_declaration_restriction_fragments(fragments_val, ctx.schema_version)?;
    let (keywords, protection, granted_abilities) = lower_attached_grants(
&mod_obj["add_abilities"],
        &remaining_frags,
        ctx.schema_version,
hooks
)?;
    let power = if keyword_only {
        0
    } else {
        exact_i32(&mod_obj["power"], "grant.power")?
    };
    let toughness = if keyword_only {
        0
    } else {
        exact_i32(&mod_obj["toughness"], "grant.toughness")?
    };
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &handler["condition"],
        power,
        toughness,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        recipient_kind,
        true,
        None,
        hooks,
    )
}


pub(crate) fn lower_fixed_query_granted_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_FIXED_QUERY_ABILITY_GRANT,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
        ],
    )?;
    require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
    let modifier = map["modifier"].as_object().ok_or_else(|| {
        LoweringError::native("fixed-query ability grant carries unsupported modifier fields")
    })?;
    if !modifier
        .keys()
        .all(|k| k == "add_abilities" || k == "add_ability_fragments")
    {
        return Err(LoweringError::native(
            "fixed-query ability grant carries unsupported modifier fields",
        ));
    }
    let empty_arr = Value::Array(Vec::new());
    let fragments_val = modifier.get("add_ability_fragments").unwrap_or(&empty_arr);
    let add_abilities = modifier.get("add_abilities").unwrap_or(&empty_arr);
    let (declaration_rules, remaining_frags) =
        extract_declaration_restriction_fragments(fragments_val, ctx.schema_version)?;
    let (keywords, protection, granted_abilities) =
        lower_attached_grants(add_abilities, &remaining_frags, ctx.schema_version, hooks)?;
    lower_fixed_query_modifier_with_decl(
        ctx,
        ability,
        &map["condition"],
        0,
        0,
        keywords,
        protection,
        granted_abilities,
        declaration_rules,
        RecipientKind::Battlefield,
        true,
        None,
        hooks,
    )
}


pub(super) const HANDLER_CONDITIONAL_CHOSEN_DESIGNATION: &str =
    "continuous.characteristics.conditional-chosen-designation.v1";

/// The stock source separates the unconditional modifier from its chosen-type
/// designation. The conditional member carries a complete copy of that same
/// designation. Reunite the operands and retain two ordered layer components.
pub(crate) fn lower_split_chosen_designation(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    use np_card_program::artifacts::quantity::PublicCondition;
    use serde_json::json;
    let fail = || LoweringError::native("chosen designation group requires the exact shared creature-type query");
    if ctx.schema_version != 6 { return Err(fail()) }
    if let [chosen, conditional] = ability.handlers.as_slice() {
        let Some(body) = chosen.get("body") else { return Err(fail()); };
        let mut designation = chosen.clone();
        designation.as_object_mut().ok_or_else(fail)?.remove("body");
        let mut canonical = ability.clone();
        canonical.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,"schema_version":2,"event":EVENT_EVALUATE,
            "body":body,"modifier":body.get("modifier").ok_or_else(fail)?
        }), designation, conditional.clone()];
        return lower_split_chosen_designation(ctx, &canonical, hooks);
    }
    let [unconditional, designation, conditional] = ability.handlers.as_slice() else {
        return Err(fail());
    };
    let body = unconditional.get("body").ok_or_else(fail)?;
    let override_modifier = body.get("modifier").ok_or_else(fail)?;
    let shared_query = body.get("condition").ok_or_else(fail)?;
    let conditional_body = conditional.get("body").ok_or_else(fail)?;
    if *unconditional != json!({
        "handler_id":HANDLER_ANTHEM,"schema_version":2,"event":EVENT_EVALUATE,
        "body":body,"modifier":override_modifier
    }) || *designation != json!({
        "handler_id":HANDLER_CHOSEN_DESIGNATION,"schema_version":1,"event":EVENT_EVALUATE,
        "designation":"creature_type"
    }) || *conditional != json!({
        "handler_id":HANDLER_CONDITIONAL_CHOSEN_DESIGNATION,"schema_version":1,"event":EVENT_EVALUATE,
        "body":conditional_body,"source_condition":{
            "kind":"controller_has_citys_blessing","counter_name":null,"amount":null,"schema_version":1
        }
    }) || *body != json!({
        "handler_id":HANDLER_ANTHEM,"schema_version":2,"event":EVENT_EVALUATE,
        "condition":shared_query,"modifier":{"power":1,"toughness":1}
    }) || *conditional_body != json!({
        "handler_id":HANDLER_CHOSEN_DESIGNATION,"schema_version":1,"event":EVENT_EVALUATE,
        "designation":"creature_type","body":{
            "handler_id":HANDLER_KEYWORD_GRANT,"schema_version":1,"event":EVENT_EVALUATE,
            "condition":shared_query,"modifier":{"add_abilities":["Vigilance"]}
        }
    }) {
        return Err(fail());
    }
    require_capabilities(ability, &[
        "continuous.characteristics.conditional_chosen_designation",
        "continuous.characteristics.fixed_public_state", "player.designation.citys_blessing",
    ])?;
    let mut anthem = designation.clone();
    anthem["body"] = body.clone();
    let as_modifier = |kind| match kind {
        AbilityKind::QualifiedContinuous { modifier } => Ok(modifier),
        AbilityKind::Continuous { modifier } => Ok(crate::common::qualified_from_parts(
            modifier, crate::common::ContinuousQualifiers::default())),
        _ => Err(fail()),
    };
    let first = as_modifier(lower_chosen_anthem(ctx, ability, &anthem, hooks)?)?;
    let mut second = as_modifier(lower_chosen_anthem(ctx, ability, conditional_body, hooks)?)?;
    if first.base.recipients != second.base.recipients
        || !matches!(&first.base.recipients,
            np_card_program::artifacts::RecipientBinding::BattlefieldOfChosenCreatureType { predicate }
                if predicate == &np_card_program::artifacts::ObjectPredicate {
                    controller:np_card_program::artifacts::ControllerRelation::ContextController,
                    ..crate::common::bare_creature_predicate()
                })
    {
        return Err(fail());
    }
    second.condition = Some(PublicCondition::ControllerHasCitysBlessing);
    second.validate(ctx.schema_version).map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(AbilityKind::QualifiedContinuousGroup { modifiers: vec![first, second] })
}

pub(crate) fn lower_chosen_anthem(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    hooks: &ContinuousHooks,
) -> LoweringResult<AbilityKind> {
    let map = require_handler(
        handler,
        HANDLER_CHOSEN_DESIGNATION,
        1,
        EVENT_EVALUATE,
        &[
            "handler_id",
            "schema_version",
            "event",
            "designation",
            "body",
        ],
    )?;
    let designation = exact_str(&map["designation"], "designation")?;
    let recipient_kind = match designation {
        "color" => RecipientKind::BattlefieldOfChosenColor,
        "creature_type" => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "chosen creature-type designation requires schema-v6",
                ));
            }
            RecipientKind::BattlefieldOfChosenCreatureType
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported chosen designation scope {other:?}"
            )));
        }
    };
    require_capabilities(ability, &[CAP_CHOSEN_DESIGNATION])?;
    let body = has_exact_keys(
        &map["body"],
        &[
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modifier",
        ],
        "unsupported chosen-designation body envelope",
    )?;
    if exact_str(&body["event"], "body.event")? != EVENT_EVALUATE {
        return Err(LoweringError::native(
            "unsupported chosen-designation body event",
        ));
    }
    let body_id = exact_str(&body["handler_id"], "body.handler_id")?;
    let body_ver = exact_u64(&body["schema_version"], "body.schema_version")?;
    match (body_id, body_ver) {
        (HANDLER_ANTHEM, 2) => lower_anthem(
            ctx,
            ability,
            &body["condition"],
            &body["modifier"],
            recipient_kind,
        hooks,
    ),
        (HANDLER_SOURCE_COUNTER_ANTHEM_V3, 3) => {
            lower_source_counter_anthem_v3_with_recipient(ctx, ability, body, recipient_kind)
        }
        (HANDLER_KEYWORD_GRANT, 1)
        | (HANDLER_DISJOINT_NEGATIVE_GRANT, 1)
        | (HANDLER_FIXED_QUERY_PROTECTION_GRANT, 2)
        | (HANDLER_FIXED_QUERY_CHAR_GRANT, 1)
        | (HANDLER_FIXED_QUERY_CHAR_PROTECTION_GRANT, 2) => {
            lower_fixed_query_grant(ctx, ability, body, body_id, recipient_kind, hooks)
        }
        (HANDLER_FIXED_QUERY_ABILITY_GRANT, 1) => {
            require_capabilities(ability, &[CAP_FIXED_QUERY_GRANT])?;
            let modifier = body["modifier"].as_object().ok_or_else(|| {
                LoweringError::native(
                    "chosen fixed-query ability grant carries unsupported modifier fields",
                )
            })?;
            if !modifier
                .keys()
                .all(|k| k == "add_abilities" || k == "add_ability_fragments")
            {
                return Err(LoweringError::native(
                    "chosen fixed-query ability grant carries unsupported modifier fields",
                ));
            }
            let empty_arr = Value::Array(Vec::new());
            let (keywords, protection, granted_abilities) = lower_attached_grants(
modifier.get("add_abilities").unwrap_or(&empty_arr),
                modifier.get("add_ability_fragments").unwrap_or(&empty_arr),
                ctx.schema_version,
        hooks,
    )?;
            lower_fixed_query_modifier(
                ctx,
                ability,
                &body["condition"],
                0,
                0,
                keywords,
                protection,
                granted_abilities,
                recipient_kind,
                true,
                None,
        hooks,
    )
        }
        _ => Err(LoweringError::native(format!(
            "unsupported chosen-designation body handler {body_id} v{body_ver}"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn test_record_and_program() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "test-designation".into(),
            name: "Test Designation".into(),
            layout: "normal".into(),
            type_line: "Enchantment".into(),
            oracle_text: "As this enters, choose a color or creature type.".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "test-designation".into(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: "Test Designation".into(),
                type_line: "Enchantment".into(),
                oracle_text: "As this enters, choose a color or creature type.".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    #[test]
    fn split_chosen_designation_preserves_separate_stat_and_blessing_layers() {
        let (record, program) = test_record_and_program();
        let ctx = LoweringContext::new(&record,&program,6);
        let mut ability = base_ability();
        ability.capability_dependencies.extend([
            "continuous.characteristics.conditional_chosen_designation",
            "continuous.characteristics.fixed_public_state", "player.designation.citys_blessing",
            "continuous.ability.fixed_query_keyword_grant", "combat.attack.vigilance",
        ].into_iter().map(str::to_owned));
        let chosen = chosen_handler(json!("creature_type"));
        let query = chosen["body"]["condition"].clone();
        let body = json!({"handler_id":HANDLER_ANTHEM,"schema_version":2,"event":EVENT_EVALUATE,
            "condition":query,"modifier":{"power":1,"toughness":1}});
        ability.handlers = vec![json!({
            "handler_id":HANDLER_ANTHEM,"schema_version":2,"event":EVENT_EVALUATE,
            "body":body,"modifier":{"power":1,"toughness":1}
        }), json!({"handler_id":HANDLER_CHOSEN_DESIGNATION,"schema_version":1,"event":EVENT_EVALUATE,
            "designation":"creature_type"}),
            json!({"handler_id":HANDLER_CONDITIONAL_CHOSEN_DESIGNATION,"schema_version":1,
                "event":EVENT_EVALUATE,"source_condition":{"kind":"controller_has_citys_blessing",
                    "amount":null,"counter_name":null,"schema_version":1},
                "body":{"handler_id":HANDLER_CHOSEN_DESIGNATION,"schema_version":1,
                    "event":EVENT_EVALUATE,"designation":"creature_type",
                    "body":{"handler_id":HANDLER_KEYWORD_GRANT,"schema_version":1,
                        "event":EVENT_EVALUATE,"condition":query,"modifier":{"add_abilities":["Vigilance"]}}}
            }),
        ];
        let AbilityKind::QualifiedContinuousGroup { modifiers } =
            lower_split_chosen_designation(&ctx,&ability, &crate::test_hooks()).unwrap() else { panic!("two native layers") };
        assert_eq!(modifiers.len(),2);
        assert!(modifiers[0].condition.is_none());
        assert_eq!(modifiers[0].base.modifier.power,1);
        assert_eq!(modifiers[1].condition,
            Some(np_card_program::artifacts::quantity::PublicCondition::ControllerHasCitysBlessing));
        assert_eq!(modifiers[0].base.recipients,modifiers[1].base.recipients);
        let mut chosen_handler = ability.handlers[1].clone();
        chosen_handler["body"] = body;
        ability.handlers = vec![chosen_handler, ability.handlers[2].clone()];
        assert_eq!(lower_split_chosen_designation(&ctx, &ability, &crate::test_hooks()).unwrap(),
            AbilityKind::QualifiedContinuousGroup { modifiers });
        ability.handlers[1]["body"]["body"]["condition"]["exclude_source"] = json!(true);
        assert!(lower_split_chosen_designation(&ctx,&ability, &crate::test_hooks()).is_err());
    }

    fn base_ability() -> AbilityIR {
        AbilityIR {
            key: "ab1".into(),
            ability_id: "ab1".into(),
            event: EVENT_EVALUATE.into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![
                CAP_CHOSEN_DESIGNATION.to_string(),
                CAP_FIXED_ANTHEM.to_string(),
            ],
            provenance: json!({ "template_id": "chosen-anthem" }),
            ..AbilityIR::default()
        }
    }

    fn chosen_handler(designation: Value) -> Value {
        json!({
            "handler_id": HANDLER_CHOSEN_DESIGNATION,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "designation": designation,
            "body": {
                "handler_id": HANDLER_ANTHEM,
                "schema_version": 2,
                "event": EVENT_EVALUATE,
                "condition": {
                    "target_controller": "source_controller",
                    "exclude_source": false,
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": null,
                        "include_phased_out": false,
                        "numeric_characteristic": null
                    }
                },
                "modifier": { "power": 1, "toughness": 1 }
            }
        })
    }

    #[test]
    fn chosen_color_designation_lowers_to_battlefield_of_chosen_color() {
        let (rec, prog) = test_record_and_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = base_ability();
        let kind = lower_chosen_anthem(&ctx, &ab, &chosen_handler(json!("color")), &crate::test_hooks())
            .expect("chosen color anthem should lower");
        match kind {
            AbilityKind::Continuous { modifier } => {
                assert!(matches!(
                    modifier.recipients,
                    RecipientBinding::BattlefieldOfChosenColor { ref predicate }
                        if predicate.controller == ControllerRelation::ContextController
                ));
                assert_eq!(modifier.modifier.power, 1);
                assert_eq!(modifier.modifier.toughness, 1);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn chosen_creature_type_requires_v6_and_lowers_to_battlefield_of_chosen_creature_type() {
        let (rec, prog) = test_record_and_program();
        let ab = base_ability();
        let handler = chosen_handler(json!("creature_type"));

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let v5_err = lower_chosen_anthem(&ctx_v5, &ab, &handler, &crate::test_hooks())
            .expect_err("creature_type designation must reject pre-v6");
        assert!(
            v5_err.to_string().contains("schema-v6"),
            "unexpected v5 error: {v5_err}"
        );

        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let kind = lower_chosen_anthem(&ctx_v6, &ab, &handler, &crate::test_hooks())
            .expect("creature_type designation should lower on v6");
        match kind {
            AbilityKind::Continuous { modifier } => {
                assert!(matches!(
                    modifier.recipients,
                    RecipientBinding::BattlefieldOfChosenCreatureType { ref predicate }
                        if predicate.controller == ControllerRelation::ContextController
                ));
                assert_eq!(modifier.modifier.power, 1);
                assert_eq!(modifier.modifier.toughness, 1);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn chosen_creature_type_lowers_source_counter_anthem_v3() {
        let (rec, prog) = test_record_and_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = base_ability();
        let mut handler = chosen_handler(json!("creature_type"));
        handler["body"]["handler_id"] = json!(HANDLER_SOURCE_COUNTER_ANTHEM_V3);
        handler["body"]["schema_version"] = json!(3);
        handler["body"]["modifier"] = json!({
            "power": 1,
            "toughness": 1,
            "source_counter": "charge"
        });
        let kind = lower_chosen_anthem(&ctx, &ab, &handler, &crate::test_hooks())
            .expect("chosen creature_type source-counter anthem should lower");
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                assert!(matches!(
                    modifier.base.recipients,
                    RecipientBinding::BattlefieldOfChosenCreatureType { ref predicate }
                        if predicate.controller == ControllerRelation::ContextController
                ));
                let qty = modifier.quantity.expect("expected quantity modifier");
                assert_eq!(qty.power_per, 1);
                assert_eq!(qty.toughness_per, 1);
                assert!(matches!(qty.quantity.domain, QueryDomain::SourceCounter { .. }));
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        handler["body"]["modifier"]["source_counter"] = json!("not_a_real_counter");
        assert!(lower_chosen_anthem(&ctx, &ab, &handler, &crate::test_hooks()).is_err());
    }

    #[test]
    fn chosen_designation_rejects_malformed_and_unknown_scopes() {
        let (rec, prog) = test_record_and_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ab = base_ability();

        let unknown_err = lower_chosen_anthem(&ctx, &ab, &chosen_handler(json!("land_type")), &crate::test_hooks())
            .expect_err("unknown designation scope must fail");
        assert!(
            unknown_err
                .to_string()
                .contains("unsupported chosen designation scope"),
            "unexpected unknown scope error: {unknown_err}"
        );

        assert!(lower_chosen_anthem(&ctx, &ab, &chosen_handler(json!(42)), &crate::test_hooks()).is_err());

        let mut bad_body = chosen_handler(json!("color"));
        bad_body["body"]["event"] = json!("wrong_event");
        assert!(lower_chosen_anthem(&ctx, &ab, &bad_body, &crate::test_hooks()).is_err());
    }
}
