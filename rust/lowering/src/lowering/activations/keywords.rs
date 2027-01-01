//! Cycling, typecycling, channel, level up, crew, unearth, encore, graveyard copy, and non-battlefield access.

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32, is_version_one};
use crate::lowering::costs::{checked_mana_vector, parse_printed_mana_cost};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming, ManaOutput};
use _np_rules_native::game::artifacts::activation_requirements::{ActivationRequirements, ActivationUseLimit};
use _np_rules_native::game::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use _np_rules_native::game::artifacts::{AbilityKind, CardType, CombatStateFilter, ControllerRelation, ManaCost, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::catalog::{ActivationFlags, CATALOG, COUNTER_KEYWORD_CAPABILITY, CREW, CREW_CAPABILITY, CYCLING, ENCORE, ENCORE_CAPABILITY, FIXED_COUNTER_KEYWORD, FIXED_MANA_OUTPUT_CAPABILITY, GRAVEYARD_COPY, GRAVEYARD_COPY_CAPABILITY, HAND_EXILE_MANA, HAND_EXILE_MANA_CAPABILITY, ONCE_PER_TURN_CAPABILITY, SourceMeta, TYPECYCLING, TYPECYCLING_CAPABILITY, UNEARTH, UNEARTH_CAPABILITY, base_cost, catalog_matches, expected_catalog_map, expected_cost_schema, extract_metadata, handler_id, mana_cost_to_json, mana_is_nonzero, parse_catalog_context, parse_handler_envelope, partition_handlers, require_ordinary_cost_text, stack_activation_for_version};
use super::mana::lower_fixed_modes;

const NINJUTSU: &str = "ability.activated.ninjutsu.v1";
const NINJUTSU_EFFECT_OP: &str = "ninjutsu_entry";
const NINJUTSU_RETURN_CHOICE_KIND: &str = "return_unblocked_attacker_to_owner_hand";

#[derive(Debug, Clone, Eq, PartialEq)]
struct NinjutsuSpec {
    ability_id: String,
    line_index: u32,
    oracle_line: String,
    cost_text: String,
    mana: ManaCost,
    commander: bool,
}

fn reinforce_target_schema() -> Value {
    json!({
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
        "zones": ["battlefield"],
    })
}

fn lower_reinforce(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability.has_capability(COUNTER_KEYWORD_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Reinforce activation requires schema-v6 hand authority",
        ));
    }
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "Reinforce activation")?;
    let expected_target = reinforce_target_schema();
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("target_schema".into(), expected_target.clone());
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    if flags.tap_source
        || flags.sacrifice_source
        || flags.mana_ability
        || flags.sorcery_speed
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("energy_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw.get("mana_spend_restriction").is_some_and(|v| !v.is_null())
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Reinforce activation catalog retains an unported field or cost",
        ));
    }
    let spec = parse_handler_envelope(
        descriptor,
        FIXED_COUNTER_KEYWORD,
        1,
        None,
        "Reinforce activation",
    )?;
    let expected_keys = [
        "ability_id",
        "amount",
        "cost_text",
        "line_index",
        "mana_cost",
        "mechanic",
        "oracle_line",
    ];
    if spec.len() != expected_keys.len() || !expected_keys.iter().all(|k| spec.contains_key(*k)) {
        return Err(LoweringError::native(
            "Reinforce activation spec fields must match closed fixed-counter-keyword shape",
        ));
    }
    if spec.get("mechanic").and_then(Value::as_str) != Some("reinforce") {
        return Err(LoweringError::native(
            "Reinforce activation requires mechanic=\"reinforce\"",
        ));
    }
    let amount = exact_u32(
        spec.get("amount").unwrap_or(&Value::Null),
        "Reinforce amount",
    )?;
    let mana_json = mana_cost_to_json(mana);
    let spec_cost_text = spec.get("cost_text").and_then(Value::as_str);
    let cost_text_matches = spec_cost_text == Some(meta.cost_text.as_str())
        || spec_cost_text.is_some_and(|s| {
            format!("{s}, Discard this card") == meta.cost_text
                && matches!(
                    parse_printed_mana_cost(Some(s)),
                    Ok((parsed, complex)) if complex.is_empty() && parsed == mana
                )
        });
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        0,
        None,
        raw.get("source_counter_removal_cost"),
        None,
        None,
        None,
        None,
    );
    let expected_effect = json!({
        "op": "place_counters",
        "counter": "+1/+1",
        "amount": amount,
        "card": "$target.0",
        "source": "$source",
    });
    if amount == 0
        || !mana_is_nonzero(mana)
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("mana_cost") != Some(&mana_json)
        || !cost_text_matches
        || ability.target_schema.as_ref() != Some(&expected_target)
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [expected_effect]
    {
        return Err(LoweringError::native(
            "Reinforce activation catalog, cost, target, or effect differs from its fixed-counter-keyword spec",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::HandOwner,
        ActivationTiming::Priority,
        ActivationCost {
            discard_source: true,
            ..base_cost(mana, false, false)
        },
        ActivationRequirements::default(),
        None,
    )
}

fn lower_scavenge(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "graveyard"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability.has_capability(COUNTER_KEYWORD_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Scavenge activation requires schema-v6 graveyard authority",
        ));
    }
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "Scavenge activation")?;
    let expected_target = json!({
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
        "zones": ["battlefield"],
    });
    expected.insert("zones".into(), json!(["graveyard"]));
    expected.insert("exile_source".into(), json!(true));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("target_schema".into(), expected_target.clone());
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    if flags.tap_source
        || flags.sacrifice_source
        || flags.mana_ability
        || !flags.sorcery_speed
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("energy_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw.get("mana_spend_restriction").is_some_and(|v| !v.is_null())
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Scavenge activation catalog retains an unported field or cost",
        ));
    }
    let spec = parse_handler_envelope(
        descriptor,
        FIXED_COUNTER_KEYWORD,
        1,
        None,
        "Scavenge activation",
    )?;
    let expected_keys = [
        "ability_id",
        "amount",
        "cost_text",
        "line_index",
        "mana_cost",
        "mechanic",
        "oracle_line",
    ];
    if spec.len() != expected_keys.len() || !expected_keys.iter().all(|k| spec.contains_key(*k)) {
        return Err(LoweringError::native(
            "Scavenge activation spec fields must match closed fixed-counter-keyword shape",
        ));
    }
    if spec.get("mechanic").and_then(Value::as_str) != Some("scavenge") {
        return Err(LoweringError::native(
            "Scavenge activation requires mechanic=\"scavenge\"",
        ));
    }
    let amount = exact_u32(
        spec.get("amount").unwrap_or(&Value::Null),
        "Scavenge amount",
    )?;
    let mana_json = mana_cost_to_json(mana);
    let spec_cost_text = spec.get("cost_text").and_then(Value::as_str);
    let cost_text_matches = spec_cost_text == Some(meta.cost_text.as_str())
        || spec_cost_text.is_some_and(|s| {
            format!("{s}, Exile this card from your graveyard") == meta.cost_text
                && matches!(
                    parse_printed_mana_cost(Some(s)),
                    Ok((parsed, complex)) if complex.is_empty() && parsed == mana
                )
        });
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        false,
        true,
        0,
        None,
        raw.get("source_counter_removal_cost"),
        None,
        None,
        None,
        None,
    );
    let expected_effect = json!({
        "op": "place_counters",
        "counter": "+1/+1",
        "amount": amount,
        "card": "$target.0",
        "source": "$source",
    });
    if amount == 0
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || spec.get("mana_cost") != Some(&mana_json)
        || !cost_text_matches
        || ability.target_schema.as_ref() != Some(&expected_target)
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [expected_effect]
    {
        return Err(LoweringError::native(
            "Scavenge activation catalog, cost, target, or effect differs from its fixed-counter-keyword spec",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        ActivationCost {
            exile_source: true,
            ..base_cost(mana, false, false)
        },
        ActivationRequirements::default(),
        None,
    )
}

fn validate_ninjutsu_choice(choice: &Value) -> LoweringResult<()> {
    let map = choice.as_object().ok_or_else(|| {
        LoweringError::native("Ninjutsu cost choice must be a closed object")
    })?;
    let expected_keys = [
        "another",
        "card_type",
        "count",
        "kind",
        "predicate",
        "zone",
    ];
    if map.len() != expected_keys.len() || !expected_keys.iter().all(|k| map.contains_key(*k)) {
        return Err(LoweringError::native(
            "Ninjutsu cost choice contains unexpected fields",
        ));
    }
    let predicate = map
        .get("predicate")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("Ninjutsu cost choice missing predicate object"))?;
    let state_pred = predicate
        .get("state_predicate")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("Ninjutsu cost choice predicate missing state_predicate")
        })?;
    if map.get("kind").and_then(Value::as_str) != Some(NINJUTSU_RETURN_CHOICE_KIND)
        || map.get("zone").and_then(Value::as_str) != Some("battlefield")
        || map.get("count") != Some(&json!(1))
        || map.get("another") != Some(&json!(false))
        || map.get("card_type") != Some(&Value::Null)
        || predicate.get("controller").and_then(Value::as_str) != Some("$actor")
        || !matches!(predicate.get("owner"), None | Some(Value::Null))
        || !matches!(predicate.get("exclude_ref"), None | Some(Value::Null))
        || predicate.get("known_to_actor") != Some(&json!(true))
        || predicate.get("types_all") != Some(&json!(["creature"]))
        || predicate.get("zones") != Some(&json!(["battlefield"]))
        || state_pred.get("attacking") != Some(&json!(true))
        || !matches!(state_pred.get("blocking"), None | Some(Value::Null))
    {
        return Err(LoweringError::native(
            "Ninjutsu cost choice differs from fixed return_unblocked_attacker_to_owner_hand predicate",
        ));
    }
    Ok(())
}

fn parse_ninjutsu_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    descriptor: &Value,
) -> LoweringResult<NinjutsuSpec> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || !ability.has_capability(ENCORE_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Ninjutsu activation requires schema-v6 hand zone and combat.entry.lifecycle.fixed_public capability",
        ));
    }
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "Ninjutsu activation")?;
    let choices = raw
        .get("choices")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("Ninjutsu catalog missing choices array"))?;
    if choices.len() != 1 {
        return Err(LoweringError::native(
            "Ninjutsu catalog requires exactly one return_unblocked_attacker_to_owner_hand cost choice",
        ));
    }
    validate_ninjutsu_choice(&choices[0])?;
    let spec = parse_handler_envelope(
        descriptor,
        NINJUTSU,
        1,
        Some(true),
        "Ninjutsu activation",
    )?;
    let expected_keys = [
        "ability_id",
        "commander",
        "cost_text",
        "line_index",
        "mana_cost",
        "oracle_line",
        "schema_version",
    ];
    if spec.len() != expected_keys.len() || !expected_keys.iter().all(|k| spec.contains_key(*k)) {
        return Err(LoweringError::native(
            "Ninjutsu activation spec fields must match closed fixed-ninjutsu shape",
        ));
    }
    if !is_version_one(spec.get("schema_version").unwrap_or(&Value::Null)) {
        return Err(LoweringError::native(
            "Ninjutsu activation spec requires schema_version=1",
        ));
    }
    let commander = exact_bool(
        spec.get("commander").unwrap_or(&Value::Null),
        "Ninjutsu commander flag",
    )?;
    let cost_text = exact_str(
        spec.get("cost_text").unwrap_or(&Value::Null),
        "Ninjutsu cost_text",
    )?;
    let spec_mana = checked_mana_vector(
        spec.get("mana_cost").unwrap_or(&Value::Null),
        false,
        "Ninjutsu mana_cost",
    )?;
    require_ordinary_cost_text(cost_text, spec_mana, "Ninjutsu")?;
    let expected_zones = if commander {
        json!(["hand", "command"])
    } else {
        json!(["hand"])
    };
    expected.insert("zones".into(), expected_zones);
    expected.insert("choices".into(), Value::Array(choices.clone()));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    expected.insert("target_schema".into(), Value::Null);
    if flags.tap_source
        || flags.sacrifice_source
        || flags.mana_ability
        || flags.sorcery_speed
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("energy_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw.get("mana_spend_restriction").is_some_and(|v| !v.is_null())
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Ninjutsu activation catalog retains an unported field or cost",
        ));
    }
    let expected_cost_text = format!(
        "{cost_text}, reveal this card, return an unblocked attacking creature you control to its owner's hand"
    );
    let oracle_lower = meta.oracle_line.trim_start().to_ascii_lowercase();
    let is_commander_prefix = oracle_lower.starts_with("commander ninjutsu ");
    let is_normal_prefix = oracle_lower.starts_with("ninjutsu ");
    if commander != is_commander_prefix || (!commander && !is_normal_prefix) {
        return Err(LoweringError::native(
            "Ninjutsu commander flag disagrees with oracle_line prefix",
        ));
    }
    if meta.cost_text != expected_cost_text {
        return Err(LoweringError::native(
            "Ninjutsu catalog cost_text differs from fixed reveal-and-return-unblocked-attacker cost",
        ));
    }
    let expected_effect = json!({
        "op": NINJUTSU_EFFECT_OP,
        "attack_target": "$context.fixed_combat_return",
    });
    if spec_mana != mana
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || ability.target_schema.is_some()
        || ability.effects != [expected_effect]
    {
        return Err(LoweringError::native(
            "Ninjutsu activation catalog, cost, or effect differs from its verified descriptor",
        ));
    }
    Ok(NinjutsuSpec {
        ability_id: meta.ability_id,
        line_index: meta.line_index,
        oracle_line: meta.oracle_line,
        cost_text: cost_text.to_string(),
        mana,
        commander,
    })
}

fn unblocked_attacking_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_all: vec![CardType::Creature],
        combat_state: Some(CombatStateFilter::UnblockedAttacking),
        ..ObjectPredicate::default()
    }
}

fn build_ninjutsu_activation_spec(spec: &NinjutsuSpec) -> LoweringResult<ActivationSpec> {
    let access = if spec.commander {
        ActivationAccess::HandOrCommandOwner
    } else {
        ActivationAccess::HandOwner
    };
    let activation = ActivationSpec {
        access,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            selected_cost: Some(SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: Some(unblocked_attacking_creature_predicate()),
            }),
            ..base_cost(spec.mana, false, false)
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    activation
        .validate_for_version(None, 6)
        .map_err(LoweringError::native)?;
    Ok(activation)
}

fn lower_ninjutsu(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    catalog: &Value,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    let spec = parse_ninjutsu_spec(ctx, ability, catalog, descriptor)?;
    let activation = build_ninjutsu_activation_spec(&spec)?;
    Ok(AbilityKind::Activated { activation })
}

pub(super) fn crew_effect() -> Value {
    json!({
        "op": "add_types_until_end_of_turn",
        "card": "$source.zone_object",
        "types": ["Artifact", "Creature"],
    })
}

fn lower_cycling(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 4
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.handlers.len() != 2
        || ability.target_schema.is_some()
        || ability.effects
            != [json!({"op": "draw", "count": 1, "player": "$controller", "private": true})]
        || !ability.has_capability("activation.cycling.hand")
        || !ability.has_capability("zone.draw.library_to_hand")
    {
        return Err(LoweringError::native(
            "only fixed ordinary Cycling from the payer's hand is supported",
        ));
    }
    let cycling = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CYCLING))
        .ok_or_else(|| {
            LoweringError::native("Cycling requires its source and pinned ability catalog")
        })?;
    let catalog = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CATALOG))
        .ok_or_else(|| {
            LoweringError::native("Cycling requires its source and pinned ability catalog")
        })?;
    let encoded = parse_handler_envelope(cycling, CYCLING, 1, None, "Cycling")?;
    let expected_keys = [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
    ];
    if encoded.len() != expected_keys.len()
        || !expected_keys.iter().all(|k| encoded.contains_key(*k))
    {
        return Err(LoweringError::native(
            "Cycling operand adds an unsupported price or access clause",
        ));
    }
    let life_payment = if ctx.schema_version >= 6
        && let Some(text) = encoded["cost_text"].as_str()
        && let Some(amount) = text.strip_prefix("Pay ").and_then(|text| text.strip_suffix(" life"))
    {
        let life = amount.parse::<u32>().ok()
            .filter(|life| *life > 0 && *life <= i32::MAX as u32 && life.to_string() == amount)
            .ok_or_else(|| LoweringError::native("Cycling life price must be an exact positive amount"))?;
        if encoded["mana_cost"] != mana_cost_to_json(super::catalog::zero_mana()) {
            return Err(LoweringError::native("Life-paid Cycling requires no mana symbols"));
        }
        life
    } else {
        0
    };
    let mana = if life_payment == 0 {
        checked_mana_vector(&encoded["mana_cost"], false, "Cycling mana_cost")?
    } else {
        super::catalog::zero_mana()
    };
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("malformed Cycling catalog operands"))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mana_json = mana_cost_to_json(mana);
    let mut expected = expected_catalog_map(&meta, &mana_json, flags, raw);
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    expected.insert("target_schema".into(), Value::Null);
    expected.insert("life_payment".into(), json!(life_payment));
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        life_payment,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if encoded["ability_id"].as_str() != Some(meta.ability_id.as_str())
        || encoded["line_index"].as_u64() != Some(u64::from(meta.line_index))
        || encoded["oracle_line"].as_str() != Some(meta.oracle_line.as_str())
        || encoded["cost_text"].as_str() != Some(meta.cost_text.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Cycling's exact hand discard and fixed mana catalog disagree",
        ));
    }
    Ok(AbilityKind::Activated {
        activation: ActivationSpec {
            access: ActivationAccess::CyclingHand,
            timing: ActivationTiming::Priority,
            cost: ActivationCost { life_payment, ..base_cost(mana, false, false) },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        },
    })
}

fn lower_typecycling(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "hand"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.handlers.len() != 2
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || !ability.has_capability(TYPECYCLING_CAPABILITY)
    {
        return Err(LoweringError::native(
            "only fixed typecycling from the payer's hand is supported",
        ));
    }
    let typecycling = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(TYPECYCLING))
        .ok_or_else(|| {
            LoweringError::native("Typecycling requires its source and pinned ability catalog")
        })?;
    let catalog = ability
        .handlers
        .iter()
        .find(|h| handler_id(h) == Some(CATALOG))
        .ok_or_else(|| {
            LoweringError::native("Typecycling requires its source and pinned ability catalog")
        })?;
    let encoded = parse_handler_envelope(typecycling, TYPECYCLING, 1, None, "Typecycling")?;
    let expected_keys = [
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
        "label",
        "search_selector",
    ];
    if encoded.len() != expected_keys.len()
        || !expected_keys.iter().all(|k| encoded.contains_key(*k))
    {
        return Err(LoweringError::native(
            "Typecycling operand adds an unsupported price, selector, or access clause",
        ));
    }
    let label = exact_str(&encoded["label"], "Typecycling label")?;
    if label.is_empty() {
        return Err(LoweringError::native(
            "Typecycling label must be a non-empty string",
        ));
    }
    let mana = checked_mana_vector(&encoded["mana_cost"], false, "Typecycling mana_cost")?;
    let effect = ability.effects[0].as_object().ok_or_else(|| {
        LoweringError::native("Typecycling effect must be a closed library search object")
    })?;
    let effect_keys = [
        "op",
        "zone",
        "count",
        "selector",
        "destination",
        "reveal",
        "shuffle_after",
    ];
    if effect.len() != effect_keys.len()
        || !effect_keys.iter().all(|k| effect.contains_key(*k))
        || effect.get("op").and_then(Value::as_str) != Some("search")
        || effect.get("zone").and_then(Value::as_str) != Some("library")
        || effect.get("destination").and_then(Value::as_str) != Some("hand")
        || effect.get("reveal") != Some(&json!(true))
        || effect.get("shuffle_after") != Some(&json!(true))
        || effect.get("count") != Some(&json!({"minimum": 1, "maximum": 1}))
        || effect.get("selector") != Some(&encoded["search_selector"])
    {
        return Err(LoweringError::native(
            "Typecycling search effect differs from its handler selector or fixed hand-reveal shape",
        ));
    }
    let raw = catalog
        .get("ability")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("malformed Typecycling catalog operands"))?;
    let meta = extract_metadata(ctx, ability, raw)?;
    let flags = ActivationFlags {
        tap_source: false,
        sacrifice_source: false,
        mana_ability: false,
        sorcery_speed: false,
    };
    let mana_json = mana_cost_to_json(mana);
    let mut expected = expected_catalog_map(&meta, &mana_json, flags, raw);
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("discard_source".into(), json!(true));
    expected.insert("builtin_semantic_key".into(), json!(ability.key));
    expected.insert("fixed_mana_outputs".into(), json!([]));
    expected.insert("color_set_mana_output".into(), Value::Null);
    expected.insert("target_schema".into(), Value::Null);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        true,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if encoded["ability_id"].as_str() != Some(meta.ability_id.as_str())
        || encoded["line_index"].as_u64() != Some(u64::from(meta.line_index))
        || encoded["oracle_line"].as_str() != Some(meta.oracle_line.as_str())
        || encoded["cost_text"].as_str() != Some(meta.cost_text.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "Typecycling's exact hand discard and fixed mana catalog disagree",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::CyclingHand,
        ActivationTiming::Priority,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
}

pub(super) fn level_up_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    flags: ActivationFlags,
    descriptor: &Value,
) -> LoweringResult<ActivationCost> {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability(COUNTER_KEYWORD_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Level up activation requires schema-v6 battlefield authority",
        ));
    }
    let spec = parse_handler_envelope(
        descriptor,
        FIXED_COUNTER_KEYWORD,
        1,
        None,
        "Level up activation",
    )?;
    let (expected_tap, expected_counter) = match spec.get("mechanic").and_then(Value::as_str) {
        Some("level up") => (false, "level"),
        Some("outlast") => (true, "+1/+1"),
        _ => {
            return Err(LoweringError::native(
                "Level up activation catalog, cost, or effect differs from its fixed-counter-keyword spec",
            ));
        }
    };
    let mana_json = mana_cost_to_json(mana);
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        expected_tap,
        false,
        false,
        false,
        0,
        None,
        raw.get("source_counter_removal_cost"),
        None,
        None,
        None,
        None,
    );
    let expected_effect = json!({
        "op": "place_counters",
        "counter": expected_counter,
        "amount": 1,
        "card": "$source.zone_object",
        "source": "$source",
    });
    let spec_cost_text = spec.get("cost_text").and_then(Value::as_str);
    let cost_text_matches = match expected_tap {
        false => spec_cost_text == Some(meta.cost_text.as_str()),
        true => {
            spec_cost_text == Some(meta.cost_text.as_str())
                || spec_cost_text.is_some_and(|s| {
                    format!("{s}, {{T}}") == meta.cost_text
                        && matches!(
                            parse_printed_mana_cost(Some(s)),
                            Ok((parsed, complex)) if complex.is_empty() && parsed == mana
                        )
                })
        }
    };
    if spec.len() != 7
        || spec.get("amount") != Some(&json!(1))
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
        || !cost_text_matches
        || spec.get("mana_cost") != Some(&mana_json)
        || !mana_is_nonzero(mana)
        || !flags.sorcery_speed
        || flags.mana_ability
        || flags.tap_source != expected_tap
        || flags.sacrifice_source
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") != Some(&json!(false))
        || raw.get("untap_source") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("energy_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").is_some_and(|v| !v.is_null())
        || raw.get("crew_threshold").is_some_and(|v| !v.is_null())
        || raw.get("target_schema").is_some_and(|v| !v.is_null())
        || ability.target_schema.is_some()
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(ability.key.as_str())
        || ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [expected_effect]
    {
        return Err(LoweringError::native(
            "Level up activation catalog, cost, or effect differs from its fixed-counter-keyword spec",
        ));
    }
    Ok(base_cost(mana, expected_tap, false))
}

pub(super) fn crew_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    mana: ManaCost,
    descriptor: &Value,
) -> LoweringResult<(u32, ActivationRequirements)> {
    let granted_only = ability
        .provenance
        .get("granted_only")
        .and_then(Value::as_bool)
        == Some(true);
    let is_artifact_vehicle = ctx.face.is_some_and(|face| {
        let lower = face.type_line.to_ascii_lowercase();
        lower.contains("artifact") && lower.contains("vehicle")
    });
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability(CREW_CAPABILITY)
        || (granted_only && !is_artifact_vehicle)
    {
        return Err(LoweringError::native(
            "Crew activation requires schema-v6 battlefield authority on an artifact vehicle source",
        ));
    }
    let spec = parse_handler_envelope(descriptor, CREW, 1, None, "Crew activation")?;
    let threshold = exact_u32(
        spec.get("threshold").unwrap_or(&Value::Null),
        "Crew threshold",
    )?;
    if threshold == 0
        || raw.get("crew_threshold").and_then(Value::as_u64) != Some(u64::from(threshold))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || raw.get("life_payment") != Some(&json!(0))
        || raw.get("loyalty_delta").unwrap_or(&Value::Null) != &Value::Null
        || mana_is_nonzero(mana)
        || ability.target_schema.is_some()
        || raw.get("target_schema").unwrap_or(&Value::Null) != &Value::Null
        || ability.effects != [crew_effect()]
        || spec.get("ability_id").and_then(Value::as_str) != Some(meta.ability_id.as_str())
        || spec.get("line_index").and_then(Value::as_u64) != Some(u64::from(meta.line_index))
        || spec.get("oracle_line").and_then(Value::as_str) != Some(meta.oracle_line.as_str())
    {
        return Err(LoweringError::native(
            "Crew activation catalog, cost, or effect differs from its Crew spec",
        ));
    }
    let mut requirements = ActivationRequirements::default();
    if spec.get("once_each_turn") == Some(&json!(true)) {
        if !ability.has_capability(ONCE_PER_TURN_CAPABILITY) {
            return Err(LoweringError::native(
                "once-per-turn Crew activation lacks usage limit capability proof",
            ));
        }
        requirements.limit = Some(ActivationUseLimit::OncePerTurn);
    }
    Ok((threshold, requirements))
}

const ENERGY_UNEARTH: &str = "ability.activated.unearth.v2";

fn energy_unearth_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    authority: &Value,
    catalog: &Value,
) -> LoweringResult<AbilityKind> {
    let reject = || LoweringError::native("energy Unearth requires its exact owner-zone price");
    if ctx.schema_version < 6 || ability.event != "activate" || ability.active_zone != "graveyard"
        || ![UNEARTH_CAPABILITY, "activation.energy.fixed_payment", "activation.unearth.energy_payment"]
            .iter().all(|capability| ability.has_capability(capability))
        || ability.effects != [json!({"op":"unearth","action":"return"})]
        || ability.target_schema.is_some()
        || !ability.modes.is_empty()
    {
        return Err(reject());
    }
    let body = parse_handler_envelope(authority, ENERGY_UNEARTH, 2, Some(true), "energy Unearth")?;
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "energy Unearth")?;
    let amount = raw.get("energy_payment").and_then(Value::as_u64)
        .and_then(|amount| u32::try_from(amount).ok()).filter(|amount| *amount > 0)
        .ok_or_else(reject)?;
    let base = if let Some(face) = ctx.face { &face.oracle_text } else { &ctx.record.oracle_text };
    let literal = base.lines().nth(meta.line_index as usize).map(str::trim).ok_or_else(reject)?;
    let printed_cost = literal.strip_prefix("Unearth—").or_else(|| literal.strip_prefix("Unearth — "))
        .and_then(|text| text.split_once(" (").map(|(cost, _)| cost).or(Some(text)))
        .and_then(|text| text.strip_suffix('.').or(Some(text)));
    let printed_amount = meta.cost_text.strip_prefix("Pay ").and_then(|text| text.strip_suffix(" {E}"))
        .and_then(|number| number.parse::<u32>().ok().or_else(|| {
            ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
                .iter().position(|word| *word == number).map(|index| index as u32 + 1)
        }));
    let expected_spec = json!({
        "ability_id":meta.ability_id, "line_index":meta.line_index, "oracle_line":meta.oracle_line,
        "cost_text":meta.cost_text,"energy_payment":amount,"schema_version":2
    });
    let mut expected_price = expected_cost_schema(&mana_cost_to_json(mana), &meta.cost_text,
        false, false, false, false, 0, None, None, None, None, None, None);
    expected_price["energy_payment"] = json!(amount);
    expected.insert("zones".into(), json!(["graveyard"]));
    expected.insert("energy_payment".into(), json!(amount));
    if mana_is_nonzero(mana) || flags.tap_source || flags.sacrifice_source || flags.mana_ability
        || !flags.sorcery_speed || printed_cost != Some(meta.cost_text.as_str())
        || literal != meta.oracle_line || printed_amount != Some(amount)
        || expected_spec.as_object() != Some(body)
        || ability.cost_schema.as_ref() != Some(&expected_price)
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(reject());
    }
    let mut cost = base_cost(mana, false, false);
    cost.energy_payment = amount;
    stack_activation_for_version(ctx.schema_version, ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery, cost, ActivationRequirements::default(), None)
}

fn unearth_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(UNEARTH_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Unearth activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, UNEARTH, 1, Some(true), "Unearth")?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Unearth descriptor missing mana_cost"))?;
    let mana = checked_mana_vector(mana_value, false, "Unearth")?;
    let cost_text = exact_str(
        spec.get("cost_text").unwrap_or(&Value::Null),
        "Unearth cost_text",
    )?;
    require_ordinary_cost_text(cost_text, mana, "Unearth")?;
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        cost_text,
        false,
        false,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.effects != [json!({"op": "unearth", "action": "return"})]
    {
        return Err(LoweringError::native(
            "Unearth cost or effect differs from its verified descriptor",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        base_cost(mana, false, false),
        ActivationRequirements::default(),
        None,
    )
}

fn encore_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    catalog_cost_text: Option<&str>,
    catalog_mana: Option<ManaCost>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(ENCORE_CAPABILITY)
    {
        return Err(LoweringError::native(
            "Encore activation requires schema-v6 graveyard authority",
        ));
    }
    let spec = parse_handler_envelope(descriptor, ENCORE, 1, Some(true), "Encore")?;
    let mana_value = spec
        .get("mana_cost")
        .ok_or_else(|| LoweringError::native("Encore descriptor missing mana_cost"))?;
    let mana = checked_mana_vector(mana_value, false, "Encore")?;
    let cost_text = exact_str(
        spec.get("cost_text").unwrap_or(&Value::Null),
        "Encore cost_text",
    )?;
    let schema_cost_text = if let Some(cat_text) = catalog_cost_text {
        let expected_cat_text = format!("{cost_text}, exile this card from your graveyard");
        if cat_text != expected_cat_text || catalog_mana != Some(mana) {
            return Err(LoweringError::native(
                "Encore catalog cost differs from its verified descriptor",
            ));
        }
        expected_cat_text
    } else {
        cost_text.to_string()
    };
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        &schema_cost_text,
        false,
        false,
        false,
        true,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost) || ability.effects.is_empty() {
        return Err(LoweringError::native(
            "Encore cost or effect differs from its verified descriptor",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        ActivationCost {
            exile_source: true,
            ..base_cost(mana, false, false)
        },
        ActivationRequirements::default(),
        None,
    )
}

fn graveyard_copy_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    descriptor: &Value,
    mana: ManaCost,
) -> LoweringResult<AbilityKind> {
    let map = descriptor.as_object().ok_or_else(|| {
        LoweringError::native("Embalm/Eternalize requires its closed graveyard exile-copy carrier")
    })?;
    let keyword = map.get("keyword").and_then(Value::as_str);
    if ctx.schema_version < 6
        || ability.active_zone != "graveyard"
        || !ability.has_capability(GRAVEYARD_COPY_CAPABILITY)
        || map.get("handler_id").and_then(Value::as_str) != Some(GRAVEYARD_COPY)
        || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null))
        || map.get("event").and_then(Value::as_str) != Some("activate")
        || map.get("requires_complete_card_program") != Some(&json!(true))
        || !matches!(keyword, Some("embalm" | "eternalize"))
        || raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("exile_source") != Some(&json!(true))
        || raw.get("sorcery_speed") != Some(&json!(true))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("mana_ability") != Some(&json!(false))
        || ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "Embalm/Eternalize requires its closed graveyard exile-copy carrier",
        ));
    }
    let expected_cost = expected_cost_schema(
        &mana_cost_to_json(mana),
        &meta.cost_text,
        false,
        false,
        false,
        true,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost) || ability.target_schema.is_some() {
        return Err(LoweringError::native(
            "Embalm/Eternalize cost or target schema differs from source declarations",
        ));
    }
    stack_activation_for_version(
        ctx.schema_version,
        ActivationAccess::GraveyardOwner,
        ActivationTiming::Sorcery,
        ActivationCost {
            exile_source: true,
            ..base_cost(mana, false, false)
        },
        ActivationRequirements::default(),
        None,
    )
}

fn lower_hand_exile_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 || ability.active_zone != "hand" {
        return Err(LoweringError::native(
            "hand-exile mana activation requires schema-v6 hand zone",
        ));
    }
    let (catalogs, authorities) = partition_handlers(ability);
    if catalogs.len() != 1
        || authorities.len() != 1
        || handler_id(authorities[0]) != Some(HAND_EXILE_MANA)
    {
        return Err(LoweringError::native(
            "hand-exile mana activation requires its catalog and v6 authority handler",
        ));
    }
    let catalog = catalogs[0];
    let (raw, meta, mana, flags, mut expected) =
        parse_catalog_context(ctx, ability, catalog, "hand-exile mana activation")?;
    expected.insert("zones".into(), json!(["hand"]));
    expected.insert("exile_source".into(), json!(true));
    if mana_is_nonzero(mana)
        || flags.tap_source
        || flags.sacrifice_source
        || flags.sorcery_speed
        || !flags.mana_ability
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("builtin_semantic_key").is_some_and(|v| !v.is_null() && v.as_str() != Some(ability.key.as_str()))
        || raw.get("target_schema").is_some_and(|v| !v.is_null())
        || raw.get("mana_spend_restriction").is_some_and(|v| !v.is_null())
        || !catalog_matches(catalog, Value::Object(expected))
    {
        return Err(LoweringError::native(
            "hand-exile mana activation catalog retains an unported field or cost",
        ));
    }
    let raw_modes = raw.get("fixed_mana_outputs").ok_or_else(|| {
        LoweringError::native("hand-exile mana activation missing fixed_mana_outputs")
    })?;
    let ManaOutput::FixedBundle(bundle) = lower_fixed_modes(raw_modes)? else {
        return Err(LoweringError::native(
            "hand-exile mana activation requires a single FixedBundle output",
        ));
    };
    let mana_json = mana_cost_to_json(mana);
    let expected_descriptor = json!({
        "handler_id": HAND_EXILE_MANA,
        "schema_version": 6,
        "event": "activate",
        "ability": {
            "ability_id": meta.ability_id,
            "line_index": meta.line_index,
            "oracle_line": meta.oracle_line,
            "cost_text": meta.cost_text,
            "effect_text": meta.effect_text,
            "mana_cost": mana_json,
            "tap_source": false,
            "sacrifice_source": false,
            "life_payment": 0,
            "modes": raw_modes,
            "exile_source_from_hand": true,
        },
    });
    if authorities[0] != &expected_descriptor {
        return Err(LoweringError::native(
            "hand-exile mana activation descriptor differs from catalog",
        ));
    }
    if !ability.has_capability(FIXED_MANA_OUTPUT_CAPABILITY)
        || !ability.has_capability(HAND_EXILE_MANA_CAPABILITY)
    {
        return Err(LoweringError::native(
            "hand-exile mana activation requires fixed-output and hand-exile capabilities",
        ));
    }
    let expected_cost = expected_cost_schema(
        &mana_json,
        &meta.cost_text,
        false,
        false,
        false,
        true,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if ability.cost_schema.as_ref() != Some(&expected_cost)
        || ability.target_schema.is_some()
        || !ability.effects.is_empty()
    {
        return Err(LoweringError::native(
            "hand-exile mana activation cost, target, or effect schema differs from declarations",
        ));
    }
    let activation = ActivationSpec {
        access: ActivationAccess::HandOwner,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana,
            tap_source: false,
            untap_source: false,
            sacrifice_source: false,
            exile_source: true,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    activation.validate_for_version(None, ctx.schema_version).map_err(LoweringError::native)?;
    Ok(AbilityKind::Activated { activation })
}

pub(super) fn try_non_battlefield_access(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone == "hand" && ctx.schema_version >= 4 {
        let has_cycling = ability
            .handlers
            .iter()
            .any(|row| handler_id(row) == Some(CYCLING));
        if has_cycling || ctx.schema_version < 6 {
            return lower_cycling(ctx, ability).map(Some);
        }
        if ability
            .handlers
            .iter()
            .any(|row| handler_id(row) == Some(TYPECYCLING))
        {
            return lower_typecycling(ctx, ability).map(Some);
        }
        if ability
            .handlers
            .iter()
            .any(|row| handler_id(row) == Some(HAND_EXILE_MANA))
        {
            return lower_hand_exile_mana(ctx, ability).map(Some);
        }
        let (catalogs, authorities) = partition_handlers(ability);
        if catalogs.len() == 1 && authorities.len() == 1 {
            match handler_id(authorities[0]) {
                Some(FIXED_COUNTER_KEYWORD) => {
                    return lower_reinforce(ctx, ability, catalogs[0], authorities[0]).map(Some);
                }
                Some(NINJUTSU) => {
                    return lower_ninjutsu(ctx, ability, catalogs[0], authorities[0]).map(Some);
                }
                _ => {}
            }
        }
        if ability.handlers.len() == 1 && handler_id(&ability.handlers[0]) == Some(CATALOG) {
            return super::channel::lower_hand_catalog_activation(ctx, ability, &ability.handlers[0])
                .map(Some);
        }
        return lower_cycling(ctx, ability).map(Some);
    }

    if ability.active_zone == "graveyard" && ctx.schema_version >= 6 {
        let (catalogs, authorities) = partition_handlers(ability);
        if catalogs.is_empty() && authorities.len() == 1 {
            match handler_id(authorities[0]) {
                Some(UNEARTH) => return unearth_activation(ctx, ability, authorities[0]).map(Some),
                Some(ENCORE) => {
                    return encore_activation(ctx, ability, authorities[0], None, None).map(Some);
                }
                _ => {}
            }
        }
        if catalogs.len() == 1 && authorities.len() == 1 {
            match handler_id(authorities[0]) {
                Some(ENERGY_UNEARTH) =>
                    return energy_unearth_activation(ctx, ability, authorities[0], catalogs[0]).map(Some),
                Some(UNEARTH) => {
                    let catalog = catalogs[0];
                    let (_raw, _meta, _mana, flags, mut expected) =
                        parse_catalog_context(ctx, ability, catalog, "Unearth activation")?;
                    expected.insert("zones".into(), json!(["graveyard"]));
                    if !flags.sorcery_speed
                        || flags.tap_source
                        || flags.sacrifice_source
                        || flags.mana_ability
                        || !catalog_matches(catalog, Value::Object(expected))
                    {
                        return Err(LoweringError::native(
                            "Unearth activation catalog retains an unported field",
                        ));
                    }
                    return unearth_activation(ctx, ability, authorities[0]).map(Some);
                }
                Some(ENCORE) => {
                    let catalog = catalogs[0];
                    let (_raw, meta, mana, flags, mut expected) =
                        parse_catalog_context(ctx, ability, catalog, "Encore activation")?;
                    expected.insert("zones".into(), json!(["graveyard"]));
                    expected.insert("exile_source".into(), json!(true));
                    if !flags.sorcery_speed
                        || flags.tap_source
                        || flags.sacrifice_source
                        || flags.mana_ability
                        || !catalog_matches(catalog, Value::Object(expected))
                    {
                        return Err(LoweringError::native(
                            "Encore activation catalog retains an unported field",
                        ));
                    }
                    return encore_activation(
                        ctx,
                        ability,
                        authorities[0],
                        Some(&meta.cost_text),
                        Some(mana),
                    )
                    .map(Some);
                }
                Some(FIXED_COUNTER_KEYWORD) => {
                    return lower_scavenge(ctx, ability, catalogs[0], authorities[0]).map(Some);
                }
                _ => {}
            }
        }
        if catalogs.len() == 1
            && authorities.len() == 1
            && handler_id(authorities[0]) == Some(GRAVEYARD_COPY)
        {
            let catalog = catalogs[0];
            let (raw, meta, mana, _flags, mut expected) =
                parse_catalog_context(ctx, ability, catalog, "graveyard copy activation")?;
            expected.insert("zones".into(), json!(["graveyard"]));
            expected.insert("exile_source".into(), json!(true));
            if !catalog_matches(catalog, Value::Object(expected)) {
                return Err(LoweringError::native(
                    "Embalm/Eternalize catalog retains an unported field",
                ));
            }
            return graveyard_copy_activation(ctx, ability, raw, &meta, authorities[0], mana)
                .map(Some);
        }
    }

    if ability.active_zone == "exile" {
        return Err(LoweringError::native(
            "exile-zone activation lacks a closed native owner-zone authority",
        ));
    }

    // Note: Morph/Megamorph/Disguise/Cloak casting permissions are lowered in
    // `cast_permissions.rs` (`FaceDownMethod`). Turn-face-up is a special action
    // (CR 702.37e / 116.2b), not an activated ability in `ActivationSpec`.
    if ability.handlers.iter().any(|h| {
        matches!(
            handler_id(h),
            Some(id)
                if id.contains("turn_face_up")
                    || id.contains("turn-face-up")
                    || id.contains("morph")
                    || id.contains("disguise")
                    || id.contains("manifest")
                    || id.contains("cloak")
        )
    }) {
        return Err(LoweringError::native(
            "face-down turn-face-up is a special action (CR 702.37e), not an activated ability in ActivationSpec",
        ));
    }

    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    fn test_ctx(type_line: &str, abilities: Vec<AbilityIR>) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line: type_line.to_string(),
            ..FaceIR::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.to_string(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            trust_level: "trusted".to_string(),
            abilities,
            faces: vec![face],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn reinforce_fixture(
        amount: u32,
        mana: ManaCost,
        spec_cost_text: &str,
        effect_amount: u32,
    ) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
        let mana_json = mana_cost_to_json(mana);
        let cost_text = format!("{spec_cost_text}, Discard this card");
        let oracle_line = format!(
            "Reinforce {amount}—{spec_cost_text} ({cost_text}: Put {amount} +1/+1 counter on target creature.)"
        );
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: oracle_line.clone(),
            cost_text: cost_text.clone(),
            effect_text: format!("Put {amount} +1/+1 counter on target creature."),
        };
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let target_schema = reinforce_target_schema();
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), target_schema.clone());
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        payload.insert("zones".into(), json!(["hand"]));
        payload.insert("discard_source".into(), json!(true));
        let catalog = json!({
            "handler_id": CATALOG,
            "schema_version": 1,
            "event": "activate",
            "ability": Value::Object(payload),
        });
        let descriptor = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": amount,
                "cost_text": spec_cost_text,
                "line_index": 0,
                "mana_cost": mana_json,
                "mechanic": "reinforce",
                "oracle_line": oracle_line,
            },
        });
        let cost_schema = expected_cost_schema(
            &mana_json,
            &cost_text,
            false,
            false,
            true,
            false,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
        );
        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![COUNTER_KEYWORD_CAPABILITY.to_string()],
            target_schema: Some(target_schema),
            cost_schema: Some(cost_schema),
            effects: vec![json!({
                "op": "place_counters",
                "counter": "+1/+1",
                "amount": effect_amount,
                "card": "$target.0",
                "source": "$source",
            })],
            handlers: vec![descriptor, catalog],
            ..AbilityIR::default()
        }
    }

    fn ninjutsu_fixture(commander: bool, mana: ManaCost, cost_text: &str, choice_kind: &str) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
        let mana_json = mana_cost_to_json(mana);
        let prefix = if commander { "Commander Ninjutsu" } else { "Ninjutsu" };
        let oracle_line = format!(
            "{prefix} {cost_text} ({cost_text}, Return an unblocked attacker you control to hand: Put this card onto the battlefield from your hand tapped and attacking.)"
        );
        let full_cost_text = format!(
            "{cost_text}, reveal this card, return an unblocked attacking creature you control to its owner's hand"
        );
        let choice = json!({
            "another": false,
            "card_type": Value::Null,
            "count": 1,
            "kind": choice_kind,
            "predicate": {
                "colorless": Value::Null,
                "colors_all": [],
                "colors_any": [],
                "controller": "$actor",
                "exclude_ref": Value::Null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": Value::Null,
                "state_predicate": {
                    "attacking": true,
                    "blocking": Value::Null,
                    "counter_name": Value::Null,
                    "enchanted": Value::Null,
                    "entered_this_turn": false,
                    "equipped": Value::Null,
                    "minimum_counter_count": Value::Null,
                    "modified": Value::Null,
                    "monstrous": Value::Null,
                    "tapped": Value::Null,
                },
                "subtypes_all": [],
                "subtypes_any": [],
                "supertypes_all": [],
                "tapped": Value::Null,
                "token": Value::Null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"],
            },
            "zone": "battlefield",
        });
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: oracle_line.clone(),
            cost_text: full_cost_text.clone(),
            effect_text: "Put this card onto the battlefield tapped and attacking the same player or permanent.".to_string(),
        };
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed: false,
        };
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), Value::Null);
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        payload.insert(
            "zones".into(),
            if commander {
                json!(["hand", "command"])
            } else {
                json!(["hand"])
            },
        );
        payload.insert("choices".into(), json!([choice]));
        let catalog = json!({
            "handler_id": CATALOG,
            "schema_version": 1,
            "event": "activate",
            "ability": Value::Object(payload),
        });
        let descriptor = json!({
            "handler_id": NINJUTSU,
            "schema_version": 1,
            "event": "activate",
            "requires_complete_card_program": true,
            "ability": {
                "ability_id": "ab1",
                "commander": commander,
                "cost_text": cost_text,
                "line_index": 0,
                "mana_cost": mana_json,
                "oracle_line": oracle_line,
                "schema_version": 1,
            },
        });
        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![ENCORE_CAPABILITY.to_string()],
            target_schema: None,
            cost_schema: None,
            effects: vec![json!({
                "op": NINJUTSU_EFFECT_OP,
                "attack_target": "$context.fixed_combat_return",
            })],
            handlers: vec![descriptor, catalog],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn hand_discard_damage_keeps_activation_price_and_combat_target() {
        use crate::lowering::instructions::lower_instruction;
        use crate::lowering::targets::lower_targets;
        use _np_rules_native::game::artifacts::instruction::Operation;
        let mana = ManaCost { generic: 2, colored: [1, 0, 0, 0, 0, 0] };
        let mana_json = mana_cost_to_json(mana);
        // Eiganjo, Seat of the Empire's captured Channel descriptor.
        let key = "7edb3d15-4f70-4ebe-8c5e-caf6a225076d:ability:ab2";
        let meta = SourceMeta {
            ability_id: "ab2".to_string(),
            line_index: 1,
            oracle_line: "Channel — {2}{W}, Discard this card: It deals 4 damage to target attacking or blocking creature. This ability costs {1} less to activate for each legendary creature you control.".into(),
            cost_text: "{2}{W}, Discard this card".into(),
            effect_text: "It deals 4 damage to target attacking or blocking creature.".into(),
        };
        let flags = ActivationFlags {
            tap_source: false, sacrifice_source: false, mana_ability: false, sorcery_speed: false,
        };
        let target = json!({
            "categories": ["permanent"], "count": 1, "zones": ["battlefield"],
            "types_any": ["creature"], "combat_state": "attacking_or_blocking"
        });
        let seed = json!({
            "builtin_semantic_key": key, "fixed_mana_outputs": [], "target_schema": target
        });
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, seed.as_object().unwrap());
        payload.insert("zones".into(), json!(["hand"]));
        payload.insert("discard_source".into(), json!(true));
        let reduction = json!({
            "schema_version": 1, "scope": "controller_zone", "counter_name": null,
            "exclude_source": false, "exclude_attached_object": false,
            "query": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [],
                "supertypes_all": ["legendary"], "tapped": null, "token": null,
                "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]
            }
        });
        payload.insert("ability_local_mana_reduction".into(), reduction.clone());
        let mut cost = expected_cost_schema(
            &mana_json, &meta.cost_text, false, false, true, false, 0,
            None, None, None, None, None, None,
        );
        cost["ability_local_mana_reduction"] = reduction;
        let ability = AbilityIR {
            key: key.into(),
            ability_id: "ability:ab2".into(),
            face_id: Some("front".into()),
            event: "activate".into(),
            active_zone: "hand".into(),
            trust_level: "trusted".into(),
            capability_dependencies: [
                "activation.mana_cost.ability_local_public_value",
                "activation.source_zone_change.fixed", "damage.source.stack_current_or_lki",
                "damage.amount.positive", "state_query.permanent.public_state_predicate",
                "damage.result.multitype_permanent", "target.revalidate_resolution",
            ].into_iter().map(str::to_owned).collect(),
            target_schema: Some(target.clone()),
            cost_schema: Some(cost),
            effects: vec![json!({
                "op": "damage", "amount": 4, "source": "$source", "target": "$target.0"
            })],
            handlers: vec![json!({
                "handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": payload
            })],
            ..AbilityIR::default()
        };
        let (record, mut program) = test_ctx("Legendary Land", vec![ability]);
        let ab = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(ab).unwrap();
        let Some(AbilityKind::Activated { activation }) = try_non_battlefield_access(&ctx, ab).unwrap()
        else {
            panic!("expected a channel activation");
        };
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert!(activation.cost.discard_source);
        assert_eq!(activation.cost.mana, mana);
        assert!(activation.requirements.local_mana_adjustment.is_some());
        let targets = lower_targets(&ctx, &target).unwrap();
        assert!(matches!(targets.as_slice(), [_np_rules_native::game::artifacts::TargetRequirement::Object { predicate }]
            if predicate.combat_state
                == Some(CombatStateFilter::AttackingOrBlocking)));
        assert_eq!(
            lower_instruction(&ctx, &ab.effects[0], &targets).unwrap(),
            Operation::Damage { target: 0, amount: 4 }
        );
        let mut wrong = target;
        wrong["combat_state"] = json!("attacking");
        assert!(lower_instruction(&ctx, &ab.effects[0], &lower_targets(&ctx, &wrong).unwrap()).is_err());
        wrong.as_object_mut().unwrap().remove("combat_state");
        assert!(lower_instruction(&ctx, &ab.effects[0], &lower_targets(&ctx, &wrong).unwrap()).is_err());
        program.abilities[0].cost_schema.as_mut().unwrap()["discard_source"] = json!(false);
        let ab = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(ab).unwrap();
        assert!(try_non_battlefield_access(&ctx, ab).is_err());
        assert!(lower_instruction(&ctx, &ab.effects[0], &targets).is_err());
    }

    #[test]
    fn hand_exile_mana_matches_the_pinned_key_and_output() {
        for (symbol, index) in [("R", 3), ("G", 4)] {
            let key = "test:ability:ab1";
            let text = "Exile this card from your hand";
            let mana = json!({"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0});
            let mut bundle = json!({"B":0,"C":0,"G":0,"R":0,"U":0,"W":0});
            bundle[symbol] = json!(1);
            let modes = json!([{"bundle":bundle}]);
            let effect = format!("Add {{{symbol}}}.");
            let meta = SourceMeta {
                ability_id:"ab1".into(), line_index:0, cost_text:text.into(),
                oracle_line:format!("{text}: {effect}"), effect_text:effect,
            };
            let flags = ActivationFlags {
                tap_source:false, sacrifice_source:false, sorcery_speed:false, mana_ability:true,
            };
            let seed = json!({"builtin_semantic_key":key,"fixed_mana_outputs":modes});
            let mut raw = expected_catalog_map(&meta, &mana, flags, seed.as_object().unwrap());
            raw.insert("zones".into(),json!(["hand"]));
            raw.insert("exile_source".into(),json!(true));
            let mut ab = AbilityIR {
                key:key.into(), ability_id:"ability:ab1".into(), face_id:Some("front".into()),
                event:"activate".into(), active_zone:"hand".into(), trust_level:"trusted".into(),
                capability_dependencies:vec![FIXED_MANA_OUTPUT_CAPABILITY.into(), HAND_EXILE_MANA_CAPABILITY.into()],
                cost_schema:Some(expected_cost_schema(&mana,text,false,false,false,true,0,None,None,None,None,None,None)),
                handlers:vec![
                    json!({"handler_id":CATALOG,"schema_version":1,"event":"activate","ability":raw}),
                    json!({"handler_id":HAND_EXILE_MANA,"schema_version":6,"event":"activate","ability":{
                        "ability_id":"ab1","line_index":0,"oracle_line":meta.oracle_line,
                        "cost_text":text,"effect_text":meta.effect_text,"mana_cost":mana,
                        "tap_source":false,"sacrifice_source":false,"life_payment":0,
                        "modes":modes,"exile_source_from_hand":true
                    }})
                ],
                ..Default::default()
            };
            let (rec, prog) = test_ctx("Creature", vec![ab.clone()]);
            let ctx = LoweringContext::new(&rec,&prog,6);
            let AbilityKind::Activated { activation } = lower_hand_exile_mana(&ctx,&ab).unwrap() else { panic!() };
            let mut expected = [0;6];
            expected[index] = 1;
            assert_eq!(activation.result, ActivationResult::Mana(ManaOutput::FixedBundle(expected)));
            ab.handlers[0]["ability"]["builtin_semantic_key"] = json!("unrelated");
            assert!(lower_hand_exile_mana(&ctx,&ab).is_err());
            ab.handlers[0]["ability"]["builtin_semantic_key"] = json!(key);
            ab.handlers[1]["ability"]["modes"] = json!([]);
            assert!(lower_hand_exile_mana(&ctx,&ab).is_err());
        }
    }

    #[test]
    fn reinforce_lowers_to_hand_owner_stack_activation() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let ab = reinforce_fixture(1, mana, "{1}{R}", 1);
        let (record, program) = test_ctx("Creature — Elemental Shaman", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let Some(AbilityKind::Activated { activation }) =
            try_non_battlefield_access(&ctx, &program.abilities[0]).expect("reinforce lowers")
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert_eq!(activation.cost.mana, mana);
        assert_eq!(activation.result, ActivationResult::Stack);
        assert!(activation.cost.discard_source);
        assert!(!activation.cost.exile_source);
        assert!(!activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(activation.validate(None).is_ok());
    }

    #[test]
    fn reinforce_rejects_mismatched_counter_amount() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let ab = reinforce_fixture(2, mana, "{1}{R}", 1);
        let (record, program) = test_ctx("Creature — Elemental Shaman", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn variable_reinforce_requires_matched_catalog_price_and_counter_operand() {
        let mana = ManaCost { generic:0, colored:[2,0,0,0,0,0] };
        let mut ab = reinforce_fixture(1,mana,"{X}{W}{W}",1);
        ab.handlers.remove(0);
        ab.handlers[0]["ability"]["announced_x_symbols"] = json!(1);
        ab.cost_schema.as_mut().unwrap()["announced_x_symbols"] = json!(1);
        ab.effects[0]["amount"] = json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1});
        ab.capability_dependencies = [
            "activation.mana_cost.announced_x","activation.mana_cost.announced_x_source_discard",
            "activation.source_zone_change.fixed","quantity_expression.declared_effect_amount",
            "counter.producer.fixed_effect","target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let (record,prog) = test_ctx("Creature",vec![ab.clone()]);
        let ctx = LoweringContext::new(&record,&prog,6);
        let lower = |ab: &AbilityIR| crate::lowering::activations::lower_object_costs(&ctx,ab);
        assert_eq!(lower(&ab).unwrap().unwrap().x_units,1);
        let bound = ctx.for_ability(&prog.abilities[0]).unwrap();
        let op = crate::lowering::instructions::lower_instruction(&bound,&ab.effects[0],
            &[_np_rules_native::game::artifacts::TargetRequirement::Creature]).unwrap();
        assert!(matches!(op,_np_rules_native::game::artifacts::Operation::AddCountersAmount { target:0,.. }));
        ab.effects[0]["amount"]["coefficient"] = json!(2);
        assert!(lower(&ab).is_err());
        ab.effects[0]["amount"]["coefficient"] = json!(1);
        ab.handlers[0]["ability"]["discard_source"] = json!(false);
        assert!(lower(&ab).is_err());
    }

    #[test]
    fn channel_announced_x_is_shared_between_hand_activation_and_payment() {
        let mana = ManaCost { generic: 0, colored: [0, 1, 0, 0, 0, 0] };
        let mut ab = reinforce_fixture(1, mana, "{X}{U}", 1);
        ab.handlers.remove(0);
        ab.handlers[0]["ability"]["announced_x_symbols"] = json!(1);
        ab.cost_schema.as_mut().unwrap()["announced_x_symbols"] = json!(1);
        ab.effects = vec![json!({
            "op":"apply_source_characteristics_until_end_of_turn", "announced_target_count": true,
            "cards":"$targets","keywords":["Flying"],"power":0,"toughness":0,"schema_version":6,
            "maximum_targets":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        })];
        ab.capability_dependencies = [
            "activation.mana_cost.announced_x", "activation.mana_cost.announced_x_source_discard",
            "activation.source_zone_change.fixed", "quantity_expression.declared_effect_amount",
        ].into_iter().map(str::to_owned).collect();
        let raw = &mut ab.handlers[0]["ability"];
        raw["cost_text"] = json!("{X}{U}, Discard this card");
        raw["oracle_line"] = json!("Channel — {X}{U}, Discard this card: X target creatures gain flying until end of turn.");
        raw["effect_text"] = json!("X target creatures gain flying until end of turn.");
        ab.cost_schema.as_mut().unwrap()["text"] = raw["cost_text"].clone();
        let (record, program) = test_ctx("Creature", vec![ab.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let supplemental = crate::lowering::activations::lower_object_costs(&ctx, &ab).unwrap().unwrap();
        assert_eq!(supplemental.x_units, 1);
        let Some(AbilityKind::Activated { activation }) = try_non_battlefield_access(&ctx, &ab).unwrap() else {
            panic!("expected hand-owner Channel activation");
        };
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert!(activation.cost.discard_source);
        assert_eq!(activation.cost.mana, mana);
        let schema = json!({"categories":["permanent"],"count_parameter":{
            "parameter":"x","schema_version":1,"selection":"exact"},
            "types_any":["creature"],"zones":["battlefield"]});
        let mut modifier = ab.clone();
        modifier.target_schema = Some(schema.clone());
        modifier.handlers[0]["ability"]["target_schema"] = schema.clone();
        modifier.capability_dependencies.extend([
            "continuous.resolution.fixed_characteristics_until_end_of_turn".into(),
            "continuous.resolution.fixed_target_characteristic_set".into(),
            "target.revalidate_resolution".into(),
            "target.cardinality.mana_announced_x".into(),
        ]);
        let bound = ctx.for_ability(&modifier).unwrap().for_instruction(0);
        let groups = crate::lowering::targets::lower_target_groups(&bound,&schema).unwrap();
        assert!(matches!(crate::lowering::instructions::lower_instruction_with_groups(
            &bound, &modifier.effects[0], &[], &groups, &mut vec![]).unwrap(),
            _np_rules_native::game::artifacts::Operation::ModifyAnnouncedCreatures { .. }));
        let mut damage = ab.clone();
        damage.target_schema = None;
        damage.handlers[0]["ability"]["target_schema"] = Value::Null;
        damage.capability_dependencies.extend([
            "damage.batch.fixed_set".into(), "damage.amount.positive".into(),
            "damage.source.stack_current_or_lki".into(), "damage.result.multitype_permanent".into(),
        ]);
        damage.effects = vec![json!({"op":"damage_fixed_set","source":"$source","amount":{
            "kind":"cast_x_effect_amount","schema_version":1,"coefficient":1},
            "groups":[{"kind":"permanents","controller_relation":"any","target_controller":null,
                "query":{"zones":["battlefield"],"types_all":["creature"],"keywords_all":["flying"]}}]})];
        let bound = ctx.for_ability(&damage).unwrap().for_instruction(0);
        assert!(matches!(crate::lowering::instructions::lower_instruction_with_groups(
            &bound, &damage.effects[0], &[], &[], &mut vec![]).unwrap(),
            _np_rules_native::game::artifacts::Operation::DamageBatch { .. }));
        for mutation in 0..4 {
            let mut bad = ab.clone();
            match mutation {
                0 => bad.handlers[0]["ability"]["announced_x_symbols"] = json!(2),
                1 => bad.handlers[0]["ability"]["oracle_line"] = json!("Channel — {U}, Discard this card: X target creatures gain flying until end of turn."),
                2 => bad.handlers[0]["ability"]["mana"]["U"] = json!(2),
                _ => { bad.capability_dependencies.pop(); }
            }
            assert!(crate::lowering::activations::lower_object_costs(&ctx, &bad).is_err());
        }
    }

    #[test]
    fn reinforce_rejects_pre_v6_schema() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let ab = reinforce_fixture(1, mana, "{1}{R}", 1);
        let (record, program) = test_ctx("Creature — Elemental Shaman", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 5);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    fn scavenge_fixture(
        amount: u32,
        mana: ManaCost,
        spec_cost_text: &str,
        effect_amount: u32,
        sorcery_speed: bool,
    ) -> AbilityIR {
        let key = "00000000-0000-0000-0000-000000000001:ability:ab1".to_string();
        let mana_json = mana_cost_to_json(mana);
        let cost_text = format!("{spec_cost_text}, Exile this card from your graveyard");
        let oracle_line = format!(
            "Scavenge {spec_cost_text} ({cost_text}: Put a number of +1/+1 counters equal to this card's power on target creature. Scavenge only as a sorcery.)"
        );
        let meta = SourceMeta {
            ability_id: "ab1".to_string(),
            line_index: 0,
            oracle_line: oracle_line.clone(),
            cost_text: cost_text.clone(),
            effect_text: format!("Put {amount} +1/+1 counters on target creature."),
        };
        let flags = ActivationFlags {
            tap_source: false,
            sacrifice_source: false,
            mana_ability: false,
            sorcery_speed,
        };
        let target_schema = reinforce_target_schema();
        let mut seed = Map::new();
        seed.insert("builtin_semantic_key".into(), json!(&key));
        seed.insert("fixed_mana_outputs".into(), json!([]));
        seed.insert("color_set_mana_output".into(), Value::Null);
        seed.insert("mana_spend_restriction".into(), Value::Null);
        seed.insert("target_schema".into(), target_schema.clone());
        let mut payload = expected_catalog_map(&meta, &mana_json, flags, &seed);
        payload.insert("zones".into(), json!(["graveyard"]));
        payload.insert("exile_source".into(), json!(true));
        let catalog = json!({
            "handler_id": CATALOG,
            "schema_version": 1,
            "event": "activate",
            "ability": Value::Object(payload),
        });
        let descriptor = json!({
            "handler_id": FIXED_COUNTER_KEYWORD,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab1",
                "amount": amount,
                "cost_text": spec_cost_text,
                "line_index": 0,
                "mana_cost": mana_json,
                "mechanic": "scavenge",
                "oracle_line": oracle_line,
            },
        });
        let cost_schema = expected_cost_schema(
            &mana_json,
            &cost_text,
            false,
            false,
            false,
            true,
            0,
            None,
            None,
            None,
            None,
            None,
            None,
        );
        AbilityIR {
            key,
            ability_id: "ability:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "graveyard".to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![COUNTER_KEYWORD_CAPABILITY.to_string()],
            target_schema: Some(target_schema),
            cost_schema: Some(cost_schema),
            effects: vec![json!({
                "op": "place_counters",
                "counter": "+1/+1",
                "amount": effect_amount,
                "card": "$target.0",
                "source": "$source",
            })],
            handlers: vec![descriptor, catalog],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn scavenge_lowers_to_graveyard_owner_sorcery_stack_activation() {
        let mana = ManaCost {
            generic: 6,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let ab = scavenge_fixture(5, mana, "{6}{B}", 5, true);
        let (record, program) = test_ctx("Creature — Zombie Wurm", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let Some(AbilityKind::Activated { activation }) =
            try_non_battlefield_access(&ctx, &program.abilities[0]).expect("scavenge lowers")
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);
        assert_eq!(activation.result, ActivationResult::Stack);
        assert!(activation.cost.exile_source);
        assert!(!activation.cost.discard_source);
        assert!(!activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(activation.validate(None).is_ok());
    }

    #[test]
    fn scavenge_allows_zero_mana_cost_slitherhead_shape() {
        let mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let ab = scavenge_fixture(1, mana, "{0}", 1, true);
        let (record, program) = test_ctx("Creature — Plant Zombie", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let Some(AbilityKind::Activated { activation }) =
            try_non_battlefield_access(&ctx, &program.abilities[0]).expect("zero-mana scavenge lowers")
        else {
            panic!("expected Activated");
        };
        assert_eq!(activation.access, ActivationAccess::GraveyardOwner);
        assert_eq!(activation.timing, ActivationTiming::Sorcery);
        assert_eq!(activation.cost.mana, mana);
        assert!(activation.cost.exile_source);
        assert!(activation.validate(None).is_ok());
    }

    #[test]
    fn scavenge_rejects_mismatched_counter_amount() {
        let mana = ManaCost {
            generic: 5,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let ab = scavenge_fixture(2, mana, "{5}{G}", 3, true);
        let (record, program) = test_ctx("Creature — Insect", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn scavenge_rejects_instant_speed() {
        let mana = ManaCost {
            generic: 5,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let ab = scavenge_fixture(2, mana, "{5}{G}", 2, false);
        let (record, program) = test_ctx("Creature — Insect", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn scavenge_rejects_pre_v6_schema() {
        let mana = ManaCost {
            generic: 5,
            colored: [0, 0, 0, 0, 1, 0],
        };
        let ab = scavenge_fixture(2, mana, "{5}{G}", 2, true);
        let (record, program) = test_ctx("Creature — Insect", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 5);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).unwrap().is_none());
        let (catalogs, authorities) = partition_handlers(&program.abilities[0]);
        assert!(lower_scavenge(&ctx, &program.abilities[0], catalogs[0], authorities[0]).is_err());
    }

    #[test]
    fn ninjutsu_parses_strictly_and_fails_closed_with_ast_gap_diagnostic() {
        let mana = ManaCost {
            generic: 2,
            colored: [0, 2, 0, 0, 0, 0],
        };
        let ab = ninjutsu_fixture(false, mana, "{2}{U}{U}", NINJUTSU_RETURN_CHOICE_KIND);
        let (record, program) = test_ctx("Legendary Creature — Human Ninja", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let parsed = parse_ninjutsu_spec(
            &ctx,
            &program.abilities[0],
            &program.abilities[0].handlers[1],
            &program.abilities[0].handlers[0],
        )
        .expect("ninjutsu spec parses");
        assert!(!parsed.commander);
        assert_eq!(parsed.mana, mana);
        assert_eq!(parsed.cost_text, "{2}{U}{U}");
        let activation = build_ninjutsu_activation_spec(&parsed).expect("typed spec validates");
        assert_eq!(activation.access, ActivationAccess::HandOwner);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert_eq!(activation.result, ActivationResult::Stack);
        assert_eq!(activation.cost.mana, mana);
        assert!(!activation.cost.exile_source);
        assert!(!activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(activation.validate_for_version(None, 5).is_err());
        assert!(activation.validate_for_version(None, 6).is_ok());
        let lowered = try_non_battlefield_access(&ctx, &program.abilities[0])
            .expect("ninjutsu lowers cleanly")
            .expect("ninjutsu produces AbilityKind");
        assert_eq!(lowered, AbilityKind::Activated { activation });
    }

    #[test]
    fn commander_ninjutsu_lowers_with_hand_or_command_owner_access() {
        let mana = ManaCost {
            generic: 0,
            colored: [0, 1, 1, 0, 0, 0],
        };
        let ab = ninjutsu_fixture(true, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        let (record, program) = test_ctx("Legendary Creature — Human Ninja", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let parsed = parse_ninjutsu_spec(
            &ctx,
            &program.abilities[0],
            &program.abilities[0].handlers[1],
            &program.abilities[0].handlers[0],
        )
        .expect("commander ninjutsu spec parses with hand+command zones");
        assert!(parsed.commander);
        let activation = build_ninjutsu_activation_spec(&parsed).expect("commander spec validates");
        assert_eq!(activation.access, ActivationAccess::HandOrCommandOwner);
        assert_ne!(activation.access, ActivationAccess::HandOwner);
        assert!(activation.validate_for_version(None, 5).is_err());
        assert!(activation.validate_for_version(None, 6).is_ok());
        let lowered = try_non_battlefield_access(&ctx, &program.abilities[0])
            .expect("commander ninjutsu lowers cleanly")
            .expect("commander ninjutsu produces AbilityKind");
        assert_eq!(lowered, AbilityKind::Activated { activation });
    }

    #[test]
    fn ninjutsu_typed_spec_enforces_unblocked_attacker_and_owner_hand_return() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let ab = ninjutsu_fixture(false, mana, "{1}{U}", NINJUTSU_RETURN_CHOICE_KIND);
        let (record, program) = test_ctx("Creature — Human Ninja", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let parsed = parse_ninjutsu_spec(
            &ctx,
            &program.abilities[0],
            &program.abilities[0].handlers[1],
            &program.abilities[0].handlers[0],
        )
        .expect("ninjutsu spec parses");
        let activation = build_ninjutsu_activation_spec(&parsed).expect("typed spec validates");
        let selected = activation
            .cost
            .selected_cost
            .as_ref()
            .expect("selected return cost required");
        assert_eq!(selected.operation, SelectedOperation::ReturnToOwnerHand);
        assert_eq!(selected.access, PayerAccess::ControlledBattlefield);
        assert_eq!(selected.source_relation, SourceRelation::Another);
        assert_eq!(selected.count, 1);
        let predicate = selected.predicate.as_ref().expect("predicate required");
        assert_eq!(predicate.zones, vec![Zone::Battlefield]);
        assert_eq!(predicate.controller, ControllerRelation::Any);
        assert!(predicate.owner.is_none());
        assert_eq!(predicate.types_all, vec![CardType::Creature]);
        assert_eq!(
            predicate.combat_state,
            Some(CombatStateFilter::UnblockedAttacking)
        );
    }

    #[test]
    fn ninjutsu_rejects_blocked_attacker_and_owner_restriction() {
        let mana = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let mut blocked = ninjutsu_fixture(false, mana, "{1}{U}", NINJUTSU_RETURN_CHOICE_KIND);
        blocked.handlers[1]["ability"]["choices"][0]["predicate"]["state_predicate"]["blocking"] =
            json!(true);
        let (record, program) = test_ctx("Creature — Ninja", vec![blocked]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());

        let mut owner_locked = ninjutsu_fixture(false, mana, "{1}{U}", NINJUTSU_RETURN_CHOICE_KIND);
        owner_locked.handlers[1]["ability"]["choices"][0]["predicate"]["owner"] = json!("$actor");
        let (record, program) = test_ctx("Creature — Ninja", vec![owner_locked]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn ninjutsu_rejects_mismatched_prefix_cost_text_source_flags_effect_and_pre_v6() {
        let mana = ManaCost {
            generic: 0,
            colored: [0, 1, 1, 0, 0, 0],
        };
        // Normal descriptor with Commander Ninjutsu oracle prefix.
        let mut bad_prefix = ninjutsu_fixture(false, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        let cmd_line = "Commander Ninjutsu {U}{B} ({U}{B}, Return an unblocked attacker you control to hand: Put this card onto the battlefield from your hand tapped and attacking.)";
        bad_prefix.handlers[0]["ability"]["oracle_line"] = json!(cmd_line);
        bad_prefix.handlers[1]["ability"]["oracle_line"] = json!(cmd_line);
        let (record, program) = test_ctx("Creature — Ninja", vec![bad_prefix]);
        assert!(try_non_battlefield_access(&LoweringContext::new(&record, &program, 6), &program.abilities[0]).is_err());

        // Missing reveal clause in catalog cost_text.
        let mut bad_cost = ninjutsu_fixture(false, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        bad_cost.handlers[1]["ability"]["cost_text"] = json!("{U}{B}");
        let (record, program) = test_ctx("Creature — Ninja", vec![bad_cost]);
        assert!(try_non_battlefield_access(&LoweringContext::new(&record, &program, 6), &program.abilities[0]).is_err());

        // Reject discard_source=true and exile_source=true.
        for field in ["discard_source", "exile_source"] {
            let mut bad_flag = ninjutsu_fixture(false, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
            bad_flag.handlers[1]["ability"][field] = json!(true);
            let (record, program) = test_ctx("Creature — Ninja", vec![bad_flag]);
            assert!(try_non_battlefield_access(&LoweringContext::new(&record, &program, 6), &program.abilities[0]).is_err());
        }

        // Reject wrong attack_target binding.
        let mut bad_effect = ninjutsu_fixture(false, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        bad_effect.effects = vec![json!({
            "op": NINJUTSU_EFFECT_OP,
            "attack_target": "$target.0",
        })];
        let (record, program) = test_ctx("Creature — Ninja", vec![bad_effect]);
        assert!(try_non_battlefield_access(&LoweringContext::new(&record, &program, 6), &program.abilities[0]).is_err());

        // Reject pre-v6 schema.
        let pre_v6 = ninjutsu_fixture(false, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        let (record, program) = test_ctx("Creature — Ninja", vec![pre_v6]);
        assert!(try_non_battlefield_access(&LoweringContext::new(&record, &program, 5), &program.abilities[0]).is_err());
    }

    #[test]
    fn commander_ninjutsu_rejects_missing_command_zone() {
        let mana = ManaCost {
            generic: 0,
            colored: [0, 1, 1, 0, 0, 0],
        };
        let mut ab = ninjutsu_fixture(true, mana, "{U}{B}", NINJUTSU_RETURN_CHOICE_KIND);
        ab.handlers[1]["ability"]["zones"] = json!(["hand"]);
        let (record, program) = test_ctx("Legendary Creature — Human Ninja", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(try_non_battlefield_access(&ctx, &program.abilities[0]).is_err());
    }

    #[test]
    fn ninjutsu_rejects_malformed_choice_kind() {
        let mana = ManaCost {
            generic: 2,
            colored: [0, 2, 0, 0, 0, 0],
        };
        let ab = ninjutsu_fixture(false, mana, "{2}{U}{U}", "sacrifice_attacker");
        let (record, program) = test_ctx("Creature — Ninja", vec![ab]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let err = try_non_battlefield_access(&ctx, &program.abilities[0])
            .expect_err("wrong choice kind must fail closed")
            .to_string();
        assert!(err.contains("return_unblocked_attacker_to_owner_hand predicate"));
    }
}
