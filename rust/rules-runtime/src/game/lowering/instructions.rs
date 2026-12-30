//! Unified table-driven Rust V6 instruction lowerer.
//!
//! Consolidates the eight Python lowering modules (`instructions.py`,
//! `ordered.py`, `recipients.py`, `target_followon.py`, `allocated_damage.py`,
//! `library.py`, `private_sequence.py`, `public_zone.py`) into one cohesive
//! dispatcher that constructs `crate::game::artifacts::*` values directly with
//! zero mirror structs, zero card-name dispatch, and zero silent fallbacks.
//!
//! Primary entrypoint matches `lowering::mod`:
//! - `pub fn lower_instruction(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement]) -> LoweringResult<Operation>`
//! Derivative-collecting entrypoint:
//! - `pub fn lower_instruction_with_derivatives(ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], derivatives: &mut Vec<TokenDefinition>) -> LoweringResult<Operation>`

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::{TargetGroupId, TargetRequirement};
use crate::game::artifacts::allocated_damage::AllocatedDamage;
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::instruction::{
    EntryCounterOperand, Operation, PublicZoneSelection, RecipientRef,
};
use crate::game::artifacts::instruction_path::EffectCondition;
use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::private_selection::{
    HandSelection, LandPlacement, LandSearch, LandSelector, LibrarySelection,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat};
use crate::game::artifacts::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
    RegenerationPolicy,
};
use crate::game::artifacts::{CardType, Keyword, ManaCost, TokenDefinition};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::layers::Modifier;
use crate::game::state::Zone;

use super::combat_restrictions;
use super::context::{LoweringContext, LoweringError, LoweringResult, keyword_from_name};
use super::input::AbilityIR;
use super::predicates::{
    lower_mana_value_filter, lower_object_predicate, lower_object_predicate_ext, parse_card_type,
};
pub use super::quantities::lower_counter_kind;
use super::quantities::{
    amount_binding_id, lower_amount_with_bindings, lower_modifier_keywords,
    lower_paired_stat_aggregate,
};
use super::targets::{is_creature_target_list, is_permanent_target_list};
use super::tokens::{lower_fixed_token, register_token};

type Handler = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Exact opcode dispatch table — zero card-name dispatch, zero silent fallbacks.
const OPCODE_TABLE: &[(&str, Handler)] = &[
    // Damage & combat-power interaction
    ("damage", lower_damage),
    ("damage_each_opponent", lower_damage_batch),
    ("damage_fixed_set", lower_damage_fixed_set),
    ("creature_power_damage", lower_creature_power_damage),
    // Life & drain
    ("life", lower_life),
    ("lose_life", lower_lose_life),
    ("drain_each_opponent", lower_life_batch),
    ("lose_life_each_opponent", lower_life_batch),
    ("life_loss_then_gain_actual", lower_life_batch),
    // Draw
    ("draw", lower_draw),
    ("draw_each_player", lower_draw_each_player),
    // Destroy / bounce / exile / reanimate / shuffle-target
    ("destroy", lower_destroy),
    ("destroy_all", lower_destroy_all),
    ("bounce", lower_bounce),
    ("return_graveyard_card_to_owner_hand", lower_return_graveyard_to_hand),
    ("exile", lower_exile),
    ("exile_permanent", lower_exile_permanent),
    ("exile_public_graveyard_card", lower_exile_public_graveyard_card),
    ("exile_public_graveyard_card_result", lower_exile_public_graveyard_card_result),
    ("reanimate", lower_reanimate),
    ("reanimate_targets", fail_reanimate_targets),
    ("self_zone_move", lower_self_zone_move),
    ("shuffle_into_library", lower_shuffle_into_library),
    ("target_permanent_shuffle_reveal", lower_target_permanent_shuffle_reveal),
    // Counters
    ("place_counters", lower_place_counters),
    ("remove_all_counters", lower_remove_all_counters),
    // Tokens & Living Weapon
    ("create_token", lower_create_token),
    ("create_token_then_attach_source", lower_living_weapon),
    // Continuous temporary modifiers
    ("modify_stats_until_end_of_turn", lower_target_or_source_modifier),
    ("grant_keyword_until_end_of_turn", lower_target_or_source_modifier),
    ("apply_source_characteristics_until_end_of_turn", lower_source_modifier),
    ("modify_all_matching_permanents_until_end_of_turn", lower_selection_modifier),
    // Tap / untap / regenerate / combat declaration restrictions
    ("tap", lower_tap),
    ("untap", lower_untap),
    ("regenerate", lower_regenerate),
    ("grant_declaration_restriction_until_end_of_turn", lower_declaration_restriction),
    // Library & hand selection
    ("scry", lower_scry),
    ("surveil", lower_surveil),
    ("mill", lower_mill),
    ("explore", lower_explore),
    ("search", lower_search),
    ("order_library_top", lower_order_library_top),
    ("fixed_library_selection", lower_fixed_library_selection),
    ("shuffle_controller_library", lower_shuffle_controller_library),
    ("fixed_impulse_access", lower_fixed_impulse_access),
    ("reveal_controller_library_top_for_placement", lower_reveal_land_or_hand),
    ("choose_cards_apnap", lower_choose_cards_apnap),
    ("put_card_from_hand", lower_put_card_from_hand),
    // Public zone sets / control flow / attachments / stack / turns / resources
    ("move_public_zone_set", lower_move_public_zone_set),
    ("offer_optional_effect", lower_offer_optional_effect),
    ("offer_draw", lower_offer_draw),
    ("sequence", lower_sequence),
    ("apply_if_public_condition", lower_conditional),
    ("offer_soulbond_pair", lower_soulbond_choice),
    ("choose_controlled_attachment_set", lower_controlled_attachment_set),
    ("attach", lower_attach_source),
    ("counter_stack_target", lower_counter_stack_target),
    ("counter_unless_pay", lower_counter_unless_pay),
    ("echo_upkeep", lower_echo),
    ("extra_turn", lower_extra_turn),
    ("schedule_turn_skip", lower_skip_next_turn),
    ("grant_cast_permission", lower_grant_cast_permission),
    ("add_one_mana", lower_add_one_mana),
    // Explicitly fail-closed opcodes (no silent drop)
    ("linked_exile_return", fail_linked_exile_return),
    ("return_linked_exiled_objects", fail_linked_exile_return),
    ("transform", fail_transform),
    ("madness_cast_choice", fail_madness_cast_choice),
    ("offer_optional_mana_payment", fail_optional_mana_payment),
];

/// Lower a single source-bound effect JSON node into one canonical `Operation`.
///
/// Matches the exact signature called by `super::mod`. Callers that collect
/// derived `TokenDefinition`s should use [`lower_instruction_with_derivatives`].
pub fn lower_instruction(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let mut derivatives = Vec::new();
    lower_instruction_with_derivatives(ctx, effect, targets, &mut derivatives)
}

/// Lower a single source-bound effect JSON node into one canonical `Operation`,
/// registering any derived `TokenDefinition`s into `derivatives` via
/// `super::tokens::{lower_fixed_token, register_token}`.
pub fn lower_instruction_with_derivatives(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let map = effect
        .as_object()
        .ok_or_else(|| err("effect instruction must be a JSON object"))?;
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;

    let (_, handler) = OPCODE_TABLE
        .iter()
        .find(|(name, _)| *name == op)
        .ok_or_else(|| err(format!("unsupported effect instruction opcode `{op}`")))?;

    handler(ctx, map, targets, derivatives)
}

// ============================================================================
// Constants & modifier helpers
// ============================================================================

const COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];

const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("step.begin", "battlefield"),
];

const TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("step.begin", "battlefield"),
    ("resolve", "stack"),
];

const LIBRARY_ACTION_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.dies.self", "battlefield"),
];

const LIBRARY_SPLIT_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
];

fn parse_single_keyword(name: &str, schema_version: u16) -> LoweringResult<Keyword> {
    let kw = keyword_from_name(name)
        .ok_or_else(|| err(format!("unsupported keyword `{name}`")))?;
    if kw == Keyword::Shroud && schema_version < 4 {
        return Err(err("shroud keyword requires schema version 4+"));
    }
    if kw.requires_v6() && schema_version < 6 {
        return Err(err(format!("keyword `{name}` requires schema version 6+")));
    }
    Ok(kw)
}

fn build_modifier(power: i32, toughness: i32, keywords: Vec<Keyword>) -> LoweringResult<Modifier> {
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    if !modifier.is_valid() {
        return Err(err("modifier must change stats or grant unique keywords"));
    }
    Ok(modifier)
}

// ============================================================================
// Damage & creature-power interaction
// ============================================================================

fn lower_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }

    // Declared attacker recipient damage (V1: version 1, V3+: versions 1..=3).
    if let Some(version_val) = map.get("declared_attacker_recipient_damage") {
        require_exact_keys(
            map,
            &["op", "source", "target", "amount", "declared_attacker_recipient_damage"],
        )?;
        let declared_version = as_u16(version_val)
            .ok_or_else(|| err("declared_attacker_recipient_damage must be an integer"))?;
        let allowed = if ctx.schema_version >= 3 {
            matches!(declared_version, 1..=3)
        } else {
            declared_version == 1
        };
        if !allowed
            || !targets.is_empty()
            || str_field(map, "target") != Some("$context.defender")
            || !ctx.has_capability("trigger.event.qualified_attack_singular")
        {
            return Err(err("declared attacker recipient damage lacks its exact scope"));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        });
    }

    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    let target_ref = req_str(map, "target")?;

    // Controller self-tap damage.
    if target_ref == "$controller" {
        if ctx.schema_version < 4 || !targets.is_empty() {
            return Err(err("controller damage requires schema version 4+ and no targets"));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err("controller damage needs the exact committed self-tap subscription"));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    // Targeted damage ($target.0).
    if target_ref != "$target.0" || targets.len() != 1 {
        return Err(err("targeted damage requires `$target.0` and one target slot"));
    }
    if !is_admitted_targeted_damage_source(ctx) {
        return Err(err("targeted damage requires a spell or admitted source ability"));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_i32_as_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if ctx.schema_version >= 3
        && is_spell_source(ctx)
        && amount_val
            .as_object()
            .and_then(|obj| str_field(obj, "origin"))
            == Some("paid_sacrifice_creature_stat")
    {
        require_single_sacrifice_cost(ctx)?;
        let amount = lower_amount_with_bindings(
            amount_val,
            Some(CostSlotId(0)),
            None,
            ctx.schema_version,
        )?;
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

fn lower_damage_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    let v6 = ctx.schema_version >= 6;
    require_resolving_source(ctx, v6, v6)?;
    if !targets.is_empty()
        || str_field(map, "source") != Some("$source")
        || !ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return Err(err("scoped damage lacks its checked source or has extra targets"));
    }
    let op = req_str(map, "op")?;
    let recipients = match op {
        "damage_each_opponent" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
            vec![RecipientRef::Opponents]
        }
        "damage_fixed_set" => {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            match groups.as_slice() {
                [only] => vec![lower_battlefield_group(only, false, ctx.schema_version)?],
                [first, second] if is_opponents_player_group(first) => vec![
                    RecipientRef::Opponents,
                    lower_battlefield_group(second, false, ctx.schema_version)?,
                ],
                _ => {
                    return Err(err(
                        "damage_fixed_set requires one permanent set or opponents plus one permanent set",
                    ));
                }
            }
        }
        _ => return Err(err("unexpected damage batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?)?;
    Ok(Operation::DamageBatch {
        batch: DamageBatch { amount, recipients },
    })
}

fn lower_damage_fixed_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_allocation") || map.contains_key("multikicker_target_spell_version") {
        return lower_allocated_damage(ctx, map);
    }
    lower_damage_batch(ctx, map, targets, derivatives)
}

fn lower_allocated_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err("allocated damage needs its exact single resolving spell body"));
    }
    if map.get("announced_allocation").and_then(Value::as_bool) == Some(true) {
        require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
        if str_field(map, "source") != Some("$source")
            || !ctx.has_capability("damage.batch.announced_allocation")
        {
            return Err(err("divided damage lacks its source or capability"));
        }
        let total = req_positive_u32(map, "amount")?;
        if !matches!(total, 2 | 3) {
            return Err(err("divided damage total must be 2 or 3"));
        }
        let schema = ability
            .target_schema
            .as_ref()
            .ok_or_else(|| err("divided damage requires a target schema"))?
            .as_object()
            .ok_or_else(|| err("divided damage target schema must be an object"))?;
        require_exact_keys(schema, &["damage_allocation", "groups"])?;
        let alloc = schema["damage_allocation"]
            .as_object()
            .ok_or_else(|| err("damage_allocation must be an object"))?;
        if as_u16(&alloc["schema_version"]) != Some(1)
            || as_positive_i32_as_u32(&alloc["total"]) != Some(total)
        {
            return Err(err("damage_allocation does not match declared fixed total"));
        }
        let groups = req_array(schema, "groups")?;
        if groups.len() != 1 {
            return Err(err("divided damage requires exactly one damageable group"));
        }
        let group = groups[0]
            .as_object()
            .ok_or_else(|| err("divided damage group must be an object"))?;
        if !is_damageable_group(group)
            || as_u16(&group["min"]) != Some(1)
            || as_positive_i32_as_u32(&group["max"]) != Some(total)
        {
            return Err(err("divided damage group bounds do not match fixed total"));
        }
        return Ok(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total,
            },
        });
    }

    // Multikicker each-target damage.
    require_exact_keys(map, &["op", "source", "multikicker_target_spell_version"])?;
    if str_field(map, "source") != Some("$source")
        || as_u16(&map["multikicker_target_spell_version"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "casting.multikicker.fixed_mana",
                "target.cardinality.multikicker_distinct",
            ],
        )
    {
        return Err(err("multikicker damage lacks its authored X and distinct target cohort"));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .ok_or_else(|| err("multikicker damage requires a target schema"))?
        .as_object()
        .ok_or_else(|| err("multikicker damage target schema must be an object"))?;
    let cost = schema
        .get("multikicker_target_cost")
        .and_then(Value::as_object)
        .ok_or_else(|| err("multikicker damage requires multikicker_target_cost"))?;
    require_exact_keys(cost, &["instance_id", "requirements", "schema_version"])?;
    let instance_id = req_str(cost, "instance_id")?;
    if instance_id.is_empty() || as_u16(&cost["schema_version"]) != Some(1) {
        return Err(err("multikicker target cost has invalid identity or version"));
    }
    let reqs = cost["requirements"]
        .as_object()
        .ok_or_else(|| err("multikicker requirements must be an object"))?;
    let price = parse_mana_cost_map(reqs)?;
    if price.generic != 1 || price.colored != [0; 6] {
        return Err(err("multikicker target cost must be {GENERIC: 1}"));
    }
    if !ctx.record.mana_cost.as_deref().is_some_and(|m| m.starts_with("{X}")) {
        return Err(err("multikicker damage requires an {X} printed mana cost"));
    }
    let slot = resolve_addon_slot(ability, instance_id)?;
    Ok(Operation::AllocatedDamage {
        allocation: AllocatedDamage::MultiKickerEach {
            group: TargetGroupId(0),
            kicker_slot: CostSlotId(slot),
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    })
}

fn lower_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || !is_spell_source(ctx) || targets.len() != 2 {
        return Err(err("creature_power_damage requires a V4+ resolving spell with two target roles"));
    }
    let kind = req_str(map, "kind")?;
    let mode = match kind {
        "bite" => {
            require_exact_keys(
                map,
                &["op", "kind", "source", "source_lki", "target", "target_must_be_creature"],
            )?;
            if str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || map["target_must_be_creature"].as_bool() != Some(false)
            {
                return Err(err("bite creature_power_damage has invalid operands"));
            }
            CreatureDamageMode::OneSided
        }
        "fight" => {
            require_exact_keys(
                map,
                &["op", "kind", "source", "source_lki", "target", "target_must_be_creature"],
            )?;
            if str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || map["target_must_be_creature"].as_bool() != Some(true)
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err("fight creature_power_damage lacks exact roles or capabilities"));
            }
            CreatureDamageMode::Fight
        }
        "target_creature_power_trample_excess" => {
            if str_field(map, "source") != Some("$target.0")
                || str_field(map, "target") != Some("$target.1")
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err("trample-excess damage lacks exact roles or capabilities"));
            }
            CreatureDamageMode::TrampleExcess
        }
        other => {
            return Err(err(format!(
                "unsupported creature_power_damage kind `{other}`"
            )));
        }
    };
    Ok(Operation::CreaturePowerDamage {
        source: 0,
        recipient: 1,
        mode,
    })
}

// ============================================================================
// Life & drain
// ============================================================================

fn lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Retained target-controller life gain following exile (V4+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 4
            || !is_spell_source(ctx)
            || !is_creature_target_list(targets)
            || ctx.current_instruction_index != Some(1)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "life.change.effect",
                    "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount",
                    "target.revalidate_resolution",
                ],
            )
        {
            return Err(err("target-controller life needs the exact preceding exile and power"));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err("target-controller life requires preceding exile_permanent on $target.0"));
        }
        let delta = map
            .get("delta")
            .and_then(Value::as_object)
            .ok_or_else(|| err("target-controller life delta must be an object"))?;
        if str_field(delta, "kind") != Some("scalar_effect_amount")
            || str_field(delta, "origin") != Some("target_characteristic")
            || str_field(delta, "characteristic") != Some("power")
            || as_u16(&delta["coefficient"]) != Some(1)
            || as_u16(&delta["schema_version"]) != Some(1)
        {
            return Err(err("target-controller life requires scalar target power characteristic"));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot: 0,
                characteristic: EffectiveStat::Power,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    require_exact_keys(map, &["op", "player", "delta"])?;
    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("life gain requires `$controller` and bounded target scope"));
    }
    let amount = req_positive_u32(map, "delta")?;
    Ok(Operation::GainLife { amount })
}

fn lower_lose_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;

    // Each-opponent scope.
    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"])?;
        if str_field(map, "scope") != Some("each_opponent") || !targets.is_empty() {
            return Err(err("each-opponent lose_life cannot bind additional targets"));
        }
        require_resolving_source(ctx, true, false)?;
        let amount = lower_batch_amount(ctx, req_field(map, "amount")?)?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"])?;
    let amount = lower_life_amount(ctx, req_field(map, "amount")?)?;
    let losers = match req_str(map, "player")? {
        "$controller" => {
            if targets.len() > 1 {
                return Err(err("controller lose_life supports at most one parent target slot"));
            }
            RecipientRef::Controller
        }
        "$target.0" => {
            if !matches!(
                targets,
                [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
            ) {
                return Err(err("targeted lose_life requires one announced player target"));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "lose_life requires `$controller` or `$target.0`, got `{other}`"
            )));
        }
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

fn lower_life_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("opponents life batch requires schema version 3+"));
    }
    require_resolving_source(ctx, ctx.schema_version >= 6, false)?;
    if !targets.is_empty() {
        return Err(err("opponents life batch cannot bind additional targets"));
    }
    let op = req_str(map, "op")?;
    let gain = match op {
        "life_loss_then_gain_actual" => {
            require_exact_keys(map, &["op", "player", "amount", "schema_version"])?;
            if str_field(map, "player") != Some("$controller")
                || as_u16(&map["schema_version"]) != Some(1)
            {
                return Err(err("actual-loss gain requires checked controller and version 1"));
            }
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            }
        }
        "lose_life_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            CompanionGain::None
        }
        "drain_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            let fixed = req_positive_u32(map, "amount")? as i32;
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            }
        }
        _ => return Err(err("unexpected life batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?)?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers: RecipientRef::Opponents,
            gain,
        },
    })
}

// ============================================================================
// Draw
// ============================================================================

fn lower_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "player", "count", "private"])?;
    if map["private"].as_bool() != Some(true) {
        return Err(err("draw instruction requires `private: true`"));
    }

    // Target-controller draw following nonland permanent exile (V5+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 5
            || !is_spell_source(ctx)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || req_positive_u32(map, "count")? != 1
            || targets.len() != 1
            || ctx.current_instruction_index != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "resolution.target_controller_information",
                    "target.revalidate_resolution",
                    "zone.draw.library_to_hand",
                ],
            )
        {
            return Err(err("target-controller draw lacks its exact preceding nonland exile"));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err("target-controller draw requires preceding exile_permanent on $target.0"));
        }
        return Ok(Operation::DrawFor {
            amount: 1,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("draw requires `$controller` and bounded target scope"));
    }
    let amount = req_positive_u32(map, "count")?;
    Ok(Operation::Draw { amount })
}

fn lower_draw_each_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    let count = req_positive_u32(map, "count")?;

    // All-player symmetrical draw.
    if map.len() == 2 && targets.is_empty() {
        return Ok(Operation::DrawEachPlayer { amount: count });
    }

    // Two-player draw (controller + announced opponent player, e.g. Loran ab3).
    if exact_keys(map, &["op", "players", "count"])
        && targets == [TargetRequirement::OpponentPlayer]
    {
        let players = req_array(map, "players")?;
        if players.len() == 2
            && players[0].as_str() == Some("$controller")
            && players[1].as_str() == Some("$target.0")
        {
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: count },
                    Operation::DrawFor {
                        amount: count,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            });
        }
    }
    Err(err("draw_each_player uses an unrepresented player scope or target binding"))
}

// ============================================================================
// Destroy / bounce / exile / reanimate / shuffle target
// ============================================================================

fn parse_regeneration(map: &Map<String, Value>) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err("regeneration_prohibited must be `true` when present")),
    }
}

fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"])?;
        if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err("legacy destroy requires `$target.0` creature target"));
    }

    let ability = require_ability(ctx)?;
    let selected_source_sacrifice = ctx.schema_version >= 5
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
        && ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .and_then(|c| c.get("sacrifice_source"))
            .and_then(Value::as_bool)
            == Some(true)
        && ctx.has_capability("activation.source_zone_change.fixed")
        && is_permanent_target_list(targets);
    if !selected_source_sacrifice {
        require_resolving_source(ctx, true, false)?;
    }

    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") { 3 } else { 2 };
    if map.len() != expected_len
        || str_field(map, "card") != Some("$target.0")
        || !is_permanent_target_list(targets)
    {
        return Err(err("targeted destruction requires the exact announced permanent"));
    }
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
            regeneration,
        },
    })
}

fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() || str_field(map, "source") != Some("$source") {
        return Err(err("destroy_all requires V3+, no targets, and `$source`"));
    }
    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") { 4 } else { 3 };
    if map.len() != expected_len || !map.contains_key("set") {
        return Err(err("destroy_all has unexpected or missing selector fields"));
    }

    let selector = map["set"]
        .as_object()
        .ok_or_else(|| err("destroy_all `set` must be an object"))?;
    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let ability = require_ability(ctx)?;
    let activated_counter_sweep = ctx.schema_version >= 6
        && has_counter_absence
        && !has_mv
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
        && ability
            .cost_schema
            .as_ref()
            .and_then(Value::as_object)
            .and_then(|c| c.get("sacrifice_source"))
            .and_then(Value::as_bool)
            == Some(true)
        && has_all_caps(
            ctx,
            &[
                "permanent.destroy.fixed_set",
                "state_query.permanent.counter_absence",
            ],
        );

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err("mana_value_filter and counter_absence sweeps require schema version 6+"));
        }
        if !is_spell_source(ctx) && !activated_counter_sweep {
            return Err(err("mass destruction mode requires a resolving spell or sacrifice sweep"));
        }
        if has_counter_absence && !ctx.has_capability("state_query.permanent.counter_absence") {
            return Err(err("counter_absence mass destruction requires its capability dependency"));
        }
        if has_mv && !ctx.has_capability("state_query.permanent.mana_value_filter") {
            return Err(err("mana_value_filter mass destruction requires its capability dependency"));
        }
        let expected_keys = if has_mv {
            &[
                "controller_relation",
                "target_controller",
                "query",
                "exclude_source",
                "mana_value_filter",
            ][..]
        } else {
            &[
                "controller_relation",
                "target_controller",
                "query",
                "exclude_source",
            ][..]
        };
        require_exact_keys(selector, expected_keys)?;
        if !selector["target_controller"].is_null() {
            return Err(err("mass destruction set requires null target_controller"));
        }
        let relation = parse_controller_relation(req_str(selector, "controller_relation")?)?;
        let exclude_source = req_bool(selector, "exclude_source")?;
        let mut predicate = lower_object_predicate(
            &selector["query"],
            &[Zone::Battlefield],
            relation,
            exclude_source,
            ctx.schema_version,
            false,
            has_counter_absence,
        )?;
        if has_mv {
            predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
        }
        return Ok(Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::Battlefield { predicate },
                regeneration,
            },
        });
    }

    // Standard destroy_all.
    require_resolving_source(ctx, true, false)?;
    let recipient = lower_battlefield_group(&map["set"], true, ctx.schema_version)?;
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: recipient,
            regeneration,
        },
    })
}

fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("bounce requires `$target.0`"));
    }
    if targets == [TargetRequirement::Creature]
        || (ctx.schema_version >= 4 && is_battlefield_object_target(targets))
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err("bounce requires a creature or V4+ battlefield permanent target"))
}

fn lower_return_graveyard_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if ctx.schema_version >= 3
        && str_field(map, "card") == Some("$target.0")
        && matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err("return_graveyard_card_to_owner_hand requires V3+ own_graveyard target"))
}

fn lower_exile(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err("exile requires `$target.0` creature target"))
}

fn lower_exile_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if !is_spell_source(ctx)
        || str_field(map, "card") != Some("$target.0")
        || targets.len() != 1
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err("exile_permanent requires a resolving spell targeting `$target.0` at index 0"));
    }
    let ability = require_ability(ctx)?;
    match ability.effects.len() {
        1 if ctx.has_capability("permanent.exile.effect") => Ok(Operation::Exile { target: 0 }),
        2 if is_permanent_target_list(targets) => Ok(Operation::Exile { target: 0 }),
        _ => Err(err("exile_permanent lacks its admitted spell body or capability")),
    }
}

fn lower_exile_public_graveyard_card(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if str_field(map, "card") != Some("$target.0") || !is_graveyard_object_target(targets) {
        return Err(err("exile_public_graveyard_card requires one graveyard card target"));
    }
    if ctx.schema_version >= 4 && is_spell_source(ctx) {
        return Ok(Operation::Exile { target: 0 });
    }
    if ctx.schema_version >= 6 && is_event_zone(ctx, "permanent.enter.self", "battlefield") {
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err("exile_public_graveyard_card lacks a supported spell or self-entry source"))
}

fn lower_exile_public_graveyard_card_result(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "battlefield")
        || !is_graveyard_object_target(targets)
    {
        return Err(err("exile_public_graveyard_card_result requires an activated graveyard exile"));
    }
    require_exact_keys(map, &["op", "card", "result"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("exile_public_graveyard_card_result requires `$target.0`"));
    }
    let result = map["result"]
        .as_object()
        .ok_or_else(|| err("graveyard card result must be an object"))?;
    match as_u16(&result["schema_version"]) {
        Some(1) => {
            require_exact_keys(result, &["schema_version", "card_type", "source_counter", "life_gain"])?;
            let counter = result["source_counter"]
                .as_object()
                .ok_or_else(|| err("source_counter must be an object"))?;
            if str_field(result, "card_type") != Some("creature")
                || str_field(counter, "counter") != Some("+1/+1")
                || as_u16(&counter["amount"]) != Some(1)
                || as_u16(&result["life_gain"]) != Some(1)
                || !has_all_caps(
                    ctx,
                    &[
                        "card.exile.public_graveyard_creature_counter_life",
                        "card.exile.public_graveyard",
                        "target.revalidate_resolution",
                        "counter.producer.fixed_effect",
                        "life.change.effect",
                    ],
                )
            {
                return Err(err("invalid graveyard creature card result descriptor"));
            }
            Ok(Operation::Sequence {
                body: vec![
                    Operation::Exile { target: 0 },
                    Operation::Conditional {
                        condition: EffectCondition::PriorZoneCardType {
                            slot: 0,
                            origin: Zone::Graveyard,
                            card_type: CardType::Creature,
                        },
                        then_body: vec![
                            Operation::AddSourceCounters {
                                kind: crate::game::artifacts::instruction::CounterKind::PlusOnePlusOne,
                                count: 1,
                            },
                            Operation::GainLife { amount: 1 },
                        ],
                        else_body: Vec::new(),
                    },
                ],
            })
        }
        Some(2) => Err(err(
            "graveyard permanent-card result (v2) requires a PriorZonePermanentCard variant on EffectCondition",
        )),
        _ => Err(err("unsupported exile_public_graveyard_card_result schema version")),
    }
}

fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || !is_spell_source(ctx) || targets.len() != 1 {
        return Err(err("reanimate requires a V4+ resolving spell and one target"));
    }
    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &["op", "card", "controller", "entry_counter", "schema_version", "source", "tapped"],
        )?;
        if str_field(map, "card") != Some("$target.0")
            || str_field(map, "controller") != Some("$controller")
            || str_field(map, "source") != Some("$stack")
            || as_u16(&map["schema_version"]) != Some(6)
            || map["tapped"].as_bool() != Some(false)
            || !ctx.has_capability("zone.reanimate.conditional_entry_counters")
        {
            return Err(err("reanimation entry counter lacks its exact selected result"));
        }
        let ec = map["entry_counter"]
            .as_object()
            .ok_or_else(|| err("entry_counter must be an object"))?;
        require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"])?;
        let kind = lower_counter_kind(req_str(ec, "counter_name")?, ctx.schema_version)?;
        let count = req_positive_u32(ec, "amount")?;
        let required_type = parse_card_type(req_str(ec, "required_entry_type")?)?;
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(EntryCounterOperand {
                kind,
                count,
                required_type,
            }),
        });
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"])?;
    if str_field(map, "card") != Some("$target.0")
        || str_field(map, "controller") != Some("$controller")
        || map["tapped"].as_bool() != Some(false)
        || !ctx.has_capability("zone.reanimate.fixed_target")
    {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }
    Ok(Operation::Reanimate {
        target: 0,
        entry_counter: None,
    })
}

fn lower_self_zone_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "graveyard")
        || !targets.is_empty()
        || !ctx.has_capability("zone.self_move.activated")
    {
        return Err(err("self_zone_move requires an untargeted own-graveyard activation"));
    }
    require_exact_keys(map, &["op", "destination", "origin", "source_form", "tapped"])?;
    if str_field(map, "destination") != Some("battlefield")
        || str_field(map, "origin") != Some("graveyard")
        || str_field(map, "source_form") != Some("card")
        || map["tapped"].as_bool() != Some(true)
    {
        return Err(err("self_zone_move requires graveyard->battlefield tapped card form"));
    }
    Ok(Operation::ReanimateSourceTapped)
}

fn lower_shuffle_into_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || str_field(map, "card") != Some("$target.0")
        || !is_battlefield_object_target(targets)
        || ctx.current_instruction_index != Some(0)
        || !has_all_caps(
            ctx,
            &[
                "library.shuffle.target_permanent_then_reveal",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Err(err("shuffle_into_library lacks its exact preceding target-owner frame"));
    }
    Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 })
}

fn lower_target_permanent_shuffle_reveal(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "schema_version", "player"])?;
    let player = map["player"]
        .as_object()
        .ok_or_else(|| err("library reveal player must be an object"))?;
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || as_u16(&map["schema_version"]) != Some(1)
        || !is_target_info_ref(player, "target_owner_information")
        || !is_battlefield_object_target(targets)
        || ctx.current_instruction_index != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "library.shuffle.target_permanent_then_reveal",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Err(err("library reveal lacks its exact preceding target-owner shuffle"));
    }
    Ok(Operation::RevealLibraryTopFor {
        recipient: RecipientRef::TargetOwner { slot: 0 },
    })
}

// ============================================================================
// Counters (reuses `super::quantities::lower_counter_kind`: 21 fixed + 12 kw)
// ============================================================================

fn lower_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::game::artifacts::instruction::CounterKind;

    require_exact_keys(map, &["op", "card", "counter", "amount", "source"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters requires `$source` binding"));
    }
    let counter_name = req_str(map, "counter")?;
    let count = req_positive_u32(map, "amount")?;
    let card = req_str(map, "card")?;

    // Preserved V1–V5 fast paths.
    if let Some(ab) = ctx.current_ability {
        if ctx.schema_version >= 5
            && targets.is_empty()
            && card == "$source.zone_object"
            && counter_name == "page"
            && count == 1
            && ab.has_capability("trigger.event.owned_commander_entry_or_attack")
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::Page,
                count: 1,
            });
        }
        if ctx.schema_version >= 3
            && targets.is_empty()
            && ab.event == "creature.attacks"
            && card == "$source.zone_object"
            && counter_name == "+1/+1"
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count,
            });
        }
    }
    if card == "$target.0" && counter_name == "+1/+1" && is_creature_target_list(targets) {
        return Ok(Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count,
        });
    }

    // General V6 path covering all 21 fixed + 12 keyword counters.
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "general counter kind `{counter_name}` requires schema version 6+"
        )));
    }
    let ab = require_ability(ctx)?;
    let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if card == "$source.zone_object"
        && targets.is_empty()
        && SOURCE_COUNTER_EVENTS.contains(&event_zone)
    {
        return Ok(Operation::AddSourceCounters { kind, count });
    }
    if card == "$target.0"
        && is_permanent_target_list(targets)
        && TARGET_COUNTER_EVENTS.contains(&event_zone)
    {
        return Ok(Operation::AddCounters {
            target: 0,
            kind,
            count,
        });
    }
    Err(err("place_counters lacks an admitted source/target binding or event frame"))
}

fn lower_remove_all_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("remove_all_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if !ctx.has_capability("counter.removal.all_effect") {
        return Err(err("remove_all_counters lacks counter.removal.all_effect capability"));
    }
    if str_field(map, "source") != Some("$source") || !targets.is_empty() {
        return Err(err("remove_all_counters requires untargeted `$source` binding"));
    }

    // Named counter sweep (e.g. Oblivion Stone ab2: counter = "fate").
    if map.contains_key("all_permanents_named_version") {
        require_exact_keys(map, &["op", "source", "all_permanents_named_version", "counter"])?;
        if as_u16(&map["all_permanents_named_version"]) != Some(1) {
            return Err(err("named remove_all_counters requires version 1"));
        }
        let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
        return Ok(Operation::RemoveAllCounters {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            counter: Some(kind),
        });
    }

    if map.contains_key("all_permanents_then_token_exile_version") {
        return Err(err(
            "remove_all_counters with token exile requires a dedicated sequence lowering",
        ));
    }

    require_exact_keys(map, &["op", "source", "predicate"])?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    Ok(Operation::RemoveAllCounters {
        predicate,
        counter: None,
    })
}

// ============================================================================
// Tokens & Living Weapon
// ============================================================================

fn lower_create_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Target-controller token result (e.g. following destroy on $target.0).
    let recipient = if let Some(ctrl_obj) = map.get("controller").and_then(Value::as_object) {
        if ctx.schema_version < 3
            || !is_target_info_ref(ctrl_obj, "target_controller_information")
            || !is_permanent_target_list(targets)
            || !ctx.has_capability("resolution.target_controller_information")
        {
            return Err(err("target-controller token lacks proved controller binding"));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx == 0 || idx >= ability.effects.len() {
            return Err(err("target-controller token lacks preceding destruction"));
        }
        let prefix = ability.effects[idx - 1]
            .as_object()
            .ok_or_else(|| err("preceding instruction must be an object"))?;
        if str_field(prefix, "op") != Some("destroy")
            || str_field(prefix, "card") != Some("$target.0")
        {
            return Err(err("target-controller token lacks preceding destroy on `$target.0`"));
        }
        let _ = parse_regeneration(prefix)?;
        Some(RecipientRef::TargetController { slot: 0 })
    } else {
        if !targets.is_empty() {
            return Err(err("controller create_token does not accept targets"));
        }
        None
    };

    // Normalize controller to "$controller" when deriving the token definition.
    let mut normalized = map.clone();
    if recipient.is_some() {
        normalized.insert("controller".to_owned(), Value::String("$controller".to_owned()));
    }

    // Attack-this-combat token creation (V5+).
    if ctx.schema_version >= 5
        && (map.contains_key("created_token_attack_this_combat")
            || map.contains_key("created_token_haste_version"))
    {
        if as_u16(&map["created_token_attack_this_combat"]) != Some(1)
            || as_u16(&map["created_token_haste_version"]) != Some(1)
            || as_u16(&map["quantity"]) != Some(1)
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || !has_all_caps(
                ctx,
                &[
                    "token.creation.fixed_attack_this_combat",
                    "token.creation.fixed_temporary_haste",
                ],
            )
        {
            return Err(err("attack-this-combat token lacks exact beginning-combat frame"));
        }
        normalized.remove("created_token_attack_this_combat");
        normalized.remove("created_token_haste_version");
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAttackThisCombat { token });
    }

    // Dynamic quantity token creation (V3+).
    let quantity_val = req_field(map, "quantity")?;
    if quantity_val.is_object() {
        if ctx.schema_version < 3 {
            return Err(err("dynamic token quantity requires schema version 3+"));
        }
        let amount = lower_batch_amount(ctx, quantity_val)?;
        if let Some(binding) = amount_binding_id(quantity_val)? {
            let ability = require_ability(ctx)?;
            let count_same = ability
                .effects
                .iter()
                .filter_map(|e| e.as_object()?.get("quantity"))
                .filter(|q| amount_binding_id(q).ok().flatten() == Some(binding))
                .count();
            if count_same != 1 {
                return Err(err("token quantity binding is not unique within ability"));
            }
        }
        normalized.insert("quantity".to_owned(), Value::from(1));
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
        });
    }

    // Fixed creature or predefined artifact token (Treasure, Gold, Food, Clue, Map).
    let count = quantity_val
        .as_u64()
        .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
        .ok_or_else(|| err("create_token quantity must be a positive u32"))?;
    let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateToken {
        token,
        count,
        recipient,
    })
}

fn lower_living_weapon(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
    {
        return Err(err("Living Weapon requires V6 untargeted self-entry trigger"));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "source", "controller", "token", "token_mechanics"],
    )?;
    if as_u16(&map["schema_version"]) != Some(1)
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "controller") != Some("$controller")
        || !has_all_caps(
            ctx,
            &[
                "attachment.action.fixed_source",
                "token.creation.fixed_definition",
                "trigger.keyword.living_weapon",
            ],
        )
    {
        return Err(err("Living Weapon lacks its exact source or capabilities"));
    }
    let token_obj = map["token"]
        .as_object()
        .ok_or_else(|| err("Living Weapon token must be an object"))?;
    if as_u16(&token_obj["quantity"]) != Some(1)
        || str_field(token_obj, "controller") != Some("$controller")
    {
        return Err(err("Living Weapon requires one controller-owned token"));
    }
    let token_def = lower_fixed_token(ctx, &map["token"])?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenThenAttachSource { token })
}

fn lower_created_token_fights(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.effects.len() != 1
    {
        return Err(err("created_token_fights requires one untargeted V6 resolving spell"));
    }
    require_exact_keys(map, &["op", "created_token_fights", "token"])?;
    if as_u16(&map["created_token_fights"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "token.creation.fixed_opponent_fights",
                "damage.creature_power.fixed_interaction",
                "damage.batch.fixed_set",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "token.creation.fixed_definition",
                "token.creation.quantity_replacement",
            ],
        )
    {
        return Err(err("created_token_fights lacks required version or capabilities"));
    }
    let token_spec = map["token"]
        .as_object()
        .ok_or_else(|| err("created_token_fights token must be an object"))?;
    require_exact_keys(token_spec, &["name", "characteristics"])?;
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert("controller".to_owned(), Value::String("$controller".to_owned()));
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("name".to_owned(), token_spec["name"].clone());
    synth.insert("characteristics".to_owned(), token_spec["characteristics"].clone());
    let token_def = lower_fixed_token(ctx, &Value::Object(synth))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenFightOpponents { token })
}

// ============================================================================
// Continuous temporary modifiers
// ============================================================================

fn lower_target_or_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op")?;
    let card = req_str(map, "card")?;

    // V6 source-bound modifier on battlefield non-resolve ability.
    if ctx.schema_version >= 6 && card == "$source.zone_object" && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err("source modifier requires a battlefield non-resolve ability"));
        }
        let modifier = match op {
            "grant_keyword_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "keyword"])?;
                let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
                build_modifier(0, 0, vec![kw])?
            }
            "modify_stats_until_end_of_turn" => {
                require_exact_keys(map, &["op", "card", "power", "toughness"])?;
                build_modifier(req_i32(map, "power")?, req_i32(map, "toughness")?, Vec::new())?
            }
            _ => return Err(err("unexpected modifier opcode")),
        };
        return Ok(Operation::ModifySource { modifier });
    }

    if targets.len() != 1 || card != "$target.0" {
        return Err(err("target modifier requires `$target.0` and one target slot"));
    }
    if op == "grant_keyword_until_end_of_turn" {
        require_exact_keys(map, &["op", "card", "keyword"])?;
        let kw = parse_single_keyword(req_str(map, "keyword")?, ctx.schema_version)?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier: build_modifier(0, 0, vec![kw])?,
            condition: None,
        });
    }

    let modifier = build_modifier(req_i32(map, "power")?, req_i32(map, "toughness")?, Vec::new())?;
    if !map.contains_key("target_condition") {
        require_exact_keys(map, &["op", "card", "power", "toughness"])?;
        return Ok(Operation::ModifyTarget {
            target: 0,
            modifier,
            condition: None,
        });
    }
    require_exact_keys(map, &["op", "card", "power", "toughness", "target_condition"])?;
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
        false,
        false,
        false,
    )?;
    Ok(Operation::ModifyTarget {
        target: 0,
        modifier,
        condition: Some(predicate),
    })
}

fn lower_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("apply_source_characteristics_until_end_of_turn requires schema version 3+"));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err("source characteristics modifier requires a battlefield non-resolve ability"));
    }
    if str_field(map, "card") != Some("$source.zone_object") {
        return Err(err("source modifier requires `$source.zone_object`"));
    }
    const UNSET: &[&str] = &[
        "base_power",
        "base_toughness",
        "set_card_types",
        "set_subtypes",
        "set_colors",
    ];
    for key in UNSET {
        if map.get(*key).is_some_and(|v| !v.is_null()) {
            return Err(err(format!("source modifier cannot set `{key}`")));
        }
    }
    if !targets.is_empty() && !source_modifier_follows_human_return(ctx, map) {
        return Err(err("source modifier cannot carry unsupported targets"));
    }
    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let keywords = lower_modifier_keywords(req_field(map, "keywords")?, ctx.schema_version)?;
    Ok(Operation::ModifySource {
        modifier: build_modifier(power, toughness, keywords)?,
    })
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

fn lower_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err("selection modifier does not accept targets"));
    }
    require_exact_keys(map, &["op", "predicate", "power", "toughness", "keywords"])?;

    // Dynamic paired +X/+X selection modifier (e.g. Overwhelming Stampede).
    if map["power"].is_object() || map["toughness"].is_object() {
        if ctx.schema_version < 6
            || !is_spell_source(ctx)
            || !has_all_caps(
                ctx,
                &[
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "quantity_expression.public_characteristic_aggregate",
                    "quantity_expression.scalar_effect_amount",
                ],
            )
        {
            return Err(err("dynamic selection modifier lacks resolving spell scope or capabilities"));
        }
        let amount = lower_paired_stat_aggregate(&map["power"], &map["toughness"], ctx.schema_version)?;
        let keywords = lower_modifier_keywords(&map["keywords"], ctx.schema_version)?;
        let predicate = lower_object_predicate_ext(
            &map["predicate"],
            Some(&[Zone::Battlefield]),
            None,
            None,
            ctx.schema_version,
            false,
            false,
            false,
        )?;
        return Ok(Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        });
    }

    let power = req_i32(map, "power")?;
    let toughness = req_i32(map, "toughness")?;
    let keywords = lower_modifier_keywords(&map["keywords"], ctx.schema_version)?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    Ok(Operation::ModifySelection {
        predicate,
        modifier: build_modifier(power, toughness, keywords)?,
    })
}

// ============================================================================
// Tap / untap / regenerate / combat declaration restrictions
// ============================================================================

fn lower_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if ctx.schema_version < 4
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || str_field(map, "card") != Some("$target.0")
        || targets.len() != 1
        || !has_all_caps(ctx, &["permanent.tap.effect", "target.revalidate_resolution"])
    {
        return Err(err("tap requires a V4+ self-entry trigger targeting one creature"));
    }
    Ok(Operation::TapTarget { target: 0 })
}

fn lower_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("untap requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    // Untap source (e.g. Thermo-Alchemist trigger).
    if (card == "$source.zone_object" || card == "$source") && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err("untap_source requires a battlefield non-resolve ability"));
        }
        return Ok(Operation::UntapSource);
    }
    // Untap target Forest (e.g. Arbor Elf).
    if card == "$target.0"
        && targets.len() == 1
        && is_event_zone(ctx, "activate", "battlefield")
    {
        return Ok(Operation::UntapTarget { target: 0 });
    }
    Err(err("untap lacks an admitted source or target binding"))
}

fn lower_regenerate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    // Self-regeneration (e.g. Thrun).
    if ctx.schema_version >= 6
        && card == "$source.zone_object"
        && targets.is_empty()
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.self_activation")
    {
        return Ok(Operation::RegenerateSource);
    }
    if ctx.schema_version >= 5
        && card == "$target.0"
        && targets == [TargetRequirement::Creature]
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.fixed_effect")
    {
        return Ok(Operation::Regenerate { target: 0 });
    }
    Err(err("regenerate requires an exact activated source or target creature"))
}

fn lower_declaration_restriction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err("declaration restriction grant requires schema version 5+"));
    }
    require_exact_keys(map, &["op", "card", "restriction"])?;
    let card = req_str(map, "card")?;
    let restriction = combat_restrictions::lower_declaration_restriction(
        &map["restriction"],
        ctx.schema_version,
    )?;
    if card == "$source.zone_object" && targets.is_empty() && ctx.schema_version >= 6 {
        return Ok(Operation::GrantSelfDeclarationRestriction { restriction });
    }
    if card == "$target.0" && is_creature_target_list(targets) {
        let is_string_restriction = map["restriction"].is_string();
        let cap_ok = if is_string_restriction {
            ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
        } else {
            ctx.has_capability("combat.declaration.temporary_blocker_predicate")
        };
        if !cap_ok {
            return Err(err("declaration restriction grant lacks its required capability"));
        }
        return Ok(Operation::GrantDeclarationRestriction {
            target: 0,
            restriction,
        });
    }
    Err(err("declaration restriction requires `$target.0` creature or V6 `$source.zone_object`"))
}

// ============================================================================
// Library & hand selection
// ============================================================================

fn lower_scry(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("scry requires schema version 4+"));
    }
    require_event_zone_in(ctx, &[("resolve", "stack"), ("activate", "battlefield")])?;
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("scry requires `$controller`"));
    }
    let count = as_positive_u16(&map["count"])
        .ok_or_else(|| err("scry count must be a positive u16"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    })
}

fn lower_surveil(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("surveil requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("library.surveil.fixed_controller") {
        return Err(err("surveil lacks library.surveil.fixed_controller capability"));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("surveil count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Surveil { count },
        });
    }
    if exact_keys(map, &["op", "player", "count", "optional"])
        && str_field(map, "player") == Some("$controller")
        && map["optional"].as_bool() == Some(true)
        && targets.is_empty()
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Surveil { count },
                }],
            },
        });
    }
    Err(err("surveil shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    let count = as_positive_u16(req_field(map, "count")?)
        .ok_or_else(|| err("mill count must be a positive u16"))?;
    if exact_keys(map, &["op", "player", "count"])
        && str_field(map, "player") == Some("$controller")
        && targets.is_empty()
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Mill { count },
        });
    }
    Err(err("mill shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_explore(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("explore requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_ACTION_EVENTS)?;
    if exact_keys(map, &["op", "player", "card"]) {
        if str_field(map, "player") == Some("$source.controller")
            && str_field(map, "card") == Some("$source")
            && targets.is_empty()
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: None },
            });
        }
        if str_field(map, "player") == Some("$target.controller.0")
            && str_field(map, "card") == Some("$target.0")
            && is_creature_target_list(targets)
        {
            return Ok(Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            });
        }
    }
    Err(err("explore shape or target binding is outside the closed LibraryInstruction contract"))
}

fn lower_search(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("search requires schema version 4+"));
    }
    require_event_zone_in(ctx, LIBRARY_SPLIT_EVENTS)?;
    if !targets.is_empty()
        || str_field(map, "zone") != Some("library")
        || map.get("shuffle_after").and_then(Value::as_bool) != Some(true)
    {
        return Err(err("search requires untargeted library search with shuffle_after: true"));
    }
    let count = map
        .get("count")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search count bounds must be an object"))?;
    let min = as_u16(&count["minimum"]).ok_or_else(|| err("search minimum must be u16"))?;
    let max = as_u16(&count["maximum"]).ok_or_else(|| err("search maximum must be u16"))?;
    let selector = map
        .get("selector")
        .and_then(Value::as_object)
        .ok_or_else(|| err("search selector must be an object"))?;
    let dest = req_str(map, "destination")?;

    // Single basic land -> battlefield tapped (classic ramp).
    if is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "battlefield"
        && exact_keys(
            map,
            &[
                "op",
                "count",
                "destination",
                "enters_tapped_override",
                "selector",
                "shuffle_after",
                "zone",
            ],
        )
        && map["enters_tapped_override"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        });
    }

    // Single basic land -> hand revealed (e.g. Bushwhack mode 1).
    if ctx.schema_version >= 6
        && is_basic_land_selector(selector)
        && min == 1
        && max == 1
        && dest == "hand"
        && exact_keys(
            map,
            &["op", "count", "destination", "reveal", "selector", "shuffle_after", "zone"],
        )
        && map["reveal"].as_bool() == Some(true)
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            },
        });
    }

    // Single Forest or Plains -> battlefield untapped (V5+).
    if ctx.schema_version >= 5
        && min == 1
        && max == 1
        && dest == "battlefield"
        && exact_keys(map, &["op", "zone", "count", "selector", "destination", "shuffle_after"])
        && exact_keys(selector, &["types", "subtypes_any"])
        && is_single_str_array(&selector["types"], "land")
    {
        let land_selector = match single_str_array(&selector["subtypes_any"]) {
            Some("forest") => LandSelector::Forest,
            Some("plains") => LandSelector::Plains,
            _ => return Err(err("land search subtype selector is outside Forest/Plains")),
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLand {
                    search: LandSearch {
                        selector: land_selector,
                        placement: LandPlacement::Battlefield,
                    },
                },
            },
        });
    }

    // 0..=2 basic lands: first tapped to battlefield, second to hand (V5+).
    if ctx.schema_version >= 5
        && is_basic_land_selector(selector)
        && min == 0
        && max == 2
        && dest == "hand"
        && map.get("reveal").and_then(Value::as_bool) == Some(true)
        && map.get("shuffle_before_placement").and_then(Value::as_bool) == Some(false)
        && as_u16(&map["schema_version"]) == Some(5)
    {
        if let Some(alloc) = map.get("allocation").and_then(Value::as_object) {
            if exact_keys(
                alloc,
                &["first_count", "first_destination", "first_tapped", "remainder_destination"],
            ) && as_u16(&alloc["first_count"]) == Some(1)
                && str_field(alloc, "first_destination") == Some("battlefield")
                && alloc["first_tapped"].as_bool() == Some(true)
                && str_field(alloc, "remainder_destination") == Some("hand")
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: LandSelector::Basic,
                                placement: LandPlacement::FirstTappedSecondToHand,
                            },
                        },
                    },
                });
            }
        }
    }

    Err(err("land search selector, split destination, reveal or shuffle timing is unsupported"))
}

fn lower_order_library_top(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("order_library_top requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(map, &["op", "player", "count"])?;
    if str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(3)
        || ctx.current_instruction_index != Some(0)
    {
        return Err(err("order_library_top requires exact count 3 at instruction index 0"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::OrderTop { count: 3 },
        },
    })
}

fn lower_fixed_library_selection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("fixed_library_selection requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "look_count",
            "minimum",
            "maximum",
            "predicate_groups",
            "selection_policy",
            "remainder_destination",
            "remainder_order",
            "public_reveal",
            "selected_reveal",
        ],
    )?;
    let look = as_u16(&map["look_count"])
        .ok_or_else(|| err("fixed_library_selection look_count must be u16"))?;
    let look_ok = if ctx.schema_version >= 6 {
        matches!(look, 2 | 3)
    } else {
        look == 2
    };
    if !look_ok
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["minimum"]) != Some(1)
        || as_u16(&map["maximum"]) != Some(1)
        || map["predicate_groups"].as_array().map(Vec::len) != Some(0)
        || str_field(map, "selection_policy") != Some("fixed_any")
        || str_field(map, "remainder_destination") != Some("library_bottom")
        || str_field(map, "remainder_order") != Some("chosen")
        || map["public_reveal"].as_bool() != Some(false)
        || map["selected_reveal"].as_bool() != Some(false)
    {
        return Err(err("fixed_library_selection lacks exact private top-to-hand policy"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::TopToHand { look },
        },
    })
}

fn lower_shuffle_controller_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("shuffle_controller_library requires an untargeted V5+ resolving spell"));
    }
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") || ctx.current_instruction_index != Some(1) {
        return Err(err("optional shuffle lost its checked top-order and draw frame"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Shuffle,
    })
}

fn lower_fixed_impulse_access(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !is_spell_source(ctx) || !targets.is_empty() {
        return Err(err("fixed_impulse_access requires an untargeted V5+ resolving spell"));
    }
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "duration") != Some("until_end_of_next_turn")
    {
        return Err(err("fixed_impulse_access requires controller until_end_of_next_turn"));
    }
    let count = as_u16(req_field(map, "count")?)
        .ok_or_else(|| err("fixed_impulse_access count must be u16"))?;
    if exact_keys(map, &["op", "player", "count", "duration"]) && count == 2 {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
            },
        });
    }
    if exact_keys(map, &["op", "player", "count", "duration", "schema_version"])
        && count == 3
        && as_u16(&map["schema_version"]) == Some(21)
        && ctx.has_capability("zone.impulse_access.graveyard_optional_price")
    {
        return Ok(Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 3,
                graveyard_free: true,
            },
        });
    }
    Err(err("fixed_impulse_access has an unsupported count or version"))
}

fn lower_reveal_land_or_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !targets.is_empty()
    {
        return Err(err("reveal_controller_library_top_for_placement requires V6 self-entry trigger"));
    }
    require_exact_keys(
        map,
        &["op", "schema_version", "player", "required_type", "entry_optional", "fallback"],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "required_type") != Some("land")
        || map["entry_optional"].as_bool() != Some(false)
        || str_field(map, "fallback") != Some("hand")
    {
        return Err(err("reveal_controller_library_top_for_placement has malformed fields"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::RevealLandOrHand,
    })
}

fn lower_choose_cards_apnap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Ezuri's Predation: created_token_fights payload is encoded on choose_cards_apnap.
    if map.contains_key("created_token_fights") {
        return lower_created_token_fights(ctx, map, targets, derivatives);
    }
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("choose_cards_apnap discard requires V5+ and no targets"));
    }
    require_exact_keys(
        map,
        &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"],
    )?;
    let players = req_array(map, "players")?;
    let count = as_u16(&map["count"]).ok_or_else(|| err("discard count must be u16"))?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let hand_only = ObjectPredicate {
        zones: vec![Zone::Hand],
        ..ObjectPredicate::default()
    };
    if str_field(map, "actor") != Some("$controller")
        || players.len() != 1
        || players[0].as_str() != Some("$controller")
        || str_field(map, "zone") != Some("hand")
        || map["hidden"].as_bool() != Some(true)
        || str_field(map, "then") != Some("discard")
        || !map["prompt"].is_string()
        || !matches!(count, 1 | 2)
        || predicate != hand_only
    {
        return Err(err("discard needs exact private one-player hand selection (count 1 or 2)"));
    }
    Ok(Operation::SelectFromHand {
        instruction: HandSelection::Discard { count },
    })
}

fn lower_put_card_from_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 || !targets.is_empty() {
        return Err(err("put_card_from_hand requires V5+ and no targets"));
    }
    let allowed = if ctx.schema_version >= 6 {
        &[
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("activate", "battlefield"),
        ][..]
    } else {
        &[("resolve", "stack")][..]
    };
    require_event_zone_in(ctx, allowed)?;
    require_exact_keys(map, &["op", "player", "query", "tapped"])?;
    let tapped = req_bool(map, "tapped")?;
    if tapped && ctx.schema_version < 6 {
        return Err(err("put_card_from_hand with `tapped: true` requires schema version 6+"));
    }
    let predicate = lower_object_predicate_ext(
        &map["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let hand_land = ObjectPredicate {
        zones: vec![Zone::Hand],
        types_all: vec![CardType::Land],
        ..ObjectPredicate::default()
    };
    if str_field(map, "player") != Some("$controller") || predicate != hand_land {
        return Err(err("put_card_from_hand requires controller's hand land query"));
    }
    Ok(Operation::SelectFromHand {
        instruction: if tapped {
            HandSelection::PutLandTapped
        } else {
            HandSelection::PutLand
        },
    })
}

// ============================================================================
// Public zone sets / control flow / attachments / stack / turns / resources
// ============================================================================

fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("move_public_zone_set requires V6 and no targets"));
    }
    require_exact_keys(map, &["op", "set", "source"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("move_public_zone_set requires `$source` binding"));
    }
    let set = map["set"]
        .as_object()
        .ok_or_else(|| err("move_public_zone_set `set` must be an object"))?;
    require_exact_keys(
        set,
        &[
            "exclude_source",
            "schema_version",
            "target_seat",
            "origin",
            "destination",
            "relation_axis",
            "seat_relation",
            "query",
        ],
    )?;
    if as_u16(&set["schema_version"]) != Some(1)
        || set["exclude_source"].as_bool() != Some(false)
        || !set["target_seat"].is_null()
    {
        return Err(err("move_public_zone_set has unsupported envelope fields"));
    }
    let predicate = lower_object_predicate_ext(
        &set["query"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    let origin = req_str(set, "origin")?;
    let dest = req_str(set, "destination")?;
    let axis = req_str(set, "relation_axis")?;
    let relation = req_str(set, "seat_relation")?;

    // Evacuation: battlefield creatures -> hand.
    if is_spell_source(ctx)
        && origin == "battlefield"
        && dest == "hand"
        && axis == "controller"
        && relation == "any"
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })
    {
        return Ok(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::BattlefieldCreaturesToHand,
        });
    }

    // Soul-Guide Lantern: opponents' graveyards -> exile.
    if is_event_zone(ctx, "activate", "battlefield")
        && origin == "graveyard"
        && dest == "exile"
        && axis == "owner"
        && relation == "opponents"
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            })
    {
        return Ok(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::OpponentsGraveyardsToExile,
        });
    }

    Err(err("move_public_zone_set uses an unrepresented zone, predicate or relation"))
}

fn lower_offer_optional_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("offer_optional_effect requires schema version 3+"));
    }
    require_exact_keys(map, &["op", "player", "effects"])?;
    let children = req_array(map, "effects")?;
    if children.is_empty() {
        return Err(err("offer_optional_effect requires at least one child effect"));
    }

    // Affected target-controller optional basic-land search (V6, e.g. Path to Exile).
    if let Some(player_obj) = map["player"].as_object() {
        if ctx.schema_version < 6
            || !is_spell_source(ctx)
            || targets.len() != 1
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !ctx.has_capability("resolution.target_controller_information")
            || children.len() != 1
        {
            return Err(err("target-controller optional effect lacks exact departed controller"));
        }
        let search = children[0]
            .as_object()
            .ok_or_else(|| err("affected search child must be an object"))?;
        let sp = search
            .get("searching_player")
            .and_then(Value::as_object)
            .ok_or_else(|| err("affected search requires searching_player"))?;
        if str_field(search, "op") != Some("search")
            || !is_target_info_ref(sp, "target_controller_information")
            || str_field(search, "zone") != Some("library")
            || search.get("shuffle_after").and_then(Value::as_bool) != Some(true)
            || str_field(search, "destination") != Some("battlefield")
            || search.get("enters_tapped_override").and_then(Value::as_bool) != Some(true)
        {
            return Err(err("affected optional search shape is not supported"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::TargetController { slot: 0 },
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0 },
                }],
            },
        });
    }

    if str_field(map, "player") != Some("$controller") {
        return Err(err("optional instruction requires `$controller` actor"));
    }
    let mut body = Vec::with_capacity(children.len());
    for child in children {
        body.push(lower_instruction_with_derivatives(ctx, child, targets, derivatives)?);
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body,
        },
    })
}

fn lower_offer_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "creature.dies.self", "battlefield")
        || !targets.is_empty()
    {
        return Err(err("offer_draw requires an untargeted V5+ self-death trigger"));
    }
    require_exact_keys(map, &["op", "drawer", "player", "count", "private"])?;
    if str_field(map, "drawer") != Some("$controller")
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(1)
        || map["private"].as_bool() != Some(true)
    {
        return Err(err("offer_draw requires private controller draw 1"));
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Draw { amount: 1 }],
        },
    })
}

fn lower_sequence(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("sequence requires schema version 4+"));
    }
    let items = if let Some(arr) = map.get("body") {
        require_exact_keys(map, &["op", "body"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `body` must be an array"))?
    } else if let Some(arr) = map.get("effects") {
        require_exact_keys(map, &["op", "effects"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `effects` must be an array"))?
    } else {
        return Err(err("sequence requires `body` or `effects` array"));
    };
    if items.is_empty() {
        return Err(err("sequence must contain at least one instruction"));
    }
    let mut body = Vec::with_capacity(items.len());
    for item in items {
        body.push(lower_instruction_with_derivatives(ctx, item, targets, derivatives)?);
    }
    Ok(Operation::Sequence { body })
}

fn lower_conditional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || !is_spell_source(ctx) || targets.len() != 1 {
        return Err(err("conditional branch requires a V4+ targeted resolving spell"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
        ],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "cast_fact") != Some("$context.kicked")
    {
        return Err(err("conditional branch has invalid kicked-cast envelope"));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1) {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let idx = ctx
        .current_instruction_index
        .ok_or_else(|| err("conditional branch requires an instruction index"))?;
    let ability = require_ability(ctx)?;
    if idx == 0 || idx >= ability.effects.len() {
        return Err(err("kicked branch requires a preceding return-to-hand instruction"));
    }
    let prev = ability.effects[idx - 1]
        .as_object()
        .ok_or_else(|| err("preceding instruction must be an object"))?;
    if str_field(prev, "op") != Some("bounce") || str_field(prev, "card") != Some("$target.0") {
        return Err(err("kicked branch must follow bounce on `$target.0`"));
    }
    let children = req_array(map, "effects")?;
    if children.len() != 1 {
        return Err(err("kicked branch requires exactly one child instruction"));
    }
    let child = lower_instruction_with_derivatives(ctx, &children[0], &[], derivatives)?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

fn lower_soulbond_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("pairing.soulbond") {
        return Err(err("soulbond choice lacks V6, untargeted scope, or pairing.soulbond"));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield"
        || !matches!(ab.event.as_str(), "permanent.enter.self" | "permanent.enter")
    {
        return Err(err("soulbond choice requires a battlefield entry trigger"));
    }
    let other = ab.event == "permanent.enter";
    let expected_mode = if other { "other_entry" } else { "source_entry" };
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "source_ref",
            "source_identity",
            "mode",
            "entered_ref",
            "entered_identity",
        ],
    )?;
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "source_ref") != Some("$source")
        || str_field(map, "source_identity") != Some("$context.source_logical_object_id")
        || str_field(map, "mode") != Some(expected_mode)
    {
        return Err(err("soulbond choice fields do not match its entry trigger"));
    }
    if other {
        if str_field(map, "entered_ref") != Some("$context.card")
            || str_field(map, "entered_identity") != Some("$context.card_object_identity")
        {
            return Err(err("soulbond other_entry lacks context card bindings"));
        }
    } else if !map["entered_ref"].is_null() || !map["entered_identity"].is_null() {
        return Err(err("soulbond source_entry requires null entered bindings"));
    }
    Ok(Operation::SoulbondChoice)
}

fn lower_controlled_attachment_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || targets.len() != 1
        || !ctx.has_capability("attachment.action.controlled_set_to_target")
    {
        return Err(err("controlled_attachment_set lacks V6, target, or capability"));
    }
    require_exact_keys(map, &["op", "schema_version", "target"])?;
    if as_u16(&map["schema_version"]) != Some(1) || str_field(map, "target") != Some("$target.0") {
        return Err(err("controlled_attachment_set requires version 1 and `$target.0`"));
    }
    Ok(Operation::ControlledAttachmentSet { target: 0 })
}

fn lower_attach_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("targeted_equipment_version") {
        return Err(err(
            "targeted entry attachment requires a dedicated Operation variant",
        ));
    }
    require_exact_keys(map, &["op", "source", "target", "attachment_kind"])?;
    if targets.len() != 1
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "target") != Some("$target.0")
        || str_field(map, "attachment_kind") != Some("equipment")
        || !ctx.has_capability("attachment.action.fixed_source")
    {
        return Err(err("attach requires fixed `$source.zone_object` equipment and `$target.0`"));
    }
    Ok(Operation::AttachSource { target: 0 })
}

fn lower_counter_stack_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "stack"])?;
    if !is_spell_source(ctx)
        || str_field(map, "stack") != Some("$target.0")
        || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
    {
        return Err(err("counter_stack_target requires a resolving spell and non-self stack target"));
    }
    Ok(Operation::CounterStackTarget { target: 0 })
}

fn lower_counter_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !matches!(targets, [TargetRequirement::StackSpell { .. }])
    {
        return Err(err("counter_unless_pay requires a V6 resolving spell targeting a spell"));
    }
    require_exact_keys(map, &["op", "cost", "player", "schema_version", "stack"])?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$target.current_controller.0")
        || str_field(map, "stack") != Some("$target.0")
    {
        return Err(err("counter_unless_pay must quote targeted spell's controller"));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("counter_unless_pay cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err("counter_unless_pay requires a positive generic mana price"));
    }
    Ok(Operation::CounterUnlessPaid { target: 0, price })
}

fn lower_echo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || !targets.is_empty()
        || !ctx.has_capability("trigger.keyword.echo.fixed_mana")
    {
        return Err(err("echo_upkeep requires an untargeted controller upkeep trigger"));
    }
    require_exact_keys(map, &["op", "source", "player", "cost"])?;
    if str_field(map, "source") != Some("$source")
        || str_field(map, "player") != Some("$controller")
    {
        return Err(err("echo_upkeep requires `$source` and `$controller`"));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("echo cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("echo price must be non-zero"));
    }
    Ok(Operation::Echo { price })
}

fn lower_extra_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || targets != [TargetRequirement::Player]
        || ctx.current_instruction_index != Some(0)
        || !ctx.has_capability("turn.extra.fixed_after_current")
    {
        return Err(err("extra_turn requires sole announced player target on resolving spell"));
    }
    require_exact_keys(map, &["op", "player", "source"])?;
    if str_field(map, "player") != Some("$target.0") || str_field(map, "source") != Some("$source") {
        return Err(err("extra_turn requires `$target.0` and `$source`"));
    }
    Ok(Operation::ExtraTurn {
        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
    })
}

fn lower_skip_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_instruction_index != Some(1)
        || !ctx.has_capability("turn.boundary.scheduled_skip")
    {
        return Err(err("schedule_turn_skip lacks its exact ordered controller body"));
    }
    require_exact_keys(map, &["op", "player", "spec"])?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(spec, &["boundary", "count", "scope"])?;
    if str_field(map, "player") != Some("$controller")
        || str_field(spec, "boundary") != Some("turn")
        || as_u16(&spec["count"]) != Some(1)
        || str_field(spec, "scope") != Some("next")
    {
        return Err(err("schedule_turn_skip requires exact controller next-turn count 1"));
    }
    Ok(Operation::SkipNextTurn {
        recipient: RecipientRef::Controller,
    })
}

fn lower_grant_cast_permission(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && map.contains_key("additional_land_plays") {
        require_exact_keys(map, &["op", "additional_land_plays", "player", "schema_version"])?;
        if !is_spell_source(ctx)
            || !targets.is_empty()
            || as_u16(&map["additional_land_plays"]) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || as_u16(&map["schema_version"]) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err("additional_land_play lacks exact controller and turn-duration authority"));
        }
        return Ok(Operation::AdditionalLandPlay);
    }
    Err(err("unsupported grant_cast_permission instruction shape"))
}

fn lower_add_one_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("add_one_mana requires schema version 6+ and no targets"));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::AddOneMana)
}

// ============================================================================
// Explicitly fail-closed handlers (no silent drop)
// ============================================================================

fn fail_reanimate_targets(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err("reanimate_targets requires a dedicated multi-target Operation variant"))
}

fn fail_linked_exile_return(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(format!(
        "`{}` requires native linked-exile-return execution in rules-runtime",
        map.get("op").and_then(Value::as_str).unwrap_or("linked_exile_return")
    )))
}

fn fail_transform(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err("transform requires native double-faced transform execution in rules-runtime"))
}

fn fail_madness_cast_choice(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err("madness_cast_choice requires native madness exile-cast execution in rules-runtime"))
}

fn fail_optional_mana_payment(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err("offer_optional_mana_payment requires native optional mana payment execution"))
}

// ============================================================================
// Shared validation helpers
// ============================================================================

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "unexpected instruction fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required field `{key}`")))
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    req_field(map, key)?
        .as_str()
        .ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn req_bool(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    req_field(map, key)?
        .as_bool()
        .ok_or_else(|| err(format!("field `{key}` must be a boolean")))
}

fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Vec<Value>> {
    req_field(map, key)?
        .as_array()
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

fn req_i32(map: &Map<String, Value>, key: &str) -> LoweringResult<i32> {
    as_i32(req_field(map, key)?)
        .ok_or_else(|| err(format!("field `{key}` must be an i32 integer")))
}

fn req_positive_u32(map: &Map<String, Value>, key: &str) -> LoweringResult<u32> {
    as_positive_i32_as_u32(req_field(map, key)?)
        .ok_or_else(|| err(format!("field `{key}` must be a positive i32 integer")))
}

fn as_i32(val: &Value) -> Option<i32> {
    val.as_i64().and_then(|n| i32::try_from(n).ok())
}

fn as_positive_i32_as_u32(val: &Value) -> Option<u32> {
    let n = val.as_i64()?;
    if n > 0 && n <= i64::from(i32::MAX) {
        Some(n as u32)
    } else {
        None
    }
}

fn as_u16(val: &Value) -> Option<u16> {
    val.as_u64().and_then(|n| u16::try_from(n).ok())
}

fn as_positive_u16(val: &Value) -> Option<u16> {
    let n = as_u16(val)?;
    (n > 0).then_some(n)
}

fn parse_mana_cost_map(map: &Map<String, Value>) -> LoweringResult<ManaCost> {
    if map.len() != 7 || !map.contains_key("GENERIC") {
        return Err(err("mana cost requires exact keys W, U, B, R, G, C, GENERIC"));
    }
    let generic = as_u16(&map["GENERIC"])
        .ok_or_else(|| err("mana cost GENERIC must be a u16"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in COLOR_KEYS.iter().enumerate() {
        colored[idx] = map
            .get(*key)
            .and_then(as_u16)
            .ok_or_else(|| err(format!("mana cost `{key}` must be a u16")))?;
    }
    Ok(ManaCost { generic, colored })
}

fn parse_controller_relation(raw: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "you" => Ok(ControllerRelation::ContextController),
        "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!("unsupported controller relation `{other}`"))),
    }
}

fn resolve_addon_slot(ability: &AbilityIR, instance_id: &str) -> LoweringResult<u16> {
    let mut slot: u16 = 0;
    for handler in &ability.handlers {
        let Some(obj) = handler.as_object() else {
            continue;
        };
        if str_field(obj, "handler_id") == Some("cost.multikicker.fixed-mana.v1") {
            let matches = obj
                .get("cost")
                .or_else(|| obj.get("addon"))
                .and_then(Value::as_object)
                .and_then(|c| str_field(c, "instance_id"))
                == Some(instance_id);
            if matches {
                return Ok(slot);
            }
            slot = slot
                .checked_add(1)
                .ok_or_else(|| err("repeatable addon slot overflow"))?;
        }
    }
    Err(err(format!(
        "multikicker damage lacks its authenticated add-on slot for `{instance_id}`"
    )))
}

fn is_target_info_ref(map: &Map<String, Value>, kind: &str) -> bool {
    exact_keys(map, &["index", "kind", "schema_version"])
        && as_u16(&map["index"]) == Some(0)
        && str_field(map, "kind") == Some(kind)
        && as_u16(&map["schema_version"]) == Some(1)
}

fn is_exile_permanent_target0(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["op", "card"])
            && str_field(m, "op") == Some("exile_permanent")
            && str_field(m, "card") == Some("$target.0")
    })
}

fn is_opponents_player_group(val: &Value) -> bool {
    val.as_object().is_some_and(|m| {
        exact_keys(m, &["kind", "relation"])
            && str_field(m, "kind") == Some("players")
            && str_field(m, "relation") == Some("opponents")
    })
}

fn is_damageable_group(group: &Map<String, Value>) -> bool {
    str_field(group, "predicate") == Some("damageable")
        && group
            .get("categories")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("permanent")
            })
        && group
            .get("zones")
            .and_then(Value::as_array)
            .is_some_and(|a| {
                a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("battlefield")
            })
}

fn is_basic_land_selector(selector: &Map<String, Value>) -> bool {
    exact_keys(selector, &["supertypes", "types"])
        && is_single_str_array(&selector["supertypes"], "basic")
        && is_single_str_array(&selector["types"], "land")
}

fn single_str_array(val: &Value) -> Option<&str> {
    let arr = val.as_array()?;
    (arr.len() == 1).then(|| arr[0].as_str()).flatten()
}

fn is_single_str_array(val: &Value, expected: &str) -> bool {
    single_str_array(val) == Some(expected)
}

fn is_battlefield_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield]
    )
}

fn is_graveyard_object_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Graveyard]
    )
}

fn lower_battlefield_group(
    raw: &Value,
    destruction: bool,
    schema_version: u16,
) -> LoweringResult<RecipientRef> {
    let group = raw
        .as_object()
        .ok_or_else(|| err("scoped permanent set must be an object"))?;
    let expected = if destruction {
        &["controller_relation", "target_controller", "query", "exclude_source"][..]
    } else {
        &["controller_relation", "target_controller", "query", "kind"][..]
    };
    require_exact_keys(group, expected)?;
    if !group["target_controller"].is_null() {
        return Err(err("scoped permanent set requires null target_controller"));
    }
    let relation = parse_controller_relation(req_str(group, "controller_relation")?)?;
    let exclude_source = if destruction {
        req_bool(group, "exclude_source")?
    } else {
        if str_field(group, "kind") != Some("permanents") {
            return Err(err("scoped permanent set requires `kind: \"permanents\"`"));
        }
        false
    };
    let predicate = lower_object_predicate(
        &group["query"],
        &[Zone::Battlefield],
        relation,
        exclude_source,
        schema_version,
        false,
        false,
    )?;
    Ok(RecipientRef::Battlefield { predicate })
}

fn lower_batch_amount(ctx: &LoweringContext<'_>, val: &Value) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("scoped effect requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
        _ => return Err(err("batch requires a source stat, public query, or announced X")),
    }
    if let Some(binding) = amount_binding_id(val)? {
        let ability = require_ability(ctx)?;
        let count_same = ability
            .effects
            .iter()
            .filter_map(|e| e.as_object()?.get("amount"))
            .filter(|a| amount_binding_id(a).ok().flatten() == Some(binding))
            .count();
        if count_same != 1 {
            return Err(err("batch amount does not have one closed binding"));
        }
    }
    Ok(amount)
}

fn lower_life_amount(ctx: &LoweringContext<'_>, val: &Value) -> LoweringResult<AmountExpr> {
    if !val.is_object() {
        let fixed = as_positive_i32_as_u32(val)
            .ok_or_else(|| err("lose_life requires a positive fixed amount"))?;
        return Ok(AmountExpr::Fixed(fixed as i32));
    }
    let amount = lower_amount_with_bindings(val, None, None, ctx.schema_version)?;
    match &amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx)?,
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {}
        _ => return Err(err("lose_life requires a fixed, source stat, or public query amount")),
    }
    Ok(amount)
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if !ctx.record.mana_cost.as_deref().is_some_and(|m| m.contains("{X}")) {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

fn require_single_sacrifice_cost(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    let has_sac = ability
        .cost_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|c| c.get("objects"))
        .and_then(Value::as_array)
        .is_some_and(|objs| {
            objs.len() == 1
                && objs[0]
                    .as_object()
                    .and_then(|o| str_field(o, "kind"))
                    == Some("sacrifice")
        });
    if !has_sac {
        return Err(err("paid damage requires its one declared creature sacrifice cost"));
    }
    Ok(())
}

fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.event == event && ab.active_zone == zone)
}

fn require_event_zone_in(ctx: &LoweringContext<'_>, allowed: &[(&str, &str)]) -> LoweringResult<()> {
    let ab = require_ability(ctx)?;
    if allowed.contains(&(ab.event.as_str(), ab.active_zone.as_str())) {
        Ok(())
    } else {
        Err(err(format!(
            "instruction event/zone ({}, {}) is not admitted",
            ab.event, ab.active_zone
        )))
    }
}

fn require_resolving_source(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
) -> LoweringResult<()> {
    const ENTRY_OR_CAST: &[&str] = &[
        "spell.cast",
        "creature.enter",
        "creature.dies",
        "creature.dies.self",
        "land.enter",
    ];
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack" {
        return Ok(());
    }
    if ENTRY_OR_CAST.contains(&ab.event.as_str())
        && ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("trigger.event.normalized_zone_change")
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return Ok(());
    }
    Err(err("scoped effect requires a resolving spell or admitted occurrence source frame"))
}

fn is_admitted_targeted_damage_source(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx) {
        return true;
    }
    if ctx.schema_version >= 3 && ab.event == "activate" && ab.active_zone == "battlefield" {
        if let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) {
            if ctx.schema_version >= 5
                && ctx.has_capability("activation.selected_zone_change.fixed")
                && costs.get("choices").and_then(Value::as_array).is_some_and(|c| c.len() == 1)
            {
                return true;
            }
            let mana_zero = costs
                .get("mana")
                .and_then(Value::as_object)
                .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
            let tap_or_sac = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
                || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true);
            return mana_zero && tap_or_sac;
        }
        return false;
    }
    if ctx.schema_version >= 5
        && ab.event == "creature.dies.self"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && ab.event_condition.is_none()
        && ab.has_coverage("current_ability_fragment_required")
}

fn has_all_caps(ctx: &LoweringContext<'_>, caps: &[&str]) -> bool {
    caps.iter().all(|cap| ctx.has_capability(cap))
}
