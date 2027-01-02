//! Public entry points and compound fragment dispatch for combat restriction lowering.

use serde_json::{Map, Value};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_bool, exact_i32, exact_str, exact_u64, is_version_one, keyword_from_name, mana_color_from_symbol, require_keys};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::{lower_object_predicate, lower_object_predicate_ext};
use np_card_program::artifacts::continuous::RecipientBinding;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use np_card_program::artifacts::{AbilityKind, CardType, Keyword, ManaColor, Operation, TargetRequirement};
use np_card_program::combat_spec::declaration::DeclarationRestriction;
use np_card_program::combat_spec::restrictions::AttackTaxScope;
use np_card_program::layer_spec::Modifier;
use np_game_types::object::Zone;
use super::conditional_restrictions::*;
use super::declaration_restrictions_global;
use super::evasion_and_block::*;
use super::shared::*;

/// Parse an `ability.static.declaration-cost.v1` fragment into its closed
/// `(AttackTaxScope, fixed_generic_mana, enchantment_scaled)` descriptor.
pub fn lower_attack_tax_spec(raw: &Value) -> LoweringResult<(AttackTaxScope, Option<u32>, bool)> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("declaration-cost fragment must be an object"))?;
    if let Some(raw_decls) = map.get("declarations") {
        let decls = raw_decls.as_array().ok_or_else(|| {
            LoweringError::native("declaration_cost.declarations must be an array")
        })?;
        if decls.len() != 1 || decls[0].as_str() != Some("attack") {
            return Err(LoweringError::native(format!(
                "unsupported attack tax declarations {decls:?}"
            )));
        }
    }
    let template_id = map.get("template_id").and_then(Value::as_str);
    let scope_raw = exact_str(
        map.get("scope").unwrap_or(&Value::Null),
        "declaration_cost.scope",
    )?;
    let includes_planeswalkers = map
        .get("includes_planeswalkers")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let scope = if template_id == Some("source-controller-fixed-mana-attack-tax-planeswalker-v1") {
        if scope_raw != "source_planeswalkers"
            || map.get("includes_planeswalkers").and_then(Value::as_bool) == Some(false)
        {
            return Err(LoweringError::native(format!(
                "planeswalker-only attack tax template requires scope \"source_planeswalkers\" and planeswalker inclusion, got scope={scope_raw:?}"
            )));
        }
        AttackTaxScope::PlaneswalkerOnly
    } else {
        match scope_raw {
            "source_controller" if !includes_planeswalkers => AttackTaxScope::PlayerOnly,
            "source_controller" | "source_planeswalkers" => AttackTaxScope::PlayerOrPlaneswalker,
            "global" | "all" => AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported attack tax scope {other:?}"
                )));
            }
        }
    };
    match map.get("source_condition") {
        None | Some(Value::Null) => {}
        Some(other) => {
            return Err(LoweringError::native(format!(
                "unsupported attack tax source_condition {other:?}"
            )));
        }
    }
    let dynamic_kind = map.get("mana_calculation").and_then(Value::as_str);
    let enchantment_scaled = dynamic_kind == Some("source_controller_enchantment_count");
    let mana_field = map
        .get("generic_mana")
        .filter(|v| !v.is_null())
        .or_else(|| map.get("mana_cost").filter(|v| !v.is_null()))
        .or_else(|| map.get("mana").filter(|v| !v.is_null()));
    let fixed_generic = match mana_field {
        None => None,
        Some(Value::Number(n)) => {
            let v = n.as_u64().ok_or_else(|| {
                LoweringError::native("attack tax generic mana must be a non-negative integer")
            })?;
            Some(
                u32::try_from(v).map_err(|_| {
                    LoweringError::native("attack tax generic mana exceeds u32 range")
                })?,
            )
        }
        Some(Value::Object(mana_map)) => {
            if mana_map.is_empty() && enchantment_scaled {
                None
            } else if mana_map.len() != 1 {
                return Err(LoweringError::native(
                    "attack tax mana map must contain strictly the single key \"GENERIC\"",
                ));
            } else {
                let generic_val = mana_map.get("GENERIC").ok_or_else(|| {
                    LoweringError::native(
                        "attack tax mana map supports strictly pure \"GENERIC\" mana",
                    )
                })?;
                let v = generic_val.as_u64().filter(|&n| n > 0).ok_or_else(|| {
                    LoweringError::native("attack tax mana.GENERIC must be a positive integer")
                })?;
                Some(u32::try_from(v).map_err(|_| {
                    LoweringError::native("attack tax generic mana exceeds u32 range")
                })?)
            }
        }
        Some(Value::String(s)) => {
            let trimmed = s.trim();
            if let Some(inner) = trimmed.strip_prefix('{').and_then(|r| r.strip_suffix('}')) {
                if inner == "X" {
                    None
                } else {
                    Some(inner.parse::<u32>().map_err(|_| {
                        LoweringError::native(format!("unsupported attack tax mana symbol {s:?}"))
                    })?)
                }
            } else {
                return Err(LoweringError::native(format!(
                    "unsupported attack tax mana string {s:?}"
                )));
            }
        }
        Some(_) => {
            return Err(LoweringError::native(
                "unsupported attack tax generic mana operand",
            ));
        }
    };
    if let Some(value) = fixed_generic {
        let expected = format!("{{{value}}}");
        for key in ["printed_cost", "printed"] {
            if let Some(raw_printed) = map.get(key).filter(|v| !v.is_null()) {
                let printed = exact_str(raw_printed, key)?;
                if printed.trim() != expected {
                    return Err(LoweringError::native(format!(
                        "attack tax {key} {printed:?} does not match generic mana {expected}"
                    )));
                }
            }
        }
    }
    Ok((scope, fixed_generic, enchantment_scaled))
}

pub(super) fn lower_declaration_restriction_fragment(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: Option<&str>,
) -> LoweringResult<AbilityKind> {
    match template_id {
        Some(template @ (ATTACK_ONLY_ALONE | ATTACKED_PLAYER_THIS_TURN | OTHER_DECLARATIONS_MINIMUM
            | GLOBAL_ONE_ATTACK | GLOBAL_TWO_ATTACK | GLOBAL_ONE_BLOCK | GLOBAL_TWO_BLOCK
            | ATTACHED_CONTROLLER_ATTACK | ATTACHED_CONTROLLER_BLOCK)) =>
            lower_participation_rule(ctx, val, template),
        Some(TEMPLATE_POWER_EVASION) => lower_blocker_stat_evasion(ctx, val),
        Some(TEMPLATE_SOURCE_STAT_EVASION) => {
            lower_source_stat_evasion(ctx, val, TEMPLATE_SOURCE_STAT_EVASION)
        }
        Some(TEMPLATE_SOURCE_POWER_EVASION) => {
            lower_source_stat_evasion(ctx, val, TEMPLATE_SOURCE_POWER_EVASION)
        }
        Some(TEMPLATE_MINIMUM_BLOCKERS) => lower_minimum_blockers(ctx, val),
        Some(TEMPLATE_ATTACK_PROHIBITION) => lower_attack_prohibition(ctx, val),
        Some(TEMPLATE_ATTACK_BLOCK_PROHIBITION) => lower_attack_block_prohibition(ctx, val),
        Some("attached-attack-block-transform-prohibition-v1") =>
            declaration_restrictions_global::lower_attached_transform_prohibition(ctx, val),
        Some(TEMPLATE_ATTACK_NOT_ALONE) => lower_attack_not_alone(ctx, val),
        Some(TEMPLATE_ATTACK_BLOCK_NOT_ALONE) => lower_attack_block_not_alone(ctx.schema_version, val),
        Some(TEMPLATE_BLOCK_NOT_ALONE) => lower_block_not_alone(ctx, val),
        Some(TEMPLATE_BLOCK_PROHIBITION) => lower_block_prohibition(ctx, val),
        Some(TEMPLATE_FIXED_POWER_BLOCK_PROHIBITION) => {
            lower_fixed_power_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_COLOR_BLOCK_PROHIBITION) => lower_color_block_prohibition(ctx, val),
        Some(template @ (TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION | TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION)) => {
            lower_stat_block_prohibition(ctx, val, template)
        }
        Some(TEMPLATE_BLOCK_FILTER_PROHIBITION) => lower_block_filter_prohibition(ctx, val),
        Some(template @ (TEMPLATE_ATTACKING_ALONE_EVASION | TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION)) => {
            lower_attacking_alone_evasion(ctx, val, template)
        }
        Some(TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION) => {
            lower_opponent_even_mana_value_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_UNBLOCKABLE) => lower_unblockable(ctx, val),
        Some(TEMPLATE_BLOCK_ONLY_KEYWORD) => lower_block_only_keyword(ctx, val),
        Some(TEMPLATE_BLOCK_CAP) => {
            lower_block_cap(ctx.schema_version, val, TEMPLATE_BLOCK_CAP, "maximum_total_selections")
        }
        Some(TEMPLATE_MAX_BLOCKERS) => {
            lower_block_cap(ctx.schema_version, val, TEMPLATE_MAX_BLOCKERS, "maximum_option_uses")
        }
        Some(TEMPLATE_ALLOWED_BLOCKER_FILTER) => lower_allowed_blocker_filter(ctx, val),
        Some(TEMPLATE_BLOCKER_FILTER_EVASION) => lower_blocker_filter_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_COLOR_EVASION) => lower_blocker_color_evasion(ctx, val),
        Some(TEMPLATE_BLOCKER_SUBTYPE_EVASION) => lower_blocker_subtype_evasion(ctx, val),
        Some(TEMPLATE_CONTROLLER_PARTICIPATION) => lower_controller_participation(ctx, val),
        Some("opponent-keywordless-power-block-prohibition-v1") =>
            declaration_restrictions_global::lower_opponent_keywordless_block_prohibition(ctx, val),
        Some("source-power-controller-block-prohibition-v1") =>
            declaration_restrictions_global::lower_source_power_block_prohibition(ctx, val),
        Some(TEMPLATE_CONTROLLER_ATTACK_UNLESS) => lower_controller_attack_unless(ctx, val),
        Some(TEMPLATE_CONTROLLER_BLOCK_UNLESS) => {
            lower_controller_battlefield_declaration_condition(
                ctx,
                val,
                TEMPLATE_CONTROLLER_BLOCK_UNLESS,
                "block",
                false,
                DeclarationRestriction::CantBlock,
            )
        }
        Some(TEMPLATE_CONTROLLER_BLOCK_IF) => {
            lower_controller_battlefield_declaration_condition(
                ctx,
                val,
                TEMPLATE_CONTROLLER_BLOCK_IF,
                "block",
                true,
                DeclarationRestriction::CantBlock,
            )
        }
        Some(TEMPLATE_GLOBAL_KEYWORDLESS_ATTACK) => {
            lower_global_keywordless_attack_prohibition(ctx, val)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS) => {
            lower_public_state_attack_condition(ctx, val, TEMPLATE_PUBLIC_STATE_ATTACK_UNLESS, false)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_IF) => {
            lower_public_state_attack_condition(ctx, val, TEMPLATE_PUBLIC_STATE_ATTACK_IF, true)
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS) => {
            lower_public_state_attack_block_condition(
                ctx,
                val,
                TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
                false,
            )
        }
        Some(TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF) => {
            lower_public_state_attack_block_condition(
                ctx,
                val,
                TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF,
                true,
            )
        }
        Some(TEMPLATE_CAST_NONCREATURE_ATTACK_UNLESS) => {
            lower_cast_noncreature_attack_unless(ctx, val)
        }
        Some(TEMPLATE_CAST_CREATURE_ATTACK_UNLESS) => lower_cast_creature_attack_unless(ctx, val),
        Some(template @ (TEMPLATE_DEFENDER_EVASION | TEMPLATE_DEFENDER_FILTERED_EVASION)) => {
            lower_defender_evasion(ctx, val, template)
        }
        Some(template @ (TEMPLATE_DEFENDER_RAD_EVASION | TEMPLATE_DEFENDER_MOST_CREATURES |
            TEMPLATE_DEFENDER_MONARCH_EVASION | TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION)) => {
            lower_defending_player_evasion(ctx, val, template)
        }
        Some(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS) => {
            lower_public_state_evasion_as_long_as(ctx, val)
        }
        Some(TEMPLATE_PUBLIC_STATE_EVASION_IF) => lower_public_state_evasion_if(ctx, val),
        Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS) => {
            lower_defending_battlefield_attack_unless(ctx, val)
        }
        Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF) => {
            lower_defending_battlefield_attack_condition(
                ctx,
                val,
                TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF,
                true,
            )
        }
        Some(TEMPLATE_OPPONENT_GOADED_BLOCK_PROHIBITION) => {
            lower_opponent_goaded_block_prohibition(ctx, val)
        }
        Some(TEMPLATE_GLOBAL_SOURCE_CONTROLLER_BLOCK) => {
            lower_global_source_controller_block(ctx, val)
        }
        Some(TEMPLATE_CONTROLLER_STAT_VS_BLOCKER_STAT) => {
            lower_controller_stat_vs_blocker_stat(ctx, val)
        }
        Some(TEMPLATE_CONTROLLER_STAT_UNBLOCKABLE) => lower_controller_stat_unblockable(ctx, val),
        Some(TEMPLATE_NO_OTHER_CREATURE_EVASION) => lower_no_other_creature_evasion(ctx, val),
        Some(TEMPLATE_CONTROLLED_CREATURE_DIED_ATTACK_BLOCK_UNLESS) => {
            lower_controlled_creature_died_attack_block_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK) => {
            declaration_restrictions_global::lower_global_source_controller_attack(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK) => {
            declaration_restrictions_global::lower_global_monarch_source_controller_attack(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM) => {
            declaration_restrictions_global::lower_source_controller_attack_maximum(ctx, val)
        }
        Some(
            declaration_restrictions_global::TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK,
        ) => declaration_restrictions_global::lower_global_source_controller_hand_size_attack(
            ctx, val,
        ),
        Some(
            declaration_restrictions_global::TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK,
        ) => {
            declaration_restrictions_global::lower_source_opponents_cast_spell_this_turn_attack(
                ctx, val,
            )
        }
        Some(declaration_restrictions_global::TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_opponent_damaged_this_turn_attack_unless(
                ctx, val,
            )
        }
        Some(declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_defending_player_poisoned_attack_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS) => {
            declaration_restrictions_global::lower_defending_player_monarch_attack_unless(ctx, val)
        }
        Some(declaration_restrictions_global::TEMPLATE_MATCHING_COMPANION_MINIMUM) => {
            declaration_restrictions_global::lower_matching_companion_minimum(ctx, val)
        }
        Some(other) => {
            if val.get("mode").and_then(Value::as_str) == Some("maximum_total_selections") {
                return lower_block_cap(ctx.schema_version, val, other, "maximum_total_selections");
            }
            Err(LoweringError::native(format!(
                "unsupported combat declaration restriction template {other:?}"
            )))
        }
        None => Err(LoweringError::native(
            "combat declaration restriction lacks template_id",
        )),
    }
}

pub(super) fn lower_declaration_requirement_fragment(
    ctx: &LoweringContext<'_>,
    fragment: &Value,
) -> LoweringResult<AbilityKind> {
    let frag = require_keys(
        fragment,
        &["kind", "value"],
        "declaration requirement fragment",
    )?;
    if frag.len() != 2 || exact_str(&frag["kind"], "fragment.kind")? != "declaration_requirement" {
        return Err(LoweringError::native(
            "invalid declaration requirement fragment",
        ));
    }
    let val = require_keys(
        &frag["value"],
        &["declaration", "kind", "template_id"],
        "declaration requirement value",
    )?;
    if val.len() != 3 {
        return Err(LoweringError::native(
            "unsupported declaration requirement value shape",
        ));
    }
    let template_id = exact_str(&val["template_id"], "template_id")?;
    let declaration = exact_str(&val["declaration"], "declaration")?;
    let kind = exact_str(&val["kind"], "kind")?;
    let restriction = match (template_id, declaration, kind) {
        (TEMPLATE_ATTACK_EACH_COMBAT, "attack", "attack_each_combat") => {
            DeclarationRestriction::AttackEachCombatIfAble
        }
        (TEMPLATE_MUST_BE_BLOCKED, "block", "must_be_blocked") => {
            DeclarationRestriction::MustBeBlockedIfAble
        }
        (TEMPLATE_ALL_ABLE_BLOCKERS, "block", "all_able_blockers") => {
            DeclarationRestriction::MustBeBlockedByAllIfAble
        }
        (TEMPLATE_BLOCK_EACH_COMBAT, "block", "block_each_combat") => {
            DeclarationRestriction::BlockEachCombatIfAble
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported declaration requirement ({template_id:?}, {declaration:?}, {kind:?})"
            )));
        }
    };
    self_declaration_ability(ctx.schema_version, restriction)
}

pub(super) fn lower_compound_declaration_fragments(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let mut rules = Vec::new();
    let mut battlefield_modifiers = Vec::new();
    let mut has_battlefield = false;
    for raw_handler in &ability.handlers {
        let handler = require_keys(
            raw_handler,
            &["handler_id", "schema_version", "event", "fragment"],
            "compound declaration restriction handler",
        )?;
        let handler_id = exact_str(&handler["handler_id"], "handler_id")?;
        if handler.len() != 4
            || !is_version_one(&handler["schema_version"])
            || exact_str(&handler["event"], "event")? != EVENT
        {
            return Err(LoweringError::native(
                "malformed compound declaration handler",
            ));
        }
        let lowered = match handler_id {
            HANDLER => {
                let val = extract_fragment_value(&handler["fragment"])?;
                let template_id = val.get("template_id").and_then(Value::as_str);
                lower_declaration_restriction_fragment(ctx, val, template_id)?
            }
            HANDLER_REQUIREMENT => {
                lower_declaration_requirement_fragment(ctx, &handler["fragment"])?
            }
            _ => {
                return Err(LoweringError::native(
                    "malformed compound ability.static.declaration-restriction.v1 handler",
                ));
            }
        };
        match lowered {
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.condition.is_none()
                    && modifier.quantity.is_none()
                    && !modifier.exclude_recipient_from_quantity
                    && modifier.recipient_quantity.is_none()
                    && modifier.protection.is_empty()
                    && modifier.form.is_none()
                    && modifier.form_changes.is_empty()
                    && modifier.hexproof_from.is_empty()
                    && modifier.hexproof_from_qualities.is_empty()
                    && modifier.granted_abilities.is_empty()
                    && !modifier.all_creature_types
                    && modifier.leveler_bands.is_none()
                    && !modifier.declaration_rules.is_empty() =>
            {
                match &modifier.base.recipients {
                    RecipientBinding::SourceObject { .. } => {
                        rules.extend(modifier.declaration_rules.clone());
                        battlefield_modifiers.push(modifier);
                    }
                    RecipientBinding::Battlefield { .. } => {
                        has_battlefield = true;
                        battlefield_modifiers.push(modifier);
                    }
                    _ => {
                        return Err(LoweringError::native(
                            "compound declaration restriction fragment has unsupported recipient binding",
                        ));
                    }
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "compound declaration restriction fragment must lower to DeclarationRestriction rules",
                ));
            }
        }
    }
    if has_battlefield {
        if battlefield_modifiers.is_empty() {
            return Err(LoweringError::native(
                "compound declaration restriction produced no rules",
            ));
        }
        return Ok(AbilityKind::QualifiedContinuousGroup {
            modifiers: battlefield_modifiers,
        });
    }
    if rules.is_empty() {
        return Err(LoweringError::native(
            "compound declaration restriction produced no rules",
        ));
    }
    self_declaration_abilities(ctx.schema_version, rules)
}

/// Lower source-bound `ability.static.declaration-restriction.v1` and
/// `ability.static.declaration-cost.v1` abilities into
/// `AbilityKind::BlockerRestriction`, `AbilityKind::QualifiedContinuous`, or
/// `AbilityKind::AttackTax`.
pub fn lower_combat_restriction(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(cost_handler) = ability
        .handlers
        .iter()
        .find(|h| h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_COST))
    {
        if ctx.schema_version < 6 {
            return Err(LoweringError::native(
                "attack mana tax (ability.static.declaration-cost.v1) requires schema-v6",
            ));
        }
        if ability.handlers.len() != 1
            || ability.active_zone != "battlefield"
            || !ability.effects.is_empty()
            || ability.target_schema.is_some()
        {
            return Err(LoweringError::native(
                "attack mana tax must be a single battlefield static ability without effects or targets",
            ));
        }
        let value = cost_handler
            .get("fragment")
            .and_then(|f| f.get("value"))
            .ok_or_else(|| {
                LoweringError::native(
                    "malformed ability.static.declaration-cost.v1 handler fragment",
                )
            })?;
        let (scope, generic_per_attacker, enchantment_count) = lower_attack_tax_spec(value)?;
        if generic_per_attacker.is_none() && !enchantment_count {
            return Err(LoweringError::native(
                "attack mana tax requires either fixed generic_per_attacker or enchantment_count scaling",
            ));
        }
        return Ok(Some(AbilityKind::AttackTax {
            scope,
            generic_per_attacker,
            enchantment_count,
        }));
    }
    let has_handler = ability.handlers.iter().any(|h| {
        matches!(
            h.get("handler_id").and_then(Value::as_str),
            Some(HANDLER | HANDLER_REQUIREMENT)
        )
    });
    if !has_handler {
        return Ok(None);
    }

    let is_compound = ability.template_id() == Some(TEMPLATE_COMPOUND_FRAGMENTS)
        || (ability.template_id().is_none() && ability.handlers.len() >= 2);
    if !is_supported_static_shell(ctx, ability, is_compound) {
        return Err(LoweringError::native(
            "unsupported source-bound combat declaration restriction",
        ));
    }

    if is_compound {
        return lower_compound_declaration_fragments(ctx, ability).map(Some);
    }

    let handler = require_keys(
        &ability.handlers[0],
        &["handler_id", "schema_version", "event", "fragment"],
        "blocker restriction handler",
    )?;
    let handler_id = exact_str(&handler["handler_id"], "handler_id")?;
    if handler.len() != 4
        || !is_version_one(&handler["schema_version"])
        || exact_str(&handler["event"], "event")? != EVENT
    {
        return Err(LoweringError::native(
            "malformed combat declaration handler",
        ));
    }

    match handler_id {
        HANDLER => {
            let val = extract_fragment_value(&handler["fragment"])?;
            let template_id = ability
                .template_id()
                .or_else(|| val.get("template_id").and_then(Value::as_str));
            lower_declaration_restriction_fragment(ctx, val, template_id).map(Some)
        }
        HANDLER_REQUIREMENT => {
            lower_declaration_requirement_fragment(ctx, &handler["fragment"]).map(Some)
        }
        _ => Err(LoweringError::native(
            "malformed ability.static.declaration-restriction.v1 handler",
        )),
    }
}

pub(super) fn lower_fixed_blocker_spec(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    let spec = require_keys(
        raw,
        &["schema_version", "kind", "quality", "except_matching"],
        "fixed blocker restriction",
    )?;
    if spec.len() != 4 {
        return Err(LoweringError::native(
            "fixed blocker restriction fields are closed",
        ));
    }
    let version = exact_u64(&spec["schema_version"], "restriction.schema_version")?;
    let kind = exact_str(&spec["kind"], "restriction.kind")?;
    let except_matching = exact_bool(&spec["except_matching"], "restriction.except_matching")?;

    let restriction = match (version, kind, except_matching) {
        (2, "keyword", true) => {
            let quality = exact_str(&spec["quality"], "restriction.quality")?;
            let keyword = match quality {
                "haste" => Keyword::Haste,
                "defender" => Keyword::Defender,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported fixed blocker keyword quality",
                    ));
                }
            };
            let allow = ObjectPredicate {
                keywords_all: vec![keyword],
                ..battlefield_creature_predicate()
            };
            DeclarationRestriction::CantBeBlockedExcept { allow }
        }
        (1, "subtype", _) => {
            let raw_subtype = exact_str(&spec["quality"], "restriction.quality")?;
            let subtype = raw_subtype.trim().to_lowercase();
            if subtype.is_empty() || subtype != raw_subtype {
                return Err(LoweringError::native(
                    "fixed blocker subtype must be canonical lowercase",
                ));
            }
            let predicate = ObjectPredicate {
                subtypes_any: vec![subtype],
                ..battlefield_creature_predicate()
            };
            if except_matching {
                DeclarationRestriction::CantBeBlockedExcept { allow: predicate }
            } else {
                DeclarationRestriction::CantBeBlockedBy { predicate }
            }
        }
        (1, "power_at_most", false) => {
            let maximum = exact_i32(&spec["quality"], "restriction.quality")?;
            if maximum < 0 {
                return Err(LoweringError::native(
                    "fixed blocker power ceiling must be non-negative",
                ));
            }
            DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum }
        }
        (3, "color", false) => {
            let sym = exact_str(&spec["quality"], "restriction.quality")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native("fixed blocker color quality is unsupported")
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "fixed blocker color quality cannot be colorless",
                ));
            }
            DeclarationRestriction::CantBeBlockedByColor { color }
        }
        (1, "artifact_or_color", true) => {
            let sym = exact_str(&spec["quality"], "restriction.quality")?;
            let color = mana_color_from_symbol(sym).ok_or_else(|| {
                LoweringError::native("fixed blocker artifact_or_color quality is unsupported")
            })?;
            if color == ManaColor::Colorless {
                return Err(LoweringError::native(
                    "fixed blocker artifact_or_color quality cannot be colorless",
                ));
            }
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color }
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported fixed temporary blocker restriction kind",
            ));
        }
    };

    validate_restriction(restriction, schema_version)
}

pub(super) fn is_native_object_predicate(value: &Value) -> bool {
    value.get("zones").is_some()
        && value
            .get("controller")
            .and_then(Value::as_str)
            .is_some_and(|c| matches!(c, "any" | "context_controller" | "opponent"))
}

pub(super) fn parse_allow_predicate(
    allow_val: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    if is_native_object_predicate(allow_val) {
        serde_json::from_value::<ObjectPredicate>(allow_val.clone())
            .map_err(|err| LoweringError::native(format!("invalid `allow` predicate: {err}")))
    } else {
        lower_object_predicate_ext(
            allow_val,
            Some(&[Zone::Battlefield]),
            Some(ControllerRelation::Any),
            Some(false),
            schema_version,
            false,
            true,
            false,
        )
    }
}

/// Lower a `DeclarationRestriction` from either:
/// - a plain string (`"cant_block"`, `"unblockable"`, `"cant_attack"`, evasion keywords),
/// - a Python `FixedBlockerRestrictionSpec` dict (`schema_version`, `kind`, `quality`, `except_matching`), OR
/// - a native tagged `DeclarationRestriction` JSON object.
pub fn lower_declaration_restriction(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DeclarationRestriction> {
    if let Some(tag) = raw.as_str() {
        let restriction = match tag {
            "cant_block" => DeclarationRestriction::CantBlock,
            "unblockable" | "cant_be_blocked" => DeclarationRestriction::CantBeBlocked,
            "cant_attack" => DeclarationRestriction::CantAttack,
            "cant_attack_or_block" => DeclarationRestriction::CantAttackOrBlock,
            "flying" => DeclarationRestriction::Flying,
            "shadow" => DeclarationRestriction::Shadow,
            "horsemanship" => DeclarationRestriction::Horsemanship,
            "fear" => DeclarationRestriction::Fear,
            "intimidate" => DeclarationRestriction::Intimidate,
            "skulk" => DeclarationRestriction::Skulk,
            "plainswalk" => DeclarationRestriction::Landwalk {
                land_type: "plains".to_string(),
            },
            "islandwalk" => DeclarationRestriction::Landwalk {
                land_type: "island".to_string(),
            },
            "swampwalk" => DeclarationRestriction::Landwalk {
                land_type: "swamp".to_string(),
            },
            "mountainwalk" => DeclarationRestriction::Landwalk {
                land_type: "mountain".to_string(),
            },
            "forestwalk" => DeclarationRestriction::Landwalk {
                land_type: "forest".to_string(),
            },
            "cant_be_blocked_by_power_greater" => {
                DeclarationRestriction::CantBeBlockedByPowerGreater
            }
            "cant_be_blocked_by_power_less" => DeclarationRestriction::CantBeBlockedByPowerLess,
            "requires_another_attacker" => DeclarationRestriction::RequiresAnotherAttacker,
            "requires_another_blocker" => DeclarationRestriction::RequiresAnotherBlocker,
            "attack_each_combat_if_able" | "attack_each_combat_this_turn" => {
                DeclarationRestriction::AttackEachCombatIfAble
            }
            "block_each_combat_if_able" | "block_this_turn" => {
                DeclarationRestriction::BlockEachCombatIfAble
            }
            "must_be_blocked_if_able"
            | "be_blocked_this_turn"
            | "source_must_be_blocked_each_combat_this_turn" => {
                DeclarationRestriction::MustBeBlockedIfAble
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported declaration restriction string {tag:?}"
                )));
            }
        };
        return validate_restriction(restriction, schema_version);
    }

    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("declaration restriction must be a string or object")
    })?;

    if map.contains_key("except_matching") {
        return lower_fixed_blocker_spec(raw, schema_version);
    }

    let kind = exact_str(
        map.get("kind").unwrap_or(&Value::Null),
        "declaration restriction kind",
    )?;
    if kind == "all_able_blockers" {
        if map.len() != 2 || !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
            return Err(LoweringError::native(
                "all_able_blockers requires strictly { kind, schema_version: 1 }",
            ));
        }
        return validate_restriction(
            DeclarationRestriction::MustBeBlockedByAllIfAble,
            schema_version,
        );
    }

    if kind == "attack_each_combat_this_turn" {
        let ver = exact_u64(
            map.get("schema_version").unwrap_or(&Value::Null),
            "attack_each_combat_this_turn.schema_version",
        )?;
        // v1: target creature, v2: target creature an opponent controls, v3: enchanted creature.
        // v4 ("attacks you this turn if able", e.g. Alluring Siren) requires a defending-player target.
        if map.len() != 2 || !matches!(ver, 1..=3) {
            return Err(LoweringError::native(format!(
                "attack_each_combat_this_turn requires strictly {{ kind, schema_version: 1..=3 }}, got version {ver} with {} field(s)",
                map.len()
            )));
        }
        return validate_restriction(
            DeclarationRestriction::AttackEachCombatIfAble,
            schema_version,
        );
    }

    if kind == "block_only" {
        let allow_val = map
            .get("allow")
            .ok_or_else(|| LoweringError::native("block_only requires an `allow` predicate"))?;
        let allow = parse_allow_predicate(allow_val, schema_version)?;
        return validate_restriction(DeclarationRestriction::BlockOnly { allow }, schema_version);
    }

    if kind == "cant_be_blocked_except" {
        let allow_val = if let Some(any_of) = map.get("any_of") {
            let branches = any_of.as_array().ok_or_else(|| {
                LoweringError::native("cant_be_blocked_except.any_of must be an array")
            })?;
            match branches.as_slice() {
                [] => {
                    return Err(LoweringError::native(
                        "cant_be_blocked_except.any_of cannot be empty",
                    ));
                }
                [single] => single,
                [first, second] => {
                    let p1 = parse_allow_predicate(first, schema_version)?;
                    let p2 = parse_allow_predicate(second, schema_version)?;
                    let is_artifact_creature = |p: &ObjectPredicate| {
                        let mut expected_types = vec![CardType::Creature, CardType::Artifact];
                        expected_types.sort();
                        let mut actual_types = p.types_all.clone();
                        actual_types.sort();
                        actual_types == expected_types
                            && *p
                                == (ObjectPredicate {
                                    types_all: p.types_all.clone(),
                                    ..battlefield_creature_predicate()
                                })
                    };
                    let single_color_creature = |p: &ObjectPredicate| -> Option<ManaColor> {
                        (p.colors_all.len() == 1
                            && *p
                                == (ObjectPredicate {
                                    colors_all: p.colors_all.clone(),
                                    ..battlefield_creature_predicate()
                                }))
                        .then_some(p.colors_all[0])
                    };
                    if let Some(color) = if is_artifact_creature(&p1) {
                        single_color_creature(&p2)
                    } else if is_artifact_creature(&p2) {
                        single_color_creature(&p1)
                    } else {
                        None
                    } {
                        return validate_restriction(
                            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color },
                            schema_version,
                        );
                    }
                    return Err(LoweringError::native(
                        "cant_be_blocked_except with non-artifact/color any_of branches is outside the closed DeclarationRestriction domain",
                    ));
                }
                multiple => {
                    return Err(LoweringError::native(format!(
                        "cant_be_blocked_except with {} any_of branches is outside the closed DeclarationRestriction domain",
                        multiple.len()
                    )));
                }
            }
        } else {
            map.get("allow").ok_or_else(|| {
                LoweringError::native("cant_be_blocked_except requires an `allow` predicate")
            })?
        };
        let allow = parse_allow_predicate(allow_val, schema_version)?;
        return validate_restriction(
            DeclarationRestriction::CantBeBlockedExcept { allow },
            schema_version,
        );
    }

    if kind == "cant_be_blocked_by" {
        let pred_val = map
            .get("predicate")
            .ok_or_else(|| LoweringError::native("cant_be_blocked_by requires a `predicate`"))?;
        let predicate = if is_native_object_predicate(pred_val) {
            serde_json::from_value::<ObjectPredicate>(pred_val.clone())
                .map_err(|err| LoweringError::native(format!("invalid `predicate`: {err}")))?
        } else {
            lower_object_predicate(
                pred_val,
                &[Zone::Battlefield],
                ControllerRelation::Any,
                false,
                schema_version,
                false,
                false,
            )?
        };
        if let Some(PowerBound::AtMost(maximum)) = predicate.power {
            let expected = ObjectPredicate {
                power: Some(PowerBound::AtMost(maximum)),
                ..battlefield_creature_predicate()
            };
            if predicate == expected {
                return validate_restriction(
                    DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum },
                    schema_version,
                );
            }
        }
        if predicate.colors_all.len() == 1
            && predicate
                == (ObjectPredicate {
                    colors_all: predicate.colors_all.clone(),
                    ..battlefield_creature_predicate()
                })
        {
            return validate_restriction(
                DeclarationRestriction::CantBeBlockedByColor {
                    color: predicate.colors_all[0],
                },
                schema_version,
            );
        }
        return validate_restriction(
            DeclarationRestriction::CantBeBlockedBy { predicate },
            schema_version,
        );
    }

    if kind == "source_block_pair" {
        if schema_version < 6 {
            return Err(LoweringError::native(
                "source_block_pair requires schema version 6",
            ));
        }
        let spec_ver = exact_u64(
            map.get("schema_version").unwrap_or(&Value::Null),
            "source_block_pair.schema_version",
        )?;
        let required = match map.get("required") {
            None => false,
            Some(raw_required) => exact_bool(raw_required, "source_block_pair.required")?,
        };
        let valid_v1 = spec_ver == 1 && !required && !map.contains_key("required") && map.len() == 2;
        let valid_v2 = spec_ver == 2 && required && map.len() == 3;
        if !(valid_v1 || valid_v2) {
            return Err(LoweringError::native(
                "source_block_pair requires strictly { kind, schema_version: 1 } or { kind, schema_version: 2, required: true }",
            ));
        }
        return Ok(DeclarationRestriction::SourceBlockPair { required });
    }

    let restriction: DeclarationRestriction = serde_json::from_value(raw.clone())
        .map_err(|err| LoweringError::native(format!("invalid declaration restriction: {err}")))?;
    if matches!(restriction,
        DeclarationRestriction::AttackOnlyAlone
        | DeclarationRestriction::RequiresTwoOtherAttackers
        | DeclarationRestriction::RequiresTwoOtherBlockers
        | DeclarationRestriction::CantAttackSamePlayerThisTurn
        | DeclarationRestriction::CantBlockSourceControllerCreatures
        | DeclarationRestriction::MaxTotalAttackers { .. }
        | DeclarationRestriction::MaxTotalBlockers { .. })
    {
        return Err(LoweringError::native("participation template cannot be granted as a temporary restriction"));
    }
    validate_restriction(restriction, schema_version)
}

/// Lower an `apply_source_characteristics_until_end_of_turn` node carrying
/// `permission: "ignore_defender"` into canonical EOT operations:
/// optional `ModifySource` / `ModifyTarget` (when P/T or keywords are non-empty)
/// followed by `GrantSelfDeclarationRestriction` / `GrantDeclarationRestriction`
/// with [`DeclarationRestriction::CanAttackWithDefender`].
///
/// Returns `Ok(None)` when the node is not an `ignore_defender` characteristic
/// override so callers fall through to normal single-instruction lowering.
pub fn lower_temporary_toughness_assignment(
    ctx: &LoweringContext<'_>,
    map: &serde_json::Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::combat_spec::declaration::DeclarationRestriction;
    let expected = serde_json::json!({
        "op":"apply_source_characteristics_until_end_of_turn",
        "card":"$target.0", "schema_version":5, "permission":"use_toughness",
    });
    if ctx.schema_version < 6 || !np_lowering_input::context::is_event_zone(ctx, "activate", "battlefield")
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || expected.as_object() != Some(map)
        || !ctx.has_capability("combat.damage.assignment.toughness")
        || !ctx.has_capability("target.revalidate_resolution")
        || !np_lower_targets::targets::is_creature_target_list(targets)
    {
        return Err(LoweringError::native("temporary toughness assignment requires its exact targeted activation"));
    }
    Ok(Operation::GrantDeclarationRestriction {
        target: 0, restriction: DeclarationRestriction::AssignCombatDamageUsingToughness,
    })
}

pub fn try_lower_ignore_defender_permission(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    let Some(map) = effect.as_object() else {
        return Ok(None);
    };
    if map.get("op").and_then(Value::as_str) != Some("apply_source_characteristics_until_end_of_turn")
    {
        return Ok(None);
    }
    if map.get("permission").and_then(Value::as_str) != Some("ignore_defender") {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "temporary ignore_defender permission requires schema-v6",
        ));
    }
    if let Some(raw) = map.get("predicate") {
        let bad = || LoweringError::native("defender cohort needs an untargeted ability and its exact controlled-creature predicate");
        let expected = serde_json::json!({
            "op":"apply_source_characteristics_until_end_of_turn", "schema_version":13,
            "permission":"ignore_defender", "power":0, "toughness":0, "keywords":[],
            "predicate":raw,
        });
        if &expected != effect || !targets.is_empty()
            || !ctx.current_ability.is_some_and(|ability|
                ability.event == "activate" && ability.active_zone == "battlefield"
                    && ability.effects.as_slice() == std::slice::from_ref(effect))
            || !ctx.has_capability("combat.attack.defender_permission.temporary")
            || !ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
        { return Err(bad()); }
        let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
            raw, None, None, None, ctx.schema_version, false, true, false,
        )?;
        if predicate != (ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], keywords_all: vec![Keyword::Defender],
            ..ObjectPredicate::default()
        }) { return Err(bad()); }
        return Ok(Some(vec![Operation::GrantSetDeclarationRestriction {
            predicate, restriction: DeclarationRestriction::CanAttackWithDefender,
        }]));
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "schema_version",
        "card",
        "power",
        "toughness",
        "keywords",
        "permission",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "unsupported ignore_defender source modifier field `{key}`"
            )));
        }
    }
    let node_version = exact_u64(
        map.get("schema_version")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `schema_version`"))?,
        "schema_version",
    )?;
    if !matches!(node_version, 3 | 13) {
        return Err(LoweringError::native(format!(
            "unsupported ignore_defender schema_version {node_version}"
        )));
    }
    let card = exact_str(
        map.get("card")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `card`"))?,
        "card",
    )?;
    let power = exact_i32(
        map.get("power")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `power`"))?,
        "power",
    )?;
    let toughness = exact_i32(
        map.get("toughness")
            .ok_or_else(|| LoweringError::native("ignore_defender node lacks `toughness`"))?,
        "toughness",
    )?;
    let raw_keywords = map
        .get("keywords")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("ignore_defender node lacks array `keywords`"))?;
    let mut keywords = Vec::with_capacity(raw_keywords.len());
    for kw in raw_keywords {
        let name = exact_str(kw, "keywords[]")?;
        keywords.push(
            keyword_from_name(name)
                .ok_or_else(|| LoweringError::native(format!("unknown ignore_defender keyword `{name}`")))?,
        );
    }
    let has_modifier = power != 0 || toughness != 0 || !keywords.is_empty();
    let modifier = has_modifier.then_some(Modifier {
        granted_abilities: Vec::new(),
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    });
    if let Some(m) = &modifier
        && !m.is_valid()
    {
        return Err(LoweringError::native(
            "invalid ignore_defender characteristic modifier",
        ));
    }
    let restriction = validate_restriction(
        DeclarationRestriction::CanAttackWithDefender,
        ctx.schema_version,
    )?;
    match card {
        "$source.zone_object" => {
            if !targets.is_empty() {
                return Err(LoweringError::native(
                    "self ignore_defender permission cannot accept targets",
                ));
            }
            let mut ops = Vec::with_capacity(if modifier.is_some() { 2 } else { 1 });
            if let Some(modifier) = modifier {
                ops.push(Operation::ModifySource { modifier });
            }
            ops.push(Operation::GrantSelfDeclarationRestriction { restriction });
            Ok(Some(ops))
        }
        "$target.0" => {
            if targets.len() != 1 {
                return Err(LoweringError::native(
                    "targeted ignore_defender permission requires exactly one target",
                ));
            }
            let mut ops = Vec::with_capacity(if modifier.is_some() { 2 } else { 1 });
            if let Some(modifier) = modifier {
                ops.push(Operation::ModifyTarget {
                    target: 0,
                    modifier,
                    condition: None,
                });
            }
            ops.push(Operation::GrantDeclarationRestriction {
                target: 0,
                restriction,
            });
            Ok(Some(ops))
        }
        other => Err(LoweringError::native(format!(
            "unsupported ignore_defender target binding `{other}`"
        ))),
    }
}
