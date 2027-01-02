//! Wave 9 lowering helpers for life, lose-life, drain, and life-gap opcodes.
//!
//! Split verbatim from `w9_life_discard_draw.rs`.

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_queries::quantities::paid_object_activation::{
    lower_verified_paid_object_amount, validate_activation_paid_object_amount,
};
use np_lowering_input::context::require_exact_keys_in_label as require_exact_keys;

pub fn lower_attacker_controller_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use serde_json::json;
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if ability.event != "creature.attacks" || map.get("player") != Some(&json!({
        "kind":"occurrence_controller_information", "schema_version":1
    })) {
        return Ok(None);
    }
    require_exact_keys(map, &["op", "player", "delta"], "attacker controller life")?;
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || ability.template_id() != Some("fixed-typed-effect-public-attack-trigger-v1")
        || !np_lower_attachments::attachments::is_aura_face(ctx)
        || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || ctx.current_mode.is_some()
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || ability.event_condition.as_ref() != Some(&json!({
            "field":"source_attached_player","op":"eq","value":"$context.defender"
        }))
        || !["life.change.effect", "attachment.reference.current_or_lki",
            "resolution.event_player.fixed_result", "resolution.target_controller_information"]
            .into_iter().all(|capability| ability.has_capability(capability))
        || map["op"] != "life" || map["delta"].as_i64() != Some(1)
    {
        return Err(err("attacker controller life requires the exact enchanted-player attack"));
    }
    Ok(Some(Operation::GainLifeAmount {
        amount: AmountExpr::Fixed(1),
        recipient: RecipientRef::OccurrenceController,
    }))
}

pub fn lower_opposing_entrant_owner_life_loss(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic};
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if !ability.has_capability("life.loss.opposing_owner_entry_mana_value") {
        return Ok(None);
    }
    let effect = serde_json::json!({
        "op":"lose_life","player":"$context.owner","amount":{
            "binding_id":null,"characteristic":"mana_value","coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"event_object_characteristic","schema_version":1,
        }
    });
    let condition = serde_json::json!({"all":[
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"owner","op":"ne","value":"$source.controller"},
        {"not":{"field":"types","op":"contains_any","value":["land"]}}
    ]});
    let printed = "Whenever a nonland permanent an opponent owns enters the battlefield under your control, they lose life equal to its mana value.";
    if !targets.is_empty() || effect.as_object() != Some(map)
        || ability.event != "permanent.enter" || ability.active_zone != "battlefield"
        || ability.effects != [effect] || !ability.modes.is_empty() || ability.trigger_limit.is_some()
        || ability.event_condition.as_ref() != Some(&condition)
        || ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| ctx.face.and_then(|face| face.oracle_text.lines().nth(index as usize)))
            != Some(printed)
    {
        return Err(err("entrant owner life loss differs from the exact source clause"));
    }
    Ok(Some(Operation::LifeBatch { batch: LifeBatch {
        amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::ManaValue,
            read: ObjectRead::CurrentOrDeparture,
        }),
        losers: RecipientRef::OccurrenceOwner,
        gain: CompanionGain::None,
    }}))
}

/// The source query can omit an unused state predicate or spell it out as null.
pub fn is_controller_life_lock_protection(value: &Value) -> bool {
    let mut expected = serde_json::json!({
        "op":"modify_all_matching_permanents_until_end_of_turn","power":0,"toughness":0,
        "keywords":["Hexproof","Indestructible"],
        "predicate":{"colors_all":[],"colors_any":[],"controller":"$controller",
            "exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],
            "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
            "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]}
    });
    if value == &expected {
        return true;
    }
    expected["predicate"]["state_predicate"] = Value::Null;
    value == &expected
}

pub fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

pub fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))
}

pub fn as_positive_u32(val: &Value) -> Option<u32> {
    let n = val.as_u64()?;
    if n == 0 || n > u64::from(i32::MAX as u32) {
        None
    } else {
        Some(n as u32)
    }
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if let Some(ability) = ctx.current_ability {
        if !(ability.event == "resolve" && ability.active_zone == "stack") {
            return Err(err("announced X amount requires a resolving spell ability"));
        }
    }
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
    {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

fn require_committed_event_amount(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{label} committed_event_amount requires schema version 6+"
        )));
    }
    let Some(ability) = ctx.current_ability else {
        return Err(err(format!(
            "{label} committed_event_amount requires a triggered ability context"
        )));
    };
    if ability.active_zone == "battlefield"
        && matches!(
            ability.event.as_str(),
            "damage.dealt.self"
                | "damage.dealt"
                | "damage.received"
                | "combat.damage.received"
                | "life.gained"
                | "life.lost"
                | "life.change"
        )
    {
        Ok(())
    } else {
        Err(err(format!(
            "{label} committed_event_amount requires an admitted V6 battlefield damage/life trigger (got event={:?}, active_zone={:?})",
            ability.event, ability.active_zone
        )))
    }
}

fn require_committed_cast_mana_value(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{label} committed_cast_spell_mana_value requires schema version 6+"
        )));
    }
    let Some(ability) = ctx.current_ability else {
        return Err(err(format!(
            "{label} committed_cast_spell_mana_value requires a triggered ability context"
        )));
    };
    if ability.active_zone == "battlefield" && ability.event == "spell.cast" {
        Ok(())
    } else {
        Err(err(format!(
            "{label} committed_cast_spell_mana_value requires an admitted V6 battlefield spell.cast trigger (got event={:?}, active_zone={:?})",
            ability.event, ability.active_zone
        )))
    }
}

fn require_event_object_characteristic(
    ctx: &LoweringContext<'_>,
    label: &str,
) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{label} event_object_characteristic requires schema version 6+"
        )));
    }
    let Some(ability) = ctx.current_ability else {
        return Err(err(format!(
            "{label} event_object_characteristic requires a triggered ability context"
        )));
    };
    if ability.active_zone == "battlefield"
        && matches!(
            ability.event.as_str(),
            "creature.dies"
                | "creature.enter"
                | "permanent.enter"
                | "permanent.leaves"
                | "creature.leaves"
                | "creature.attacks"
                | "permanent.taps"
                | "spell.cast"
        )
    {
        Ok(())
    } else {
        Err(err(format!(
            "{label} event_object_characteristic requires an admitted V6 battlefield event-object trigger (got event={:?}, active_zone={:?})",
            ability.event, ability.active_zone
        )))
    }
}

fn require_target_characteristic(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    slot: u8,
    label: &str,
) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{label} target_characteristic requires schema version 6+"
        )));
    }
    match targets.get(usize::from(slot)) {
        Some(target) if !target.is_player() => Ok(()),
        Some(_) => Err(err(format!(
            "{label} target_characteristic slot {slot} requires a non-player target"
        ))),
        None => Err(err(format!(
            "{label} target_characteristic slot {slot} exceeds declared target count ({})",
            targets.len()
        ))),
    }
}

fn validate_dynamic_amount(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    amount: &AmountExpr,
    label: &str,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(_) | AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => {
            Ok(())
        }
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx),
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            require_committed_event_amount(ctx, label)
        }
        AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
            require_committed_cast_mana_value(ctx, label)
        }
        AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue) => {
            require_ordered_graveyard_target_value(ctx, targets, label, is_graveyard_target)
        }
        AmountExpr::Captured(BoundAmountRef::TargetCharacteristic { slot, .. }) => {
            require_target_characteristic(ctx, targets, *slot, label)
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic { .. }) => {
            require_event_object_characteristic(ctx, label)
        }
        AmountExpr::Captured(BoundAmountRef::PaidObject { .. }) => {
            validate_activation_paid_object_amount(ctx, amount, label)
        }
        AmountExpr::Adjusted { expr, .. } => validate_dynamic_amount(ctx, targets, expr, label, is_graveyard_target),
        AmountExpr::Captured(BoundAmountRef::SourceEntryX) => {
            np_lower_queries::quantities::require_source_entry_x(ctx)
        }
        AmountExpr::FractionOfSubject { .. } => Err(err(format!(
            "{label} fraction-of-subject amount is not supported by this lowering path"
        ))),
        AmountExpr::TargetPlayerBattlefieldCount { .. } => {
            np_lower_queries::quantities::validate_target_player_count(ctx, targets, amount)
        }
        AmountExpr::OpponentLifeLoss(_) | AmountExpr::ContextPlayerQuery { .. } => Err(err(format!(
            "{label} context-player query amount is not supported by this lowering path"
        ))),
        AmountExpr::Captured(other) => Err(err(format!(
            "{label} captured binding `{other:?}` is not supported by this lowering path"
        ))),
    }
}

fn require_ordered_graveyard_target_value(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    label: &str,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<()> {
    use serde_json::json;
    let bad = || err("graveyard target mana value requires its adjacent zone movement");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    let source = matches!((ability.event.as_str(), ability.active_zone.as_str()),
        ("resolve", "stack") | ("permanent.enter.self", "battlefield"));
    if ctx.schema_version < 6 || !source
        || ctx.current_instruction_index != Some(1) || ctx.instruction_child_depth != 0
        || !ctx.has_capability("quantity_expression.graveyard_target_mana_value")
        || !ctx.has_capability("resolution.effect_sequence.fixed_clauses")
        || !matches!(targets, [target]
            if is_graveyard_target(target))
    {
        return Err(bad());
    }
    let [first, second, rest @ ..] = ability.effects.as_slice() else { return Err(bad()); };
    let gain = label == "life.delta"
        && first == &json!({"op":"return_graveyard_card_to_owner_hand","card":"$target.0"})
        && second.get("op").and_then(Value::as_str) == Some("life")
        && (rest.is_empty() || matches!(rest, [last] if last.get("op").and_then(Value::as_str) == Some("exile_resolving_spell")));
    let loss = label == "lose_life.amount" && rest.is_empty()
        && first == &json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false})
        && second.get("op").and_then(Value::as_str) == Some("lose_life");
    if !(gain || loss) || second.get("player").and_then(Value::as_str) != Some("$controller") {
        return Err(bad());
    }
    Ok(())
}

pub fn lower_qualified_optional_entry_loss(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use np_lowering_input::context::str_field;
    use np_lower_inst_helpers::helpers::{has_all_caps, req_positive_u32};
    use serde_json::json;
    let Some(ability) = ctx.current_ability else { return Ok(None) };
    let opponent = json!({"field":"controller","op":"ne","value":"$source.controller"});
    if ctx.schema_version < 6 || ability.event != "creature.enter" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&opponent)
        || str_field(map, "op") != Some("lose_life") || str_field(map, "player") != Some("$context.controller")
        || !targets.is_empty() || ability.target_schema.is_some()
        || ability.trigger_limit.is_some() || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.cost_schema.is_some() || ctx.current_mode.is_some()
        || !has_all_caps(ctx, &["life.change.effect", "effect.choice.optional_fixed",
            "resolution.event_player.fixed_result", "resolution.event_player.optional_opponent_creature_entry_loss",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap"])
        || !matches!(ability.effects.as_slice(), [parent] if parent == &json!({
            "op":"offer_optional_effect","player":"$controller","schema_version":11,
            "effects":[Value::Object(map.clone())]
        }))
        || ctx.instruction_child_depth != 1
    {
        return Ok(None);
    }
    let amount = i32::try_from(req_positive_u32(map, "amount")?)
        .map_err(|_| err("opponent entry life loss exceeds i32"))?;
    // Use captured entry facts. The object may change controller before resolution.
    Ok(Some(Operation::LifeBatch { batch: LifeBatch {
        amount: AmountExpr::Fixed(amount),
        losers: RecipientRef::ContextPlayer,
        gain: CompanionGain::None,
    }}))
}

pub fn is_untargeted_life_prohibition_mode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> bool {
    let Some(mode) = ctx.current_mode else { return false };
    let Some(ability) = ctx.current_ability else { return false };
    let id = format!("mode_{}", usize::from(mode) + 1);
    targets.is_empty() && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0 && ability.has_capability("choice.modal.fixed_nonrepeating")
        && ability.target_schema.as_ref().and_then(|schema| schema.get("modes"))
            .and_then(|modes| modes.get(id.as_str())).is_some_and(|selected| {
                selected.get("groups").and_then(Value::as_array).is_some_and(Vec::is_empty)
                    && matches!(selected.get("effects").and_then(Value::as_array).map(Vec::as_slice),
                        Some([effect]) if effect.as_object() == Some(map))
            })
}

pub fn selected_self_damage_table_life_mode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> bool {
    use serde_json::json;
    use np_lower_inst_helpers::helpers::has_all_caps;
    let (Some(ability), Some(mode)) = (ctx.current_ability, ctx.current_mode) else { return false };
    let Some(schema) = ability.target_schema.as_ref() else { return false };
    let loss = json!({"op":"lose_life","scope":"all_active_players","amount":1});
    let gain = json!({"op":"life","scope":"all_active_players","delta":1,"public_life_gain_version":1});
    let body = |index: u8, effect: &Value| {
        schema.pointer(&format!("/modes/mode_{}", index + 1)).is_some_and(|branch|
            branch["groups"].as_array().is_some_and(Vec::is_empty)
                && matches!(branch["effects"].as_array().map(Vec::as_slice), Some([node]) if node == effect))
    };
    ctx.schema_version >= 6 && !ctx.has_instruction_children()
        && ctx.current_instruction_index == Some(0) && targets.is_empty()
        && ability.event == "damage.dealt.self" && ability.active_zone == "battlefield"
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
        && ability.trigger_limit.is_none() && ability.cost_schema.is_none() && ability.handlers.is_empty()
        && has_all_caps(ctx,&["choice.modal.fixed_nonrepeating", "life.change.effect",
            "life.gain.fixed_public_scope", "trigger.event.normalized_damage", "trigger.placement.apnap"])
        && schema["mode_count"] == 1 && schema["min_modes"] == 1 && schema["max_modes"] == 1
        && schema["modes"].as_object().is_some_and(|modes| modes.len() == 2)
        && body(0, &loss) && body(1, &gain)
        && [loss, gain].get(usize::from(mode)).and_then(Value::as_object) == Some(map)
}

pub fn lower_dynamic_amount(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    raw: &Value,
    label: &str,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<AmountExpr> {
    if raw.get("origin").and_then(Value::as_str) == Some("target_creature_power")
        && !matches!(targets, [TargetRequirement::Creature])
        && !matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [np_game_types::object::Zone::Battlefield]
                && (predicate.types_all.contains(&np_card_program::artifacts::CardType::Creature)
                    || predicate.types_any == [np_card_program::artifacts::CardType::Creature]))
    {
        return Err(err(format!("{label} target_creature_power requires one battlefield creature")));
    }
    if let Some(amount) = np_lower_queries::quantities::lower_largest_creature_type_group_amount(ctx, raw)? {
        return Ok(amount);
    }
    let amount = lower_verified_paid_object_amount(ctx, raw)?;
    if matches!(amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err(format!("{label} fixed amount must be positive")));
    }
    validate_dynamic_amount(ctx, targets, &amount, label, is_graveyard_target)?;
    Ok(amount)
}

pub fn is_single_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    )
}

fn is_single_object_or_stack_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [target] if !target.is_player() && (target.is_battlefield_object() || target.is_stack())
    )
}

pub fn reject_unrepresented_amount_kind(raw: &Value, label: &str) -> LoweringResult<()> {
    if let Some(obj) = raw.as_object() {
        if let Some(kind) = obj.get("kind").and_then(Value::as_str) {
            match kind {
                "third_quantity"
                | "per_player_public_query_life_loss_amount"
                | "existing_named_counter_count"
                | "current_turn_spell_count_life" => {
                    return Err(err(format!(
                        "{label} amount kind `{kind}` is not yet representable in AmountExpr"
                    )));
                }
                "scalar_effect_amount" => match obj.get("origin").and_then(Value::as_str) {
                    Some("public_characteristic_aggregate")
                    | Some("cast_mana_color_count") => {
                        return Err(err(format!(
                            "{label} scalar origin `{}` is not yet representable in AmountExpr",
                            obj["origin"].as_str().unwrap_or("")
                        )));
                    }
                    _ => {}
                },
                _ => {}
            }
        }
    }
    Ok(())
}

// ============================================================================
// 1. life -> Operation::GainLife | Operation::GainLifeAmount
// ============================================================================

/// Lower `life` into [`Operation::GainLife`] (fixed positive `delta` for `$controller`) or
/// [`Operation::GainLifeAmount`] (V6 dynamic `delta` for `$controller`, or V6 fixed/dynamic
/// `delta` for `$target.0` with one announced player/opponent target).
///
/// Fails closed on:
/// - `player: "$target.0"` without schema version 6+ and a single `Player | OpponentPlayer` target
/// - `player` object refs (`target_controller_information` belongs to the
///   exact 2-instruction Swords exile path in `instructions::lower_life`)
/// - unrepresented `delta` origins (`public_characteristic_aggregate`).
///   `event_object_characteristic` is admitted on V6+ battlefield event-object
///   triggers; `committed_event_amount` is admitted on
///   V6+ battlefield damage/life triggers matching `effects/admission.rs`, and
///   `committed_cast_spell_mana_value` is admitted on V6+ battlefield
///   `spell.cast` triggers.
pub fn converge_draw_damage_life(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> bool {
    use serde_json::json;
    let amount = json!({"kind":"scalar_effect_amount","origin":"cast_mana_color_count",
        "schema_version":6,"coefficient":1,"binding_id":null,"characteristic":null,"history_fact":null});
    let gain = json!({"op":"life","player":"$controller","delta":amount});
    ctx.schema_version >= 6 && ctx.current_instruction_index == Some(2)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && targets == [TargetRequirement::Player, TargetRequirement::AnyTarget]
        && gain.as_object() == Some(map)
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.modes.is_empty()
                && ["quantity_expression.spent_mana_color_count","life.change.effect",
                    "target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
                && ability.target_schema.as_ref() == Some(&json!({"groups":[
                    {"categories":["player"],"id":"clause_0","max":1,"min":1,"player_relation":"any","zones":["player"]},
                    {"categories":["player","permanent"],"id":"clause_1","max":1,"min":1,
                        "predicate":"damageable","zones":["player","battlefield"]},
                ]}))
                && ability.effects == [
                    json!({"op":"draw","count":amount,"player":"$target_group.clause_0.0","private":true}),
                    json!({"op":"damage","amount":amount,"source":"$source","target":"$target_group.clause_1.0"}),
                    gain,
                ]
        })
}

pub fn lower_life_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<Operation> {
    if map.contains_key("public_life_gain_version") {
        require_exact_keys(map, &["op", "scope", "delta", "public_life_gain_version"], "public life")?;
        let fail = || err("all_active_players life gain lacks the fixed public gain source");
        let ability = ctx.current_ability.ok_or_else(fail)?;
        let exact_source = ctx.schema_version >= 6 && ctx.instruction_child_depth == 0
            && ability.event == "resolve" && ability.active_zone == "stack" && ability.modes.is_empty()
            && ["life.change.effect", "life.gain.fixed_public_scope"].iter()
                .all(|capability| ability.has_capability(capability));
        let exact_body = match ability.effects.as_slice() {
            [life] => life.as_object() == Some(map) && targets.is_empty()
                && ctx.current_instruction_index == Some(0),
            [exile, life] => life.as_object() == Some(map)
                && ctx.current_instruction_index == Some(1)
                && exile == &serde_json::json!({"op":"exile_permanent","card":"$target.0"})
                && matches!(targets, [TargetRequirement::Creature]
                    | [TargetRequirement::Object { .. }])
                && ["permanent.exile.effect", "resolution.effect_sequence.fixed_clauses", "target.revalidate_resolution"]
                    .iter().all(|capability| ability.has_capability(capability)),
            _ => false,
        };
        if !exact_source || !exact_body || req_str(map, "op", "public life")? != "life"
            || req_str(map, "scope", "public life")? != "all_active_players"
            || map["public_life_gain_version"].as_u64() != Some(1)
        {
            return Err(fail());
        }
        let amount = as_positive_u32(&map["delta"]).ok_or_else(fail)?;
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(i32::try_from(amount).map_err(|_| fail())?),
            recipient: RecipientRef::AllPlayers,
        });
    }
    if map.contains_key("players") {
        require_exact_keys(map, &["op", "players", "delta"], "life")?;
        if req_str(map, "op", "life")? != "life" {
            return Err(err("life op mismatch"));
        }
        if ctx.schema_version < 6 {
            return Err(err("scoped `players` life gain requires schema version 6+"));
        }
        if !targets.is_empty() {
            return Err(err("scoped `players` life gain does not accept targets"));
        }
        let players_obj = req_field(map, "players", "life")?
            .as_object()
            .ok_or_else(|| err("life.players must be an object"))?;
        if players_obj.len() == 2
            && players_obj.get("kind").and_then(Value::as_str)
                == Some("death_controller_opponents")
            && players_obj.get("schema_version").and_then(Value::as_u64) == Some(1)
        {
            if !ctx
                .current_ability
                .is_some_and(|ab| ab.event == "creature.dies")
            {
                return Err(err(
                    "life `death_controller_opponents` requires a `creature.dies` trigger",
                ));
            }
            let amount = as_positive_u32(req_field(map, "delta", "life")?).ok_or_else(|| {
                err("death_controller_opponents life gain requires a positive fixed integer `delta`")
            })?;
            return Ok(Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(i32::try_from(amount).map_err(|_| {
                    err("death_controller_opponents life gain exceeds the supported amount")
                })?),
                recipient: RecipientRef::ContextPlayerOpponents,
            });
        }
        return Err(err(
            "life uses an unrepresented object `players` descriptor",
        ));
    }
    require_exact_keys(map, &["op", "player", "delta"], "life")?;
    if req_str(map, "op", "life")? != "life" {
        return Err(err("life op mismatch"));
    }

    let player = req_field(map, "player", "life")?;
    if player.is_object() {
        return Err(err(
            "life with object `player` requires the exact preceding exile_permanent and scalar target power",
        ));
    }
    let player_str = player
        .as_str()
        .ok_or_else(|| err("life.player must be a string"))?;
    let recipient = match player_str {
        "$controller" => {
            let bounded = if ctx.schema_version == 1 {
                targets.is_empty()
            } else {
                targets.len() <= 1
            };
            if !bounded {
                return Err(err(
                    "life gain requires `$controller` and bounded target scope",
                ));
            }
            RecipientRef::Controller
        }
        "$target.0" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "targeted life gain (`player: \"$target.0\"`) requires schema version 6+",
                ));
            }
            if !is_single_player_target(targets) {
                return Err(err(
                    "targeted life gain (`player: \"$target.0\"`) requires one announced player or opponent target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!("life requires `$controller`, got `{other}`")));
        }
    };

    let delta = req_field(map, "delta", "life")?;
    if let Some(amount) = as_positive_u32(delta) {
        return match recipient {
            RecipientRef::Controller => Ok(Operation::GainLife { amount }),
            RecipientRef::AnnouncedTarget { .. } => {
                let fixed = i32::try_from(amount)
                    .map_err(|_| err("targeted life `delta` exceeds i32::MAX"))?;
                Ok(Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(fixed),
                    recipient,
                })
            }
            _ => Err(err("unexpected life recipient")),
        };
    }

    if ctx.schema_version < 6 {
        return Err(err("dynamic life `delta` requires schema version 6+"));
    }
    reject_unrepresented_amount_kind(delta, "life.delta")?;
    let amount = lower_dynamic_amount(ctx, targets, delta, "life.delta", is_graveyard_target)?;
    Ok(Operation::GainLifeAmount { amount, recipient })
}

// ============================================================================
// 2. draw -> Operation::Draw | Operation::DrawAmount | Operation::DrawFor
// ============================================================================

/// Lower `lose_life` into [`Operation::LifeBatch`] with [`CompanionGain::None`].
///
/// Supports `scope: "each_opponent"` ([`RecipientRef::Opponents`]) and
/// `scope: "all_active_players"` ([`RecipientRef::AllPlayers`]) on schema v6+
/// with empty target scope, `player: "$controller"` / `"$target.0"`, plus
/// `player: "$target.current_controller.0"` and `target_controller_information`
/// (`index: 0, schema_version: 1`) -> [`RecipientRef::TargetController`] for a
/// single non-player battlefield object or stack target.
///
/// Also supports `occurrence_controller_information` (`schema_version: 1`) ->
/// [`RecipientRef::OccurrenceController`] with empty targets on battlefield
/// `permanent.tap`, `creature.attacks`, `creature.blocks`, and
/// `creature.becomes_blocked_by` triggers.
///
/// Fails closed with exact gap messages for other object `player` bindings,
/// context bindings, and
/// unrepresented `amount.kind` (`half_quantity`, `third_quantity`,
/// `per_player_public_query_life_loss_amount`,
/// `target_player_public_query_amount`, `current_turn_spell_count_life`).
pub fn lower_lose_life_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    if req_str(map, "op", "lose_life")? != "lose_life" {
        return Err(err("lose_life op mismatch"));
    }

    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"], "lose_life")?;
        let scope = req_str(map, "scope", "lose_life")?;
        let losers = match scope {
            "each_opponent" => RecipientRef::Opponents,
            "all_active_players" => RecipientRef::AllPlayers,
            _ => {
                return Err(err(format!(
                    "lose_life scope `{scope}` with {} target(s) is not supported",
                    targets.len()
                )));
            }
        };
        if !targets.is_empty() {
            return Err(err(format!(
                "lose_life scope `{scope}` with {} target(s) is not supported",
                targets.len()
            )));
        }
        let amount_val = req_field(map, "amount", "lose_life")?;
        reject_unrepresented_amount_kind(amount_val, "lose_life.amount")?;
        let amount = lower_dynamic_amount(ctx, targets, amount_val, "lose_life.amount", is_graveyard_target)?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"], "lose_life")?;
    let player_val = req_field(map, "player", "lose_life")?;
    let losers = if let Some(player_obj) = player_val.as_object() {
        let kind = player_obj
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        match kind {
            "target_controller_information" => {
                require_exact_keys(
                    player_obj,
                    &["index", "kind", "schema_version"],
                    "lose_life.player",
                )?;
                if player_obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
                    return Err(err(
                        "lose_life.player target_controller_information requires `schema_version: 1`",
                    ));
                }
                if player_obj.get("index").and_then(Value::as_u64) != Some(0) {
                    return Err(err(
                        "lose_life.player target_controller_information requires `index: 0`",
                    ));
                }
                if !is_single_object_or_stack_target(targets) {
                    return Err(err(
                        "lose_life target_controller_information requires one non-player object or stack target",
                    ));
                }
                RecipientRef::TargetController { slot: 0 }
            }
            "occurrence_controller_information" => {
                require_exact_keys(player_obj, &["kind", "schema_version"], "lose_life.player")?;
                if player_obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
                    return Err(err(
                        "lose_life.player occurrence_controller_information requires `schema_version: 1`",
                    ));
                }
                if !targets.is_empty() {
                    return Err(err(
                        "lose_life occurrence_controller_information requires no targets",
                    ));
                }
                let Some(ability) = ctx.current_ability else {
                    return Err(err(
                        "lose_life occurrence_controller_information requires a triggered ability context",
                    ));
                };
                let attached_damage = ability.event == "damage.received"
                    && ability.target_schema.is_none()
                    && ctx.has_capability("resolution.target_controller_information")
                    && ctx.has_capability("resolution.event_player.fixed_result")
                    && np_lower_triggers::combat::damage::is_exact_attached_creature_damage_received(ctx, ability)?;
                if !attached_damage && (ability.active_zone != "battlefield"
                    || !matches!(
                        ability.event.as_str(),
                        "permanent.tap"
                            | "creature.attacks"
                            | "creature.blocks"
                            | "creature.becomes_blocked_by"
                    ))
                {
                    return Err(err(format!(
                        "lose_life occurrence_controller_information requires an admitted battlefield trigger (got event={:?}, active_zone={:?})",
                        ability.event, ability.active_zone
                    )));
                }
                RecipientRef::OccurrenceController
            }
            _ => {
                return Err(err(format!(
                    "lose_life with object player kind `{kind}` requires runtime RecipientRef binding"
                )));
            }
        }
    } else {
        let player_str = player_val
            .as_str()
            .ok_or_else(|| err("lose_life.player must be a string"))?;
        match player_str {
            "$controller" => RecipientRef::Controller,
            "$target.0" => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted lose_life requires one announced player target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            "$target.current_controller.0" => {
                if !is_single_object_or_stack_target(targets) {
                    return Err(err(
                        "lose_life for `$target.current_controller.0` requires one non-player object or stack target",
                    ));
                }
                RecipientRef::TargetController { slot: 0 }
            }
            "$context.player"
            | "$context.defending_player"
            | "$context.previous_controller"
            | "$context.controller"
            | "$context.target" => {
                return Err(err(format!(
                    "lose_life context player binding `{player_str}` requires runtime RecipientRef binding"
                )));
            }
            other => {
                return Err(err(format!(
                    "lose_life player binding `{other}` is not supported"
                )));
            }
        }
    };

    let amount_val = req_field(map, "amount", "lose_life")?;
    reject_unrepresented_amount_kind(amount_val, "lose_life.amount")?;
    let amount = lower_dynamic_amount(ctx, targets, amount_val, "lose_life.amount", is_graveyard_target)?;
    if losers == RecipientRef::OccurrenceController
        && ctx.current_ability.is_some_and(|ability| ability.event == "damage.received")
        && amount != AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
    {
        return Err(err("attached damage life loss requires the exact committed amount"));
    }
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

// ============================================================================
// 5. drain_each_opponent / drain_opponent -> Operation::LifeBatch
// ============================================================================

/// Lower `drain_each_opponent` into [`Operation::LifeBatch`] with
/// [`CompanionGain::Simultaneous`], supporting both fixed and dynamic
/// [`AmountExpr`] values.
pub fn lower_drain_each_opponent_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_each_opponent requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "amount"], "drain_each_opponent")?;
    if req_str(map, "op", "drain_each_opponent")? != "drain_each_opponent" {
        return Err(err("drain_each_opponent op mismatch"));
    }
    if !targets.is_empty() {
        return Err(err("drain_each_opponent cannot bind additional targets"));
    }
    let amount_val = req_field(map, "amount", "drain_each_opponent")?;
    reject_unrepresented_amount_kind(amount_val, "drain_each_opponent.amount")?;
    let amount = lower_dynamic_amount(ctx, targets, amount_val, "drain_each_opponent.amount", is_graveyard_target)?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: amount.clone(),
            losers: RecipientRef::Opponents,
            gain: CompanionGain::Simultaneous {
                amount,
                recipient: RecipientRef::Controller,
            },
        },
    })
}

/// Lower `drain_opponent` into [`Operation::LifeBatch`] with
/// [`CompanionGain::Simultaneous`], supporting both fixed and dynamic
/// [`AmountExpr`] values.
pub fn lower_drain_opponent_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    is_graveyard_target: fn(&TargetRequirement) -> bool,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_opponent requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "target", "amount"], "drain_opponent")?;
    if req_str(map, "op", "drain_opponent")? != "drain_opponent" {
        return Err(err("drain_opponent op mismatch"));
    }
    if req_str(map, "target", "drain_opponent")? != "$target.0" {
        return Err(err("drain_opponent requires `target: \"$target.0\"`"));
    }
    if !is_single_player_target(targets) {
        return Err(err(
            "drain_opponent requires one announced player or opponent target",
        ));
    }
    let amount_val = req_field(map, "amount", "drain_opponent")?;
    reject_unrepresented_amount_kind(amount_val, "drain_opponent.amount")?;
    let amount = lower_dynamic_amount(ctx, targets, amount_val, "drain_opponent.amount", is_graveyard_target)?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: amount.clone(),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::Simultaneous {
                amount,
                recipient: RecipientRef::Controller,
            },
        },
    })
}

// ============================================================================
// 6. discard_whole_hands / discard_hands -> Operation::DiscardHands
// ============================================================================

/// Gap handler for `set_life_total` (15 wave6 cards / 23 corpus occ).
/// `Operation::SetLifeTotal` is now executed in `effects.rs`, lifted in
/// `result_operands.rs`, and lowered in `w7_inst_life.rs`; this fallback only
/// fires for unrouted or unsupported `set_life_total` shapes.
///
/// Corpus keys: `["op", "player", "schema_version", "value"]` (17 occ:
/// `$controller` 11, `$target.0` 5, `$context.defending_player` 1) or
/// `["op", "schema_version", "scope", "value"]` (6 occ: `"all_active_players"`).
pub fn lower_set_life_total_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let kind = map
        .get("value")
        .and_then(Value::as_object)
        .and_then(|v| v.get("kind"))
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    Err(err(format!(
        "set_life_total (value.kind=`{kind}`) is not lowered by this fallback; Operation::SetLifeTotal is lowered in w7_inst_life.rs"
    )))
}

/// Gap handler for `exchange_two_life_totals` (5 wave6 cards / 5 corpus occ) and
/// `exchange_life_and_source_characteristic` (7 wave5 cards / 6 solo).
///
/// Minimal spec for `exchange_two_life_totals`:
/// ```ignore
/// Operation::ExchangeLifeTotals {
///     first: RecipientRef,  // Controller (2 cards) | AnnouncedTarget { slot: 0 } (3 cards)
///     second: RecipientRef, // AnnouncedTarget { slot: 0 } (2 cards) | AnnouncedTarget { slot: 1 } (3 cards)
/// }
/// ```
/// Corpus keys: `["exchange", "op", "players"]` (5/5 occ):
/// - `exchange.scope == "two_targets"`: `["$target.0", "$target.1"]`, 2 `any` player targets (*Axis of Mortality*, *Profane Transfusion*, *Soul Conduit*)
/// - `exchange.scope == "controller_and_opponent"`: `["$controller", "$target.0"]`, 1 `opponent` player target (*Mirror Universe*, *Magus of the Mirror*)
pub fn lower_exchange_life_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("exchange_life");
    Err(err(format!(
        "{op} requires a new Operation::ExchangeLifeTotals variant"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    #[allow(dead_code)]
    fn lower_draw_w9(
        _ctx: &LoweringContext<'_>,
        _map: &Map<String, Value>,
        _targets: &[TargetRequirement],
        _derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        Err(err("deferred: requires np-lower-inst-lib-search::draw::lower_draw_w9"))
    }

    #[test]
    fn enchanted_player_attack_gains_for_the_occurrence_controller() {
        use np_lowering_input::input::FaceIR;
        let record = CardRecord::default();
        let program = CardProgram { faces: vec![FaceIR {
            face_id: "front".into(), type_line: "Enchantment — Aura Curse".into(), ..Default::default()
        }], ..Default::default() };
        let mut ability = AbilityIR {
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            event_condition: Some(json!({"field":"source_attached_player","op":"eq","value":"$context.defender"})),
            provenance: json!({"template_id":"fixed-typed-effect-public-attack-trigger-v1"}),
            effects: vec![json!({"op":"life","delta":1,
                "player":{"kind":"occurrence_controller_information","schema_version":1}})],
            capability_dependencies: ["life.change.effect", "attachment.reference.current_or_lki",
                "resolution.event_player.fixed_result", "resolution.target_controller_information"].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_attacker_controller_life(&ctx, ability.effects[0].as_object().unwrap(), &[])
        };
        assert_eq!(lower(&ability).unwrap(), Some(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(1), recipient: RecipientRef::OccurrenceController,
        }));
        ability.event_condition.as_mut().unwrap()["value"] = json!("$context.player");
        assert!(lower(&ability).is_err());
    }

    fn test_record(mana_cost: Option<&str>) -> CardRecord {
        let mut val = json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "type_line": "Sorcery",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        });
        if let Some(mc) = mana_cost {
            val["mana_cost"] = json!(mc);
        }
        serde_json::from_value(val).expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn life_fixed_and_dynamic_announced_x() {
        let rec = test_record(Some("{X}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let fixed = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$controller", "delta": 4})),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(fixed, Operation::GainLife { amount: 4 });

        let dyn_x = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            dyn_x,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: RecipientRef::Controller,
            }
        );
    }

    #[test]
    fn life_rejects_targeted_and_unrepresented_origins() {
        let rec = test_record(Some("{1}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let targeted = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$target.0", "delta": 3})),
            &[TargetRequirement::Player],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            targeted,
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(3),
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );

        let targeted_non_player = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$target.0", "delta": 3})),
            &[TargetRequirement::Creature],
            &mut derivs,
         |_| false);
        assert!(targeted_non_player.is_err());

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let targeted_v5 = lower_life_w9(
            &ctx_v5,
            &obj(json!({"op": "life", "player": "$target.0", "delta": 3})),
            &[TargetRequirement::Player],
            &mut derivs,
         |_| false);
        assert!(targeted_v5.is_err());

        let event_orig = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "scalar_effect_amount",
                    "origin": "committed_event_amount",
                    "binding_id": null,
                    "characteristic": null,
                    "coefficient": 1,
                    "history_fact": null,
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
         |_| false);
        assert!(
            event_orig
                .unwrap_err()
                .message
                .contains("committed_event_amount")
        );
    }

    #[test]
    fn lose_life_and_drain_shapes() {
        let rec = test_record(Some("{X}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let all_active_instr =
            obj(json!({"op": "lose_life", "scope": "all_active_players", "amount": 2}));
        let all_active = lower_lose_life_w9(&ctx, &all_active_instr, &[], &mut derivs, |_| false).unwrap();
        assert_eq!(
            all_active,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        );

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_lose_life_w9(&ctx_v5, &all_active_instr, &[], &mut derivs, |_| false).is_err());
        assert!(
            lower_lose_life_w9(
                &ctx,
                &all_active_instr,
                &[TargetRequirement::Player],
                &mut derivs
            , |_| false)
            .is_err()
        );

        let drain_x = lower_drain_each_opponent_w9(
            &ctx,
            &obj(json!({
                "op": "drain_each_opponent",
                "amount": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            drain_x,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        recipient: RecipientRef::Controller,
                    },
                },
            }
        );
    }

    #[test]
    fn adjusted_announced_x_enforces_printed_x() {
        let rec_no_x = test_record(Some("{2}{B}"));
        let rec_with_x = test_record(Some("{X}{B}{B}"));
        let prog = test_program();
        let ctx_no_x = LoweringContext::new(&rec_no_x, &prog, 6);
        let ctx_with_x = LoweringContext::new(&rec_with_x, &prog, 6);
        let mut derivs = Vec::new();

        let instr = obj(json!({
            "op": "lose_life",
            "scope": "each_opponent",
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 2,
                "schema_version": 2
            }
        }));

        assert!(
            lower_lose_life_w9(&ctx_no_x, &instr, &[], &mut derivs, |_| false)
                .unwrap_err()
                .message
                .contains("{X}")
        );

        let lowered = lower_lose_life_w9(&ctx_with_x, &instr, &[], &mut derivs, |_| false).unwrap();
        assert!(matches!(
            lowered,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Adjusted { .. },
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                }
            }
        ));
    }

    #[test]
    #[ignore = "calls unextracted library_hand::draw::lower_draw_w9"]
    fn wave6_unrepresented_amount_kinds_and_scoped_life_gaps() {
        let rec = test_record(Some("{3}{B}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        for kind in [
            "third_quantity",
            "per_player_public_query_life_loss_amount",
            "source_entry_x_amount",
            "existing_named_counter_count",
        ] {
            let err_msg = lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "scope": "each_opponent",
                    "amount": {"kind": kind, "schema_version": 1}
                })),
                &[],
                &mut derivs,
             |_| false)
            .unwrap_err()
            .message;
            assert!(err_msg.contains(kind), "expected `{kind}` in `{err_msg}`");
        }

        let color_count_err = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$controller",
                "count": {
                    "kind": "scalar_effect_amount",
                    "origin": "cast_mana_color_count",
                    "coefficient": 1,
                    "schema_version": 6
                },
                "private": true
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(color_count_err.contains("cast_mana_color_count"));

        let public_life_err = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "scope": "all_active_players",
                "delta": 4,
                "public_life_gain_version": 1
            })),
            &[],
            &mut derivs,
         |_| false)
        .unwrap_err()
        .message;
        assert!(public_life_err.contains("all_active_players"));
    }

    #[test]
    fn lose_life_all_active_players_death_cloud_and_shepherd_of_rot() {
        let prog = test_program();
        let mut derivs = Vec::new();

        // Death Cloud: {X}{B}{B}{B}, all_active_players, cast_x_effect_amount
        let rec_dc = test_record(Some("{X}{B}{B}{B}"));
        let ctx_dc = LoweringContext::new(&rec_dc, &prog, 6);
        let dc = lower_lose_life_w9(
            &ctx_dc,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}
            })),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            dc,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        );

        // Shepherd of Rot: {1}{B}, all_active_players, public_query_effect_amount (Zombies on battlefield)
        let rec_sr = test_record(Some("{1}{B}"));
        let ctx_sr = LoweringContext::new(&rec_sr, &prog, 6);
        let sr = lower_lose_life_w9(
            &ctx_sr,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": {
                    "coefficient": 1,
                    "kind": "public_query_effect_amount",
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": ["zombie"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "all_zones"
                    },
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert!(matches!(
            sr,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::PublicQuery { .. },
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        ));
    }

    #[test]
    fn lose_life_target_controller_accept_and_reject() {
        let rec = test_record(Some("{1}{U}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let mut derivs = Vec::new();

        let stack_spell = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let stack_any = [TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: None,
        }];

        // Accept: Punish Ignorance / Undermine / Countersquall / Psychic Barrier
        for amount in [3i32, 2, 1] {
            let op = lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": amount
                })),
                &stack_spell,
                &mut derivs,
             |_| false)
            .unwrap();
            assert_eq!(
                op,
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(amount),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                }
            );
        }

        // Accept: Deny the Witch (public_query_effect_amount on StackSpellOrAbility)
        let deny = lower_lose_life_w9(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.current_controller.0",
                "amount": {
                    "coefficient": 1,
                    "kind": "public_query_effect_amount",
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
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
                            "types_all": ["creature"],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    },
                    "schema_version": 1
                }
            })),
            &stack_any,
            &mut derivs,
         |_| false)
        .unwrap();
        assert!(matches!(
            deny,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::PublicQuery { .. },
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        ));

        // Accept: target_controller_information (Bitter Downfall on Creature)
        let tci_instr = obj(json!({
            "op": "lose_life",
            "player": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 2
        }));
        let tci = lower_lose_life_w9(
            &ctx,
            &tci_instr,
            &[TargetRequirement::Creature],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            tci,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        );

        // Reject: schema v5
        assert!(
            lower_lose_life_w9(
                &ctx_v5,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": 3
                })),
                &stack_spell,
                &mut derivs,
             |_| false)
            .is_err()
        );

        // Reject: player / multi-type / empty / double targets
        for bad_targets in [
            vec![TargetRequirement::Player],
            vec![TargetRequirement::OpponentPlayer],
            vec![TargetRequirement::AnyTarget],
            vec![TargetRequirement::PermanentOrPlayer],
            vec![TargetRequirement::TargetController],
            vec![],
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
        ] {
            assert!(
                lower_lose_life_w9(
                    &ctx,
                    &obj(json!({
                        "op": "lose_life",
                        "player": "$target.current_controller.0",
                        "amount": 3
                    })),
                    &bad_targets,
                    &mut derivs,
                 |_| false)
                .is_err(),
                "expected reject for targets {bad_targets:?}"
            );
            assert!(
                lower_lose_life_w9(&ctx, &tci_instr, &bad_targets, &mut derivs, |_| false).is_err(),
                "expected tci reject for targets {bad_targets:?}"
            );
        }

        // Reject: extra top-level key
        assert!(
            lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": 3,
                    "extra": true
                })),
                &stack_spell,
                &mut derivs,
             |_| false)
            .is_err()
        );

        // Reject: extra key, wrong index, wrong schema_version in target_controller_information
        for bad_player in [
            json!({"index": 0, "kind": "target_controller_information", "schema_version": 1, "extra": 1}),
            json!({"index": 1, "kind": "target_controller_information", "schema_version": 1}),
            json!({"index": 0, "kind": "target_controller_information", "schema_version": 2}),
        ] {
            assert!(
                lower_lose_life_w9(
                    &ctx,
                    &obj(json!({"op": "lose_life", "player": bad_player, "amount": 2})),
                    &[TargetRequirement::Creature],
                    &mut derivs,
                 |_| false)
                .is_err()
            );
        }
    }

    #[test]
    fn lowers_target_creature_power_to_current_slot_zero() {
        use np_card_program::artifacts::quantity::PaidObjectCharacteristic;
        let rec = test_record(Some("{1}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut raw = json!({
            "op":"life","player":"$controller","delta":{
                "kind":"scalar_effect_amount","origin":"target_creature_power",
                "schema_version":16,"characteristic":"power","coefficient":1,
                "history_fact":null,"binding_id":null
            }
        });
        assert_eq!(
            lower_life_w9(&ctx, raw.as_object().unwrap(), &[TargetRequirement::Creature], &mut Vec::new(), |_| false).unwrap(),
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::Power,
                }),
                recipient: RecipientRef::Controller,
            }
        );
        for targets in [
            vec![], vec![TargetRequirement::Player], vec![TargetRequirement::AnyTarget],
            vec![TargetRequirement::Creature, TargetRequirement::Creature]
        ] {
            assert!(lower_life_w9(&ctx, raw.as_object().unwrap(), &targets, &mut Vec::new(), |_| false).is_err());
        }
        raw["delta"]["characteristic"] = json!("toughness");
        assert!(lower_life_w9(&ctx, raw.as_object().unwrap(), &[TargetRequirement::Creature], &mut Vec::new(), |_| false).is_err());
    }

    #[test]
    #[ignore = "calls unextracted library_hand::draw::lower_draw_w9"]
    fn target_characteristic_and_multi_target_controller_lose_life() {
        use np_card_program::artifacts::quantity::PaidObjectCharacteristic;

        let rec = test_record(Some("{1}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let mut derivs = Vec::new();

        let target_char = |characteristic: &str| {
            json!({
                "binding_id": null,
                "characteristic": characteristic,
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "target_characteristic",
                "schema_version": 1
            })
        };

        // Accept: life gain equal to target creature power / mana_value (Chastise / Divine Offering)
        let life_op = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$controller", "delta": target_char("power")})),
            &[TargetRequirement::Creature],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            life_op,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::Power,
                }),
                recipient: RecipientRef::Controller,
            }
        );

        // Accept: lose_life equal to target toughness (Vendetta / Devour in Shadow)
        let lose_op = lower_lose_life_w9(
            &ctx,
            &obj(json!({"op": "lose_life", "player": "$controller", "amount": target_char("toughness")})),
            &[TargetRequirement::Creature],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            lose_op,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                        slot: 0,
                        characteristic: PaidObjectCharacteristic::Toughness,
                    }),
                    losers: RecipientRef::Controller,
                    gain: CompanionGain::None,
                },
            }
        );

        // Accept: draw equal to target mana_value (Fateful Handoff)
        let draw_op = lower_draw_w9(
            &ctx,
            &obj(json!({"op": "draw", "player": "$controller", "count": target_char("mana_value"), "private": true})),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            draw_op,
            Operation::DrawAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0,
                    characteristic: PaidObjectCharacteristic::ManaValue,
                }),
            }
        );

        // Reject: schema v5, empty targets, or player target
        assert!(
            lower_life_w9(
                &ctx_v5,
                &obj(json!({"op": "life", "player": "$controller", "delta": target_char("power")})),
                &[TargetRequirement::Creature],
                &mut derivs,
             |_| false)
            .is_err()
        );
        assert!(
            lower_life_w9(
                &ctx,
                &obj(json!({"op": "life", "player": "$controller", "delta": target_char("power")})),
                &[],
                &mut derivs,
             |_| false)
            .unwrap_err()
            .message
            .contains("target_characteristic slot 0")
        );
        assert!(
            lower_lose_life_w9(
                &ctx,
                &obj(json!({"op": "lose_life", "player": "$controller", "amount": target_char("mana_value")})),
                &[TargetRequirement::Player],
                &mut derivs,
             |_| false)
            .unwrap_err()
            .message
            .contains("non-player target")
        );

        // Accept: controller lose_life with two parent target slots (Wicked Pact / Reckless Spite)
        let multi = lower_lose_life_w9(
            &ctx,
            &obj(json!({"op": "lose_life", "player": "$controller", "amount": 5})),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            multi,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(5),
                    losers: RecipientRef::Controller,
                    gain: CompanionGain::None,
                },
            }
        );
    }

    #[test]
    #[ignore = "calls unextracted library_hand::draw::lower_draw_w9"]
    fn committed_event_and_cast_mana_value_and_non_spell_announced_x() {
        use np_lowering_input::input::AbilityIR;

        let rec_x = test_record(Some("{X}{W}"));
        let prog = test_program();
        let mut derivs = Vec::new();

        let make_ability = |event: &str, active_zone: &str| AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            ..AbilityIR::default()
        };
        let committed_ev = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_event_amount",
            "binding_id": null,
            "characteristic": null,
            "coefficient": 1,
            "history_fact": null,
            "schema_version": 1
        });
        let committed_mv = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_cast_spell_mana_value",
            "binding_id": null,
            "characteristic": "mana_value",
            "coefficient": 1,
            "history_fact": null,
            "schema_version": 8
        });

        for event in [
            "damage.dealt.self",
            "damage.dealt",
            "damage.received",
            "combat.damage.received",
            "life.gained",
            "life.lost",
            "life.change",
        ] {
            let ab = make_ability(event, "battlefield");
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec_x, &prog, 6)
            };
            let life_op = lower_life_w9(
                &ctx,
                &obj(json!({"op": "life", "player": "$controller", "delta": committed_ev.clone()})),
                &[],
                &mut derivs,
             |_| false)
            .unwrap();
            assert_eq!(
                life_op,
                Operation::GainLifeAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                    recipient: RecipientRef::Controller,
                }
            );
            let draw_op = lower_draw_w9(
                &ctx,
                &obj(json!({"op": "draw", "player": "$controller", "count": committed_ev.clone(), "private": true})),
                &[],
                &mut derivs,
            )
            .unwrap();
            assert_eq!(
                draw_op,
                Operation::DrawAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                }
            );
            let lose_op = lower_lose_life_w9(
                &ctx,
                &obj(json!({"op": "lose_life", "player": "$target.0", "amount": committed_ev.clone()})),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs,
             |_| false)
            .unwrap();
            assert_eq!(
                lose_op,
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                        losers: RecipientRef::AnnouncedTarget { slot: 0 },
                        gain: CompanionGain::None,
                    },
                }
            );
            // Schema v5 fails closed.
            let ctx_v5 = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec_x, &prog, 5)
            };
            assert!(
                lower_life_w9(
                    &ctx_v5,
                    &obj(json!({"op": "life", "player": "$controller", "delta": committed_ev.clone()})),
                    &[],
                    &mut derivs,
                 |_| false)
                .is_err()
            );
        }

        // Reject committed_event_amount on non-admitted event or zone.
        for (event, zone) in [
            ("resolve", "stack"),
            ("activate", "battlefield"),
            ("damage.dealt.self", "graveyard"),
            ("spell.cast", "battlefield"),
        ] {
            let ab = make_ability(event, zone);
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec_x, &prog, 6)
            };
            assert!(
                lower_life_w9(
                    &ctx,
                    &obj(json!({"op": "life", "player": "$controller", "delta": committed_ev.clone()})),
                    &[],
                    &mut derivs,
                 |_| false)
                .is_err(),
                "expected reject for event={event} zone={zone}"
            );
        }

        // Accept committed_cast_spell_mana_value on V6 battlefield spell.cast only.
        let spell_cast_ab = make_ability("spell.cast", "battlefield");
        let ctx_sc = LoweringContext {
            current_ability: Some(&spell_cast_ab),
            ..LoweringContext::new(&rec_x, &prog, 6)
        };
        let kirin = lower_life_w9(
            &ctx_sc,
            &obj(json!({"op": "life", "player": "$controller", "delta": committed_mv.clone()})),
            &[],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            kirin,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
                recipient: RecipientRef::Controller,
            }
        );
        let ctx_sc_v5 = LoweringContext {
            current_ability: Some(&spell_cast_ab),
            ..LoweringContext::new(&rec_x, &prog, 5)
        };
        assert!(
            lower_life_w9(
                &ctx_sc_v5,
                &obj(json!({"op": "life", "player": "$controller", "delta": committed_mv.clone()})),
                &[],
                &mut derivs,
             |_| false)
            .is_err()
        );
        let dmg_ab = make_ability("damage.dealt.self", "battlefield");
        let ctx_dmg = LoweringContext {
            current_ability: Some(&dmg_ab),
            ..LoweringContext::new(&rec_x, &prog, 6)
        };
        assert!(
            lower_life_w9(
                &ctx_dmg,
                &obj(json!({"op": "life", "player": "$controller", "delta": committed_mv})),
                &[],
                &mut derivs,
             |_| false)
            .is_err()
        );

        // Keep non-spell AnnouncedX fail-closed even with {X} mana cost.
        let x_amount = json!({"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1});
        for (event, zone) in [("activate", "battlefield"), ("damage.dealt.self", "battlefield")] {
            let ab = make_ability(event, zone);
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec_x, &prog, 6)
            };
            assert!(
                lower_life_w9(
                    &ctx,
                    &obj(json!({"op": "life", "player": "$controller", "delta": x_amount.clone()})),
                    &[],
                    &mut derivs,
                 |_| false)
                .unwrap_err()
                .message
                .contains("resolving spell")
            );
        }
        let spell_ab = make_ability("resolve", "stack");
        let ctx_spell = LoweringContext {
            current_ability: Some(&spell_ab),
            ..LoweringContext::new(&rec_x, &prog, 6)
        };
        assert!(
            lower_life_w9(
                &ctx_spell,
                &obj(json!({"op": "life", "player": "$controller", "delta": x_amount})),
                &[],
                &mut derivs,
             |_| false)
            .is_ok()
        );
    }

    #[test]
    #[ignore = "calls unextracted library_hand::draw::lower_draw_w9"]
    fn event_object_characteristic_lowers_and_gates() {
        use np_card_program::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic};
        use np_lowering_input::input::AbilityIR;

        let rec = test_record(Some("{2}{W}"));
        let prog = test_program();
        let mut derivs = Vec::new();
        let make_ability = |event: &str, active_zone: &str| AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            ..AbilityIR::default()
        };
        let event_char = |ch: &str, binding: Option<&str>| {
            json!({
                "kind": "scalar_effect_amount",
                "origin": "event_object_characteristic",
                "schema_version": 1,
                "characteristic": ch,
                "coefficient": 1,
                "binding_id": binding,
                "history_fact": null
            })
        };

        for event in ["creature.dies", "creature.enter", "permanent.enter"] {
            let ab = make_ability(event, "battlefield");
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec, &prog, 6)
            };
            let life_op = lower_life_w9(
                &ctx,
                &obj(json!({"op": "life", "player": "$controller", "delta": event_char("toughness", None)})),
                &[],
                &mut derivs,
             |_| false)
            .unwrap();
            assert_eq!(
                life_op,
                Operation::GainLifeAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Toughness,
                        read: ObjectRead::CurrentOrDeparture,
                    }),
                    recipient: RecipientRef::Controller,
                }
            );
        }

        // Dying Wish (lose_life target player) & Fruit of the First Tree (draw)
        let dies_ab = make_ability("creature.dies", "battlefield");
        let dies_ctx = LoweringContext {
            current_ability: Some(&dies_ab),
            ..LoweringContext::new(&rec, &prog, 6)
        };
        let lose_op = lower_lose_life_w9(
            &dies_ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.0",
                "amount": event_char("power", Some("front:front:n2:scalar:x:b88da0500fec08ad954f9b19"))
            })),
            &[TargetRequirement::Player],
            &mut derivs,
         |_| false)
        .unwrap();
        assert_eq!(
            lose_op,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    }),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        );

        let draw_op = lower_draw_w9(
            &dies_ctx,
            &obj(json!({
                "op": "draw",
                "player": "$controller",
                "count": event_char("toughness", Some("front:front:n2:scalar:x:a0c6737de0b6368d037ac420")),
                "private": true
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            draw_op,
            Operation::DrawAmount {
                amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Toughness,
                    read: ObjectRead::CurrentOrDeparture,
                }),
            }
        );

        // Reject: schema v5 and non-event-object trigger
        let v5_ctx = LoweringContext {
            current_ability: Some(&dies_ab),
            ..LoweringContext::new(&rec, &prog, 5)
        };
        assert!(
            lower_life_w9(
                &v5_ctx,
                &obj(json!({"op": "life", "player": "$controller", "delta": event_char("toughness", None)})),
                &[],
                &mut derivs,
             |_| false)
            .is_err()
        );
        let life_ab = make_ability("life.gained", "battlefield");
        let life_ctx = LoweringContext {
            current_ability: Some(&life_ab),
            ..LoweringContext::new(&rec, &prog, 6)
        };
        assert!(
            lower_life_w9(
                &life_ctx,
                &obj(json!({"op": "life", "player": "$controller", "delta": event_char("toughness", None)})),
                &[],
                &mut derivs,
             |_| false)
            .is_err()
        );
    }

    #[test]
    fn lose_life_occurrence_controller_information_v6() {
        let rec = test_record(Some("{1}{B}"));
        let prog = test_program();
        let mut derivs = Vec::new();
        let make_ability = |event: &str, active_zone: &str| AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            ..AbilityIR::default()
        };
        let instr = obj(json!({
            "op": "lose_life",
            "player": { "kind": "occurrence_controller_information", "schema_version": 1 },
            "amount": 2
        }));

        for event in [
            "permanent.tap",
            "creature.attacks",
            "creature.blocks",
            "creature.becomes_blocked_by",
        ] {
            let ab = make_ability(event, "battlefield");
            let ctx = LoweringContext {
                current_ability: Some(&ab),
                ..LoweringContext::new(&rec, &prog, 6)
            };
            assert_eq!(
                lower_lose_life_w9(&ctx, &instr, &[], &mut derivs, |_| false).unwrap(),
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(2),
                        losers: RecipientRef::OccurrenceController,
                        gain: CompanionGain::None,
                    },
                },
                "event {event} should lower occurrence_controller_information"
            );
        }

        // Reject: schema v5, targets present, wrong event/zone, extra key, wrong schema_version.
        let tap_ab = make_ability("permanent.tap", "battlefield");
        let v5_ctx = LoweringContext {
            current_ability: Some(&tap_ab),
            ..LoweringContext::new(&rec, &prog, 5)
        };
        assert!(lower_lose_life_w9(&v5_ctx, &instr, &[], &mut derivs, |_| false).is_err());

        let v6_tap = LoweringContext {
            current_ability: Some(&tap_ab),
            ..LoweringContext::new(&rec, &prog, 6)
        };
        assert!(
            lower_lose_life_w9(&v6_tap, &instr, &[TargetRequirement::Creature], &mut derivs, |_| false)
                .is_err()
        );
        for bad_player in [
            json!({ "kind": "occurrence_controller_information", "schema_version": 2 }),
            json!({ "kind": "occurrence_controller_information", "schema_version": 1, "index": 0 }),
        ] {
            assert!(
                lower_lose_life_w9(
                    &v6_tap,
                    &obj(json!({ "op": "lose_life", "player": bad_player, "amount": 2 })),
                    &[],
                    &mut derivs,
                 |_| false)
                .is_err()
            );
        }
        let step_ab = make_ability("step.begin", "battlefield");
        let step_ctx = LoweringContext {
            current_ability: Some(&step_ab),
            ..LoweringContext::new(&rec, &prog, 6)
        };
        assert!(lower_lose_life_w9(&step_ctx, &instr, &[], &mut derivs, |_| false).is_err());
        let gy_ab = make_ability("permanent.tap", "graveyard");
        let gy_ctx = LoweringContext {
            current_ability: Some(&gy_ab),
            ..LoweringContext::new(&rec, &prog, 6)
        };
        assert!(lower_lose_life_w9(&gy_ctx, &instr, &[], &mut derivs, |_| false).is_err());
    }
}
