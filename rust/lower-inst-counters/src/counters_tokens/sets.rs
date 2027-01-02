//! Lowering for counter placement opcodes: `place_counters_on_set`,
//! `place_player_counters`, `place_counter_batch`, `place_counters_on_targets`,
//! and `place_counters_on_targets_with_group`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::{
    TargetCount, TargetGroup, TargetRequirement,
};
use np_card_program::artifacts::instruction::{
    CounterKind, MultiTargetCounterAmount, Operation, RecipientRef, SupportSourceContext,
};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::{CardType, TokenDefinition};
use np_game_types::counter::PlayerCounterName;
use np_game_types::object::Zone;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, require_v6, str_field,
};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{lower_amount, lower_counter_kind};
use np_lower_targets::targets::is_permanent_target_list;

use super::support::{
    SOURCE_COUNTER_EVENTS, as_positive_u32, is_admitted_batch_target_event,
    is_permanent_target_req, req_field, req_str, require_ability, require_exact_keys,
};

pub fn has_counter_power_tax(ability: &np_lowering_input::input::AbilityIR) -> bool {
    use serde_json::json;
    let schema = json!({"groups":[
        {"categories":["permanent"],"controller_relation":"you","id":"clause_0","min":1,"max":1,
         "types_any":["creature"],"zones":["battlefield"]},
        {"categories":["spell"],"id":"clause_1","min":0,"max":1,"zones":["stack"]}
    ]});
    let counters = json!({
        "op":"place_counters","source":"$source","card":"$target_group.clause_0.0","counter":"+1/+1",
        "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1},
        "counter_power_tax_original_step":1
    });
    ability.event == "resolve" && ability.active_zone == "stack" && ability.modes.is_empty()
        && ability.target_schema.as_ref() == Some(&schema)
        && matches!(ability.effects.as_slice(), [first, second] if first == &counters
            && second.get("op").and_then(Value::as_str) == Some("counter_unless_pay")
            && second.get("stack").and_then(Value::as_str) == Some("$target_group.clause_1.0")
            && second.get("player").and_then(Value::as_str) == Some("$target_group.clause_1.current_controller.0"))
        && ["stack.counter.toll_after_announced_creature_counters", "target.revalidate_resolution",
             "quantity_expression.declared_effect_amount"].into_iter().all(|capability| ability.has_capability(capability))
}

pub fn lower_counter_power_tax(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], groups: &[TargetGroup],
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::BoundAmountRef;
    let ability = require_ability(ctx)?;
    let slot = ctx.current_instruction_index.ok_or_else(|| err("missing counter tax clause index"))?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || groups != TargetGroup::creature_and_optional_counter_spell()
        || !has_counter_power_tax(ability) || ability.effects.get(slot) != Some(effect)
    {
        return Err(err("counter power tax requires its exact creature and optional spell roles"));
    }
    match slot {
        0 => Ok(Operation::AddCountersAmount {
            target: 0, kind: CounterKind::PlusOnePlusOne, amount: np_card_program::artifacts::quantity::AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        }),
        1 => {
            let mut normalized = effect.as_object().cloned().ok_or_else(|| err("missing counter tax body"))?;
            normalized.insert("stack".into(), Value::String("$target.0".into()));
            normalized.insert("player".into(), Value::String("$target.current_controller.0".into()));
            let payable = (hooks.lower_counter_unless_pay_dynamic_cost)(
                ctx.schema_version, &normalized,
            )?;
            let Operation::CounterUnlessPaidAmount { amount, result: None, .. } = payable else {
                return Err(err("counter power tax requires an independent amount"));
            };
            Ok(Operation::CounterUnlessPaidAmount { target: 1, amount, result: None })
        }
        _ => Err(err("unexpected counter power tax clause")),
    }
}

/// Migrate the exact legacy scaled-placement clause into the typed creature roles.
pub fn has_three_scaled_creature_roles(ctx: &LoweringContext<'_>, ability: &np_lowering_input::input::AbilityIR) -> bool {
    const CLAUSE: &str = "Put a +1/+1 counter on target creature, two +1/+1 counters on another target creature, and three +1/+1 counters on a third target creature.";
    ctx.schema_version >= 6 && (ability.event.as_str(), ability.active_zone.as_str()) == ("resolve", "stack")
        && ability.target_schema.is_none() && ability.modes.is_empty() && !ability.requires_arbiter
        && ability.has_capability("spell.incremental_growth.three_distinct_creatures_scaled_plus_counters")
        && ctx.face.is_some_and(|face| face.oracle_text.lines().any(|line| line == CLAUSE))
        && ability.effects == [serde_json::json!({"op":"scaled_counters_incremental_growth","player":"$controller"})]
}

pub fn lower_three_scaled_creature_roles(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    if ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || !targets.is_empty()
        || groups != TargetGroup::three_distinct_creature_roles()
        || !ctx.current_ability.is_some_and(|ability|
            has_three_scaled_creature_roles(ctx, ability) && ability.effects.first() == Some(effect))
    {
        return Err(err("scaled counter placement needs three distinct and ordered creature targets"));
    }
    Ok(Operation::PlaceScaledCountersOnThreeCreatures)
}

/// Keep mandatory spell/player slots separate from optional creature clauses.
pub fn counter_clause_groups(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    use serde_json::json;
    let ability = require_ability(ctx)?;
    require_v6(ctx, "counter clauses")?;
    if !np_lowering_input::context::is_spell_source(ctx) || ability.target_schema.as_ref() != Some(schema) {
        return Err(err("counter clauses require the resolving spell declaration"));
    }
    let mut groups = np_lower_targets::targets::lower_target_groups(ctx, schema)?;
    let [first, second] = groups.as_mut_slice() else {
        return Err(err("counter clauses require exactly two groups"));
    };
    let raw = schema.get("groups").and_then(Value::as_array).ok_or_else(|| err("missing counter clauses"))?;
    if raw[0].get("id").and_then(Value::as_str) != Some("clause_0")
        || raw[1].get("id").and_then(Value::as_str) != Some("clause_1")
        || schema.as_object().is_none_or(|obj| obj.len() != 1)
        || first.division.is_some() || first.division_spec.is_some()
        || second.division.is_some() || second.division_spec.is_some()
    {
        return Err(err("expected two undivided ordered counter clauses"));
    }
    let player_draw = json!({"op":"draw","count":2,"player":"$target_group.clause_0.0","private":true});
    let player_loss = json!({"op":"lose_life","amount":2,"player":"$target_group.clause_0.0"});
    let one_counter = json!({
        "op":"place_counters_on_targets","cards":"$target_group.clause_1","maximum_targets":1,
        "counter":"+1/+1","source":"$source","amount":1
    });
    let player_group = json!({
        "categories":["player"],"zones":["player"],"player_relation":"any","id":"clause_0",
        "min":1,"max":1
    });
    let creature_group = json!({
        "categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],"id":"clause_1",
        "min":0,"max":1
    });
    let mut controlled = creature_group.clone();
    controlled["controller_relation"] = json!("you");
    let draws_to_player = raw[0] == player_group
        && ability.has_capability("zone.draw.library_to_hand")
        && ability.has_capability("target.revalidate_resolution")
        && ability.has_capability("counter.producer.fixed_permanent_target_set_effect");
    match ability.effects.as_slice() {
        [draw, counters] if draws_to_player && draw == &player_draw && counters == &one_counter
            && raw[1] == controlled =>
        {
            first.count = TargetCount::Fixed(1);
        }
        [draw, loss, counters] if draws_to_player && draw == &player_draw
            && loss == &player_loss && counters == &one_counter && raw[1] == creature_group
            && ability.has_capability("life.change.effect")
            && ability.has_capability("resolution.effect.fixed_target_player_sequence") =>
        {
            first.count = TargetCount::Fixed(1);
        }
        [lead, counters] if counters.get("cards").and_then(Value::as_str) == Some("$target_group.clause_1")
            && first.count == (TargetCount::Range { minimum: 1, maximum: 1 })
            && second.count == (TargetCount::Range { minimum: 0, maximum: 1 })
            && second.requirement.is_battlefield_object()
            && raw[1].get("support_source_context").is_none()
            && ((lead == &json!({"op":"counter_stack_target","stack":"$target_group.clause_0.0"})
                && matches!(first.requirement, TargetRequirement::StackSpell { exclude_self: true, .. }))
                || (lead.get("op").and_then(Value::as_str) == Some("fixed_hand_inspection")
                    && lead.get("target").and_then(Value::as_str) == Some("$target_group.clause_0.0")
                    && first.requirement == TargetRequirement::OpponentPlayer)) => {
            // The leading group always binds exactly slot zero.
            first.count = TargetCount::Fixed(1);
        }
        [support, control, untap, haste] if first.count == (TargetCount::Range { minimum: 0, maximum: 2 })
            && second.count == (TargetCount::Range { minimum: 1, maximum: 1 })
            && raw[0].get("support_source_context").and_then(Value::as_str) == Some("spell")
            && support.get("cards").and_then(Value::as_str) == Some("$target_group.clause_0")
            && control == &json!({"op":"gain_control","card":"$target_group.clause_1.0",
                "controller":"$controller","duration":"until_end_of_turn","source":"$source"})
            && untap == &json!({"op":"untap","card":"$target_group.clause_1.0"})
            && haste == &json!({"op":"grant_keyword_until_end_of_turn",
                "card":"$target_group.clause_1.0","keyword":"Haste"}) => {
            second.count = TargetCount::Fixed(1);
        }
        _ => return Err(err("unsupported counter clause order or cardinality")),
    }
    Ok(groups)
}

pub fn lower_counter_clause(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::CreatureClauseAction;
    let ab = require_ability(ctx)?;
    let schema = ab.target_schema.as_ref().ok_or_else(|| err("missing grouped counter targets"))?;
    if !targets.is_empty() || groups != counter_clause_groups(ctx, schema)?.as_slice()
        || !ab.effects.contains(effect)
    {
        return Err(err("counter clause differs from its declaration"));
    }
    let map = effect.as_object().ok_or_else(|| err("invalid counter clause"))?;
    let (group, action) = match req_str(map, "op")? {
        "place_counters_on_targets" => {
            require_exact_keys(map, &["op", "source", "cards", "amount", "counter", "maximum_targets"])?;
            let amount = as_positive_u32(&map["amount"]).ok_or_else(|| err("invalid clause amount"))?;
            let group = match (str_field(map, "cards"), as_u16(&map["maximum_targets"]), amount) {
                (Some("$target_group.clause_0"), Some(2), 1) => 0,
                (Some("$target_group.clause_1"), Some(1), 1 | 2) => 1,
                _ => return Err(err("invalid grouped counter amount or capacity")),
            };
            if str_field(map, "counter") != Some("+1/+1") || str_field(map, "source") != Some("$source") {
                return Err(err("unsupported grouped counter kind or source"));
            }
            (group, CreatureClauseAction::PlacePlusOneCounters { amount })
        }
        "gain_control" => (1, CreatureClauseAction::GainControlUntilEndOfTurn),
        "untap" => (1, CreatureClauseAction::Untap),
        "grant_keyword_until_end_of_turn" => (1, CreatureClauseAction::HasteUntilEndOfTurn),
        "draw" => return Ok(Operation::DrawFor {
            amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 },
        }),
        "lose_life" => return Ok(Operation::LifeBatch {
            batch: np_card_program::artifacts::recipient::LifeBatch {
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: np_card_program::artifacts::recipient::CompanionGain::None,
                amount: np_card_program::artifacts::quantity::AmountExpr::Fixed(2),
            },
        }),
        "counter_stack_target" | "fixed_hand_inspection" => {
            return (hooks.lower_instruction_with_derivatives)(
                ctx, effect, std::slice::from_ref(&groups[0].requirement), derivatives,
            );
        }
        _ => return Err(err("unsupported grouped counter companion")),
    };
    Ok(Operation::ApplyCreatureClause { group, action })
}

/// Lower CR 702.54a `offer_graft_counter_movement` into
/// [`Operation::OfferGraftCounterMovement`].
///
/// Strictly validates the closed identity-pinned graft trigger envelope emitted
/// by `graft-fixed-counter-movement-v1` (untargeted `triggered` ability on
/// `permanent.enter` or `creature.enter`, schema v6+).
pub fn lower_offer_graft_counter_movement(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "offer_graft_counter_movement";
    const EXACT_KEYS: &[&str] = &[
        "from_identity",
        "from_ref",
        "op",
        "player",
        "to_identity",
        "to_ref",
    ];
    require_v6(ctx, OP)?;
    let ability = require_ability(ctx)?;
    if !matches!(ability.event.as_str(), "permanent.enter" | "creature.enter") {
        return Err(err(format!(
            "{OP} requires `permanent.enter` or `creature.enter` trigger event, got `{}`",
            ability.event
        )));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "{OP} is untargeted and requires 0 targets, got {}",
            targets.len()
        )));
    }
    require_exact_keys(map, EXACT_KEYS)?;
    if req_str(map, "op")? != OP {
        return Err(err(format!("{OP} requires `op: \"{OP}\"`")));
    }
    if req_str(map, "player")? != "$controller" {
        return Err(err(format!("{OP} requires `player: \"$controller\"`")));
    }
    if req_str(map, "from_ref")? != "$source" {
        return Err(err(format!("{OP} requires `from_ref: \"$source\"`")));
    }
    if req_str(map, "from_identity")? != "$context.source_logical_object_id" {
        return Err(err(format!(
            "{OP} requires `from_identity: \"$context.source_logical_object_id\"`"
        )));
    }
    if req_str(map, "to_ref")? != "$context.card" {
        return Err(err(format!("{OP} requires `to_ref: \"$context.card\"`")));
    }
    if req_str(map, "to_identity")? != "$context.graft_recipient_identity" {
        return Err(err(format!(
            "{OP} requires `to_identity: \"$context.graft_recipient_identity\"`"
        )));
    }
    Ok(Operation::OfferGraftCounterMovement)
}

/// Lower `place_counters_on_set` into [`Operation::PlaceCountersOnSet`].
///
/// Target-player sets bind the controller at resolution. Fixed controller
/// relations retain the ordinary untargeted operation.
///
/// - `paired_other_planeswalker_loyalty_version` (4/4 nodes):
///   lowers faithfully to `Operation::Sequence` of two `Operation::PlaceCountersOnSet`
///   (`version == 1` => "each other planeswalker", `exclude_source: true`;
///   `version == 2` => "each planeswalker", `exclude_source: false`).
/// - `declared_attack_counter_members` (1 node),
///   `source_death_named_counters` (1 node),
///   `source_and_controlled_subtype_counter_version` (1 node):
///   require dedicated `Operation` variants or paired sequence lowering.
/// - Unrepresented counter names (`rejection`, `slime`, `hone`, `fuse`, `impostor`):
///   add matching `CounterKind` variants.
pub fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counters_on_set")?;
    let _ = require_ability(ctx)?;

    if map.contains_key("declared_attack_counter_members") {
        return super::event_player_counters::lower_qualified_attacker_counters(ctx, map, targets);
    }

    // Diagnose known specialized extensions before exact-key check for actionable errors.
    for (field, needed) in [
        (
            "declared_attack_counter_members",
            "declared-attack-group counter placement variant on Operation",
        ),
        (
            "source_death_named_counters",
            "source-death LKI power + same-name creature set counter operation",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counters_on_set field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    let has_paired_pw = map.contains_key("paired_other_planeswalker_loyalty_version");
    let has_source_and_subtype = map.contains_key("source_and_controlled_subtype_counter_version");
    if has_paired_pw && has_source_and_subtype {
        return Err(err(
            "place_counters_on_set cannot combine `paired_other_planeswalker_loyalty_version` and `source_and_controlled_subtype_counter_version`",
        ));
    }

    let paired_pw_version = if let Some(val) = map.get("paired_other_planeswalker_loyalty_version")
    {
        let ver = as_u16(val).ok_or_else(|| {
            err("place_counters_on_set `paired_other_planeswalker_loyalty_version` must be 1 or 2")
        })?;
        if !matches!(ver, 1 | 2) {
            return Err(err(format!(
                "place_counters_on_set `paired_other_planeswalker_loyalty_version` {ver} is unsupported (expected 1 or 2)"
            )));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "set",
                "counter",
                "amount",
                "paired_other_planeswalker_loyalty_version",
            ],
        )?;
        Some(ver)
    } else if let Some(val) = map.get("source_and_controlled_subtype_counter_version") {
        if as_u16(val) != Some(1) {
            return Err(err(
                "place_counters_on_set `source_and_controlled_subtype_counter_version` must be 1",
            ));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "set",
                "counter",
                "amount",
                "source_and_controlled_subtype_counter_version",
            ],
        )?;
        None
    } else {
        require_exact_keys(map, &["op", "source", "set", "counter", "amount"])?;
        None
    };
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_set requires `$source` binding"));
    }

    let amount_val = req_field(map, "amount")?;
    if amount_val.is_object() {
        let kind = amount_val
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(err(format!(
            "place_counters_on_set dynamic amount `{kind}` is unrepresented; \
             minimal artifact addition: change `Operation::PlaceCountersOnSet::count` from `u32` to `AmountExpr`"
        )));
    }
    let count = as_positive_u32(amount_val)
        .ok_or_else(|| err("place_counters_on_set `amount` must be a positive integer"))?;

    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("place_counters_on_set `set` must be an object"))?;

    if set.contains_key("kind") && !set.contains_key("query") {
        let set_kind = set
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(err(format!(
            "place_counters_on_set symbolic set `{set_kind}` is unrepresented on `ObjectPredicate`"
        )));
    }

    require_exact_keys(
        set,
        &[
            "controller_relation",
            "exclude_source",
            "query",
            "target_controller",
        ],
    )?;
    let target_player = if req_str(set, "controller_relation")? == "target_player" {
        if has_paired_pw || has_source_and_subtype {
            return Err(err("target-player sets cannot combine counter placement extensions"));
        }
        let raw = req_str(set, "target_controller")?;
        let slot = match raw {
            "$target.0" if targets.len() == 1 => 0,
            "$target_group.clause_0.0" | "$target_group.clause_1.0" if targets.len() == 2 => {
                (hooks.parse_target_group_slot_ref)(
                    raw, require_ability(ctx)?, targets,
                )
                .ok_or_else(|| err("target controller must name a fixed player clause"))?
            }
            _ => return Err(err("unsupported place_counters_on_set target controller")),
        };
        if !matches!(
            targets.get(usize::from(slot)),
            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        ) {
            return Err(err("place_counters_on_set requires a player target"));
        }
        Some(slot)
    } else {
        if !set["target_controller"].is_null() {
            return Err(err("only target_player sets accept a target controller"));
        }
        None
    };

    let controller = match req_str(set, "controller_relation")? {
        "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        "target_player" => ControllerRelation::Any,
        other => {
            return Err(err(format!(
                "place_counters_on_set has unsupported controller_relation `{other}`"
            )));
        }
    };

    let exclude_source = set
        .get("exclude_source")
        .and_then(Value::as_bool)
        .ok_or_else(|| err("place_counters_on_set `set.exclude_source` must be a boolean"))?;

    let predicate = lower_object_predicate_ext(
        req_field(set, "query")?,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        false,
    )?;

    if let Some(target) = target_player {
        return Ok(Operation::PlaceCountersOnTargetPlayerSet {
            target,
            predicate,
            kind,
            count,
        });
    }

    let primary = Operation::PlaceCountersOnSet {
        predicate,
        kind,
        count,
    };
    if let Some(ver) = paired_pw_version {
        let pw_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Planeswalker],
            exclude_source: ver == 1,
            ..ObjectPredicate::default()
        };
        Ok(Operation::Sequence {
            body: vec![
                primary,
                Operation::PlaceCountersOnSet {
                    predicate: pw_predicate,
                    kind: CounterKind::Loyalty,
                    count,
                },
            ],
        })
    } else if has_source_and_subtype {
        if controller != ControllerRelation::ContextController {
            return Err(err(
                "place_counters_on_set `source_and_controlled_subtype_counter_version` requires controller_relation `actor`",
            ));
        }
        Ok(Operation::Sequence {
            body: vec![Operation::AddSourceCounters { kind, count }, primary],
        })
    } else {
        Ok(primary)
    }
}

pub fn is_typed_group_counter_effect(effects: &[Value]) -> bool {
    effects == [serde_json::json!({
        "op":"put_counters_on_grouped_targets", "etb_grouped_target_counters_version":1,
        "groups":[
            {"amount":1,"counter_name":"+1/+1","group_id":"creatures","target_type":"creature"},
            {"amount":1,"counter_name":"charge","group_id":"artifacts","target_type":"artifact"},
        ]
    })]
}

/// The source says "target creatures" and "target artifacts" as two clauses.
/// Local distinctness is enforced by group decoding. An artifact creature can
/// be chosen in both clauses and gets both kinds in the same counter batch.
pub fn lower_typed_counter_target_groups(
    ctx: &LoweringContext<'_>, raw: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    let ability = require_ability(ctx)?;
    let count = serde_json::json!({"parameter":"any_number", "schema_version":2, "selection":"up_to"});
    let expected = serde_json::json!({"globally_distinct":false,"groups":[
        {"categories":["permanent"],"count_parameter":count,"distinct":true,"id":"creatures",
            "types_any":["creature"],"zones":["battlefield"]},
        {"categories":["permanent"],"count_parameter":count,"distinct":true,"id":"artifacts",
            "types_any":["artifact"],"zones":["battlefield"]}
    ]});
    if ctx.schema_version < 6 || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || !is_typed_group_counter_effect(&ability.effects)
        || raw != &expected
    {
        return Err(err("grouped counters require independently counted creature and artifact entry clauses"));
    }
    // Current general lowering interprets its distinct flag across clauses.
    // This exact envelope distinguishes local distinctness from global.
    let mut native = expected;
    for group in native["groups"].as_array_mut().unwrap() {
        group.as_object_mut().unwrap().remove("distinct");
    }
    np_lower_targets::targets::lower_target_groups(ctx, &native)
}

pub fn lower_typed_counter_groups(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement], groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let raw = ability.target_schema.as_ref().ok_or_else(|| err("grouped counters lack a target schema"))?;
    if !targets.is_empty() || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !is_typed_group_counter_effect(std::slice::from_ref(effect))
        || lower_typed_counter_target_groups(ctx, raw)?.as_slice() != groups
    {
        return Err(err("grouped counters changed a typed clause binding"));
    }
    Ok(Operation::PlaceCounterKindsOnAnnouncedGroups {
        kinds: [CounterKind::PlusOnePlusOne, CounterKind::Charge],
    })
}

/// One shared announced opponent-creature group for both ordered entry effects.
pub fn entry_tap_then_stun_max(effects: &[Value]) -> Option<u16> {
    let [tap, counters] = effects else { return None };
    let count = tap["maximum_targets"].as_u64()?;
    if count != 3 || tap != &serde_json::json!({"op":"tap_targets","cards":"$targets","maximum_targets":3})
        || counters != &serde_json::json!({
            "op":"place_counters_on_targets", "source":"$source", "cards":"$targets",
            "counter":"stun", "amount":1, "maximum_targets":3, "schema_version":2
        })
    {
        return None;
    }
    Some(3)
}

pub fn lower_entry_tap_then_stun(
    ctx: &LoweringContext<'_>, effect: &Value, group: &TargetGroup,
) -> LoweringResult<Option<Operation>> {
    let Some(ability) = ctx.current_ability else { return Ok(None) };
    let Some(max) = entry_tap_then_stun_max(&ability.effects) else { return Ok(None) };
    if ctx.schema_version < 6 || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || ctx.current_instruction_index != Some(0) || ability.effects.first() != Some(effect)
        || !group.count.is_up_to() || group.count.fixed_maximum() != Some(max) || group.id.0 != 0
        || group.division.is_some() || group.division_spec.is_some()
        || !matches!(&group.requirement, TargetRequirement::Object { predicate }
            if predicate.zones == [Zone::Battlefield] && predicate.controller == ControllerRelation::Opponent
                && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]))
    {
        return Err(err("entry tap and stun requires the same opponent creature group"));
    }
    Ok(Some(Operation::SetAnnouncedTargetsTapped { tapped: true }))
}

/// Read the amount at resolution, after priority and the announced target check.
pub(crate) fn try_lower_resolution_counter_quantity(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use np_card_program::artifacts::object_predicate::ControllerRelation;
    let power = map.contains_key("source_power_self_counters");
    let experience = map.contains_key("controller_experience_target_counter_quantity");
    if !power && !experience { return Ok(None); }
    let Some(ability) = ctx.current_ability else {
        return Err(err("resolution counter quantity requires a resolving ability"));
    };
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || ability.effects.len() != 1 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
    {
        return Err(err("resolution counter quantity requires one battlefield root"));
    }
    let body = if power {
        let expected = serde_json::json!({
            "op": "place_counters", "source": "$source", "card": "$source.zone_object",
            "counter": "+1/+1", "source_power_self_counters": 1,
            "amount": {"kind":"scalar_effect_amount", "schema_version":1, "origin":"source_characteristic",
                "characteristic":"power", "coefficient":1, "binding_id":null, "history_fact":null}
        });
        if Some(map) != expected.as_object() || !targets.is_empty() || ability.event != "activate" {
            return Err(err("source-power counters require the unchanged activating object"));
        }
        Operation::AddSourceCountersAmount {
            kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::Current },
        }
    } else {
        let expected = serde_json::json!({
            "op": "place_counters", "source": "$source", "card": "$target.0",
            "counter": "+1/+1", "controller_experience_target_counter_quantity": 1, "amount": 1
        });
        let own_other = matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [Zone::Battlefield] && predicate.exclude_source
            && predicate.controller == ControllerRelation::ContextController
            && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]));
        if Some(map) != expected.as_object() || !own_other || ability.event != "step.begin" {
            return Err(err("experience counters require another creature controlled by the trigger controller"));
        }
        Operation::AddCountersAmount {
            target: 0, kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerExperienceCounters,
                    predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
        }
    };
    body.validate().map_err(|error| err(error.detail))?;
    Ok(Some(body))
}

/// Lower `place_player_counters` into [`Operation::PlacePlayerCounters`].
///
/// Supports fixed positive integer `amount`, `source == "$source"`, player counter
/// kinds matching `PlayerCounterName` constructors (`poison`, `energy`, `experience`,
/// `rad`, `ticket`, `acorn`, `velocity`), optional `rad_producer_version: 1` when
/// `counter == "rad"`, and `subjects` in `{"controller", "each-opponent",
/// "each-player", "target"}` (where `"target"` binds `$target.0` to a single
/// `TargetRequirement::Player` or `TargetRequirement::OpponentPlayer`).
///
/// Fails closed with exact minimal artifact additions needed:
/// - `faction_result` (1 node, Struggle for Project Purity):
///   add faction-designation attack rad operation.
/// - `controlled_deathtouch_combat_poison_version` (1 node, Fynn):
///   add controlled-deathtouch combat damage trigger event/recipient binding.
/// - `source_death_power_rad` (1 node, Feral Ghoul):
///   add LKI death-power `AmountExpr` + widen `PlacePlayerCounters::amount`.
/// - `zero_is_noop` (4 nodes) / dynamic `amount` objects (10 nodes):
///   widen `Operation::PlacePlayerCounters::amount` from `u32` to `AmountExpr`
///   and allow zero-valued dynamic evaluation as a no-op.
/// - `$context.*` / `target_controller_information` / `occurrence_controller_information`
///   (14 nodes): add matching event-context `RecipientRef` variants.
pub(crate) fn lower_place_player_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_player_counters")?;
    let _ = require_ability(ctx)?;
    if let Some(operation) = super::event_player_counters::lower(ctx, map, targets)? {
        return Ok(operation);
    }

    for (field, needed) in [
        (
            "faction_result",
            "faction-designation attack rad operation/variant",
        ),
        (
            "controlled_deathtouch_combat_poison_version",
            "controlled-deathtouch combat poison trigger/recipient variant",
        ),
        (
            "source_death_power_rad",
            "source-death LKI power `AmountExpr` on `Operation::PlacePlayerCounters`",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_player_counters field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    let has_zero_is_noop = match map.get("zero_is_noop") {
        None => false,
        Some(Value::Bool(true)) => true,
        Some(_) => {
            return Err(err(
                "place_player_counters `zero_is_noop` must be `true` when present",
            ));
        }
    };

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_player_counters requires `$source` binding"));
    }

    let counter = match req_str(map, "counter")? {
        "poison" => PlayerCounterName::poison(),
        "energy" => PlayerCounterName::energy(),
        "experience" => PlayerCounterName::experience(),
        "rad" => PlayerCounterName::rad(),
        "ticket" => PlayerCounterName::ticket(),
        "acorn" => PlayerCounterName::acorn(),
        "velocity" => PlayerCounterName::velocity(),
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported counter `{other}`"
            )));
        }
    };

    let has_rad_version = map.contains_key("rad_producer_version");
    if has_rad_version {
        if counter.as_str() != "rad" {
            return Err(err(
                "place_player_counters `rad_producer_version` is only valid for `rad` counters",
            ));
        }
        if as_u16(&map["rad_producer_version"]) != Some(1) {
            return Err(err(
                "place_player_counters `rad_producer_version` must be 1",
            ));
        }
    }

    let amount_val = req_field(map, "amount")?;
    if has_zero_is_noop && !amount_val.is_object() {
        return Err(err(
            "place_player_counters `zero_is_noop` is only valid with dynamic `AmountExpr` objects",
        ));
    }
    let dynamic_amount = if amount_val.is_object() {
        let lowered = lower_amount(amount_val, ctx.schema_version)?;
        lowered
            .validate()
            .map_err(|e| err(format!("invalid place_player_counters `amount`: {e}")))?;
        let is_spell = ctx
            .current_ability
            .is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack");
        if !is_spell && np_lower_queries::quantities::counter_amount::contains_announced_x(&lowered) {
            return Err(err(
                "place_player_counters `AnnouncedX` amount is only permitted on resolving spells",
            ));
        }
        Some(lowered)
    } else {
        None
    };
    let fixed_amount = if dynamic_amount.is_none() {
        Some(
            as_positive_u32(amount_val)
                .ok_or_else(|| err("place_player_counters `amount` must be a positive integer"))?,
        )
    } else {
        None
    };

    let recipient = match req_str(map, "subjects")? {
        "controller" => {
            check_player_counter_keys(map, false, has_rad_version, has_zero_is_noop)?;
            RecipientRef::Controller
        }
        "each-opponent" => {
            check_player_counter_keys(map, false, has_rad_version, has_zero_is_noop)?;
            RecipientRef::Opponents
        }
        "each-player" => {
            check_player_counter_keys(map, false, has_rad_version, has_zero_is_noop)?;
            RecipientRef::AllPlayers
        }
        "target" => {
            check_player_counter_keys(map, true, has_rad_version, has_zero_is_noop)?;
            let target_val = req_field(map, "target")?;
            if let Some(target_str) = target_val.as_str() {
                if target_str == "$context.target" {
                    if !targets.is_empty() {
                        return Err(err(
                            "place_player_counters `$context.target` does not accept target slots",
                        ));
                    }
                    RecipientRef::ContextPlayer
                } else if target_str == "$context.defending_player" {
                    let is_attack_event = ctx.current_ability.is_some_and(|ab| {
                        matches!(
                            ab.event.as_str(),
                            "creature.attacks" | "creature.attacks.self" | "creature.unblocked"
                        )
                    });
                    if !is_attack_event || !targets.is_empty() {
                        return Err(err(
                            "place_player_counters `$context.defending_player` requires an attack/unblocked trigger event and no target slots",
                        ));
                    }
                    RecipientRef::DeclaredAttack
                } else if target_str == "$target.0" {
                    if !matches!(
                        targets,
                        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                    ) {
                        return Err(err(
                            "place_player_counters `$target.0` requires a single `Player` or `OpponentPlayer` target",
                        ));
                    }
                    RecipientRef::AnnouncedTarget { slot: 0 }
                } else {
                    return Err(err(format!(
                        "place_player_counters target `{target_str}` is unrepresented; \
                         minimal artifact addition: add event-context player `RecipientRef` variant"
                    )));
                }
            } else if let Some(target_obj) = target_val.as_object() {
                let kind = req_str(target_obj, "kind")?;
                if kind == "target_controller_information" {
                    require_exact_keys(target_obj, &["index", "kind", "schema_version"])?;
                    if as_u16(&target_obj["schema_version"]) != Some(1) {
                        return Err(err(
                            "place_player_counters `target_controller_information` requires `schema_version: 1`",
                        ));
                    }
                    if as_u16(&target_obj["index"]) != Some(0) {
                        return Err(err(
                            "place_player_counters `target_controller_information` requires `index: 0`",
                        ));
                    }
                    if !is_permanent_target_list(targets) {
                        return Err(err(
                            "place_player_counters `target_controller_information` requires a single permanent target slot",
                        ));
                    }
                    RecipientRef::TargetController { slot: 0 }
                } else {
                    return Err(err(format!(
                        "place_player_counters target expression `{kind}` is unrepresented; \
                         minimal artifact addition: add controller-information `RecipientRef` variant"
                    )));
                }
            } else {
                let kind = target_val
                    .get("kind")
                    .and_then(Value::as_str)
                    .unwrap_or("<unknown>");
                return Err(err(format!(
                    "place_player_counters target expression `{kind}` is unrepresented; \
                     minimal artifact addition: add controller-information `RecipientRef` variant"
                )));
            }
        }
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported subjects `{other}`"
            )));
        }
    };

    if let Some(amount) = dynamic_amount {
        Ok(Operation::PlacePlayerCountersAmount {
            recipient,
            counter,
            amount,
        })
    } else {
        Ok(Operation::PlacePlayerCounters {
            recipient,
            counter,
            amount: fixed_amount.expect("fixed_amount present when dynamic_amount is None"),
        })
    }
}

fn check_player_counter_keys(
    map: &Map<String, Value>,
    with_target: bool,
    with_rad_version: bool,
    with_zero_is_noop: bool,
) -> LoweringResult<()> {
    let mut expected: Vec<&str> = vec!["op", "source", "subjects", "counter", "amount"];
    if with_target {
        expected.push("target");
    }
    if with_rad_version {
        expected.push("rad_producer_version");
    }
    if with_zero_is_noop {
        expected.push("zero_is_noop");
    }
    require_exact_keys(map, &expected)
}

/// Lower fixed-list `place_counter_batch` into [`Operation::Sequence`] of
/// [`Operation::AddSourceCounters`] or [`Operation::AddCounters`] (unwrapping a
/// single placement to the bare operation).
///
/// Covers **10/24** fixed-list corpus nodes:
/// - `["op", "source", "card", "placements"]` (8 nodes):
///   - Self (`card == "$source.zone_object" | "$source"`, untargeted, battlefield event):
///     Captain Marvel, Earth's Protector; Quicksilver, Brash Blur.
///   - Single permanent target (`card == "$target.0"`, `is_permanent_target_list`,
///     battlefield/stack/graveyard activation): Sagu Pummeler, Champion of Dusan,
///     Gift of the Viper, Kheru Goldkeeper, Qarsi Revenant, Unexpected Fangs.
/// - `["op", "source", "card", "paired_source_card", "placements", "source_target_counter_batch_version"]`
///   with `source_target_counter_batch_version == 1` (1 node, Arwen, Mortal Queen):
///   places the fixed `placements` on `$target.0` and then the same `placements`
///   on `$source` via `Operation::Sequence` of `AddCounters` followed by
///   `AddSourceCounters`.
/// - `["op", "source", "card", "placements", "graveyard_exile_cost_counter_batch_version"]`
///   with `graveyard_exile_cost_counter_batch_version == 1` (1 node, Scavenged Brawler):
///   strictly requires `activate` in `graveyard` and `card == "$target.0"` with a single
///   permanent target slot. The exile cost is enforced by activation cost lowering
///   (currently gated separately on `exile_source` from graveyard).
///
/// Fails closed on all remaining specialized corpus extensions:
/// - `source_death_counter_shuffle` (1 node): needs LKI death counter transfer + shuffle op.
/// - `departure_counter_copy_snapshot` (2 nodes, The Ozolith): needs LKI departure copy op.
/// - `copy_committed_counters` (1 node): needs event-committed counter copy op.
/// - `commander_entry_counter_riders` (1 node, Forge of Heroes): needs conditional rider op.
pub fn lower_place_counter_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counter_batch")?;
    let ab = require_ability(ctx)?;

    let leave = str_field(map, "op") == Some("place_departure_counters");
    if leave || map.contains_key("source_death_counter_placement") {
        let guarded = if leave {
            require_exact_keys(map, &["op", "player", "counters", "card"])?;
            if ab.event != "permanent.leave"
                || ab.event_condition.as_ref() != Some(&serde_json::json!({"all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "departure_counter_snapshot", "op": "truthy"}
                ]}))
                || str_field(map, "player") != Some("$controller")
                || str_field(map, "counters") != Some("$context.departure_counter_snapshot")
            {
                return Err(err("invalid leave counter placement frame or binding"));
            }
            true
        } else {
            require_exact_keys(
                map,
                &["op", "source", "placements", "card", "source_death_counter_placement"],
            )?;
            if ab.event != "creature.dies.self"
                || ab.event_condition.as_ref().is_some_and(|condition| {
                    condition != &serde_json::json!({"field": "counter_names", "op": "truthy"})
                })
                || str_field(map, "op") != Some("place_counter_batch")
                || str_field(map, "source") != Some("$stack")
                || str_field(map, "placements") != Some("$context.death_counter_placements")
                || as_u16(&map["source_death_counter_placement"]) != Some(1)
            {
                return Err(err("invalid source death counter placement frame or binding"));
            }
            ab.event_condition.is_some()
        };
        let Some(schema) = ab.target_schema.as_ref() else {
            return Err(err("departure counters require a controlled creature"));
        };
        let optional = schema.get("up_to").is_some();
        let mut expected = serde_json::json!({
            "categories": ["permanent"], "zones": ["battlefield"],
            "types_any": ["creature"], "controller_relation": "you"
        });
        expected[if optional { "up_to" } else { "count" }] = Value::from(1);
        if ab.active_zone != "battlefield"
            || ab.effects.len() != 1
            || str_field(map, "card") != Some("$target.0")
            || schema != &expected
            || (guarded && optional)
            || targets.len() != 1
            || (hooks.lower_targets)(ctx, schema)?.as_slice() != targets
        {
            return Err(err("departure counters require a single controlled creature slot"));
        }
        return Ok(Operation::PlaceSourceDepartureCounters { target: 0, death_only: !leave });
    }

    for (field, needed) in [
        (
            "source_death_counter_shuffle",
            "LKI source-death counter-transfer + shuffle `Operation` variant",
        ),
        (
            "departure_counter_copy_snapshot",
            "departure LKI counter-copy `Operation` variant",
        ),
        (
            "copy_committed_counters",
            "event-committed counter-copy `Operation` variant",
        ),
        (
            "commander_entry_counter_riders",
            "commander-entry type-rider counter batch `Operation` variant",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counter_batch field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    let is_paired = map.contains_key("source_target_counter_batch_version")
        || map.contains_key("paired_source_card");
    let is_gy_exile_batch = map.contains_key("graveyard_exile_cost_counter_batch_version");
    if is_paired && is_gy_exile_batch {
        return Err(err(
            "place_counter_batch cannot combine `source_target_counter_batch_version` and `graveyard_exile_cost_counter_batch_version`",
        ));
    }
    if is_paired {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "card",
                "paired_source_card",
                "placements",
                "source_target_counter_batch_version",
            ],
        )?;
        if as_u16(&map["source_target_counter_batch_version"]) != Some(1) {
            return Err(err(
                "place_counter_batch `source_target_counter_batch_version` must be 1",
            ));
        }
        let paired_source = req_str(map, "paired_source_card")?;
        if !matches!(paired_source, "$source.zone_object" | "$source") {
            return Err(err(
                "place_counter_batch `paired_source_card` must be `$source.zone_object` or `$source`",
            ));
        }
    } else if is_gy_exile_batch {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "card",
                "placements",
                "graveyard_exile_cost_counter_batch_version",
            ],
        )?;
        if as_u16(&map["graveyard_exile_cost_counter_batch_version"]) != Some(1) {
            return Err(err(
                "place_counter_batch `graveyard_exile_cost_counter_batch_version` must be 1",
            ));
        }
        if ab.event != "activate" || ab.active_zone != "graveyard" {
            return Err(err(
                "place_counter_batch `graveyard_exile_cost_counter_batch_version` requires an `activate` ability in `graveyard`",
            ));
        }
    } else {
        require_exact_keys(map, &["op", "source", "card", "placements"])?;
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counter_batch requires `source: \"$source\"`"));
    }

    let placements = map
        .get("placements")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            err(
                "place_counter_batch `placements` must be a static JSON array; \
                 dynamic context counter snapshots require a dedicated `Operation` variant",
            )
        })?;
    if placements.is_empty() {
        return Err(err("place_counter_batch `placements` must be non-empty"));
    }

    let card = req_str(map, "card")?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    let is_source = !is_paired
        && !is_gy_exile_batch
        && matches!(card, "$source.zone_object" | "$source")
        && targets.is_empty()
        && SOURCE_COUNTER_EVENTS.contains(&event_zone);
    let is_target_0 = card == "$target.0"
        && is_permanent_target_list(targets)
        && is_admitted_batch_target_event(event_zone.0, event_zone.1)
        && (!is_paired || SOURCE_COUNTER_EVENTS.contains(&event_zone));
    if !is_source && !is_target_0 {
        return Err(err(
            "place_counter_batch lacks an admitted source/target binding or event/zone frame",
        ));
    }

    let mut parsed = Vec::with_capacity(placements.len());
    for entry in placements {
        let entry_map = entry
            .as_object()
            .ok_or_else(|| err("place_counter_batch placement entry must be an object"))?;
        require_exact_keys(entry_map, &["counter", "amount"])?;
        let kind = lower_counter_kind(req_str(entry_map, "counter")?, ctx.schema_version)?;
        let count = as_positive_u32(req_field(entry_map, "amount")?).ok_or_else(|| {
            err("place_counter_batch placement `amount` must be a positive integer")
        })?;
        parsed.push((kind, count));
    }

    let mut body = Vec::with_capacity(if is_paired {
        parsed.len() * 2
    } else {
        parsed.len()
    });
    for &(kind, count) in &parsed {
        if is_source {
            body.push(Operation::AddSourceCounters { kind, count });
        } else {
            body.push(Operation::AddCounters {
                target: 0,
                kind,
                count,
            });
        }
    }
    if is_paired {
        for (kind, count) in parsed {
            body.push(Operation::AddSourceCounters { kind, count });
        }
    }

    if body.len() == 1 {
        Ok(body.pop().expect("len == 1"))
    } else {
        Ok(Operation::Sequence { body })
    }
}

/// Routing only. The existing payment and conditional parsers validate
/// their bodies, including cost, predicate, query and operation keys.
pub fn nested_counter_target_group(schema: &Value, effects: &[Value]) -> bool {
    let creature_set = serde_json::json!({
        "categories": ["permanent"], "types_any": ["creature"],
        "up_to": 2, "zones": ["battlefield"]
    });
    match effects {
        [payment] if payment.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment") => {
            let mut support = creature_set;
            support["source_exclusion"] = Value::Bool(true);
            support["support_source_context"] = Value::from("permanent");
            schema == &support
                && payment.as_object().is_some_and(|map| map.len() == 4 && map.contains_key("cost"))
                && payment.get("player").and_then(Value::as_str) == Some("$controller")
                && payment.get("effects") == Some(&serde_json::json!([{
                    "op": "place_counters_on_targets", "amount": 1, "cards": "$targets",
                    "counter": "+1/+1", "maximum_targets": 2, "source": "$source"
                }]))
        }
        [allocation, followup] if schema == &creature_set => {
            allocation == &serde_json::json!({
                "op": "place_counters_on_targets", "cards": "$targets", "source": "$source",
                "counter": "+1/+1", "maximum_targets": 2, "schema_version": 2,
                "amount": {"kind": "split_two_counter_target_amount", "schema_version": 2}
            }) && followup.get("op").and_then(Value::as_str) == Some("apply_if_public_condition")
                && followup.get("player").and_then(Value::as_str) == Some("$controller")
                && followup.get("schema_version").and_then(Value::as_u64) == Some(34)
                && followup.get("condition") == Some(&serde_json::json!({
                    "kind": "controller_is_monarch", "schema_version": 1,
                    "counter_name": null, "amount": null
                }))
                && followup.as_object().is_some_and(|map| map.len() == 7
                    && map.contains_key("mechanic_ids") && map.contains_key("prefix_mechanic_ids"))
                && matches!(followup.get("effects").and_then(Value::as_array).map(Vec::as_slice),
                    Some([child]) if child.get("op").and_then(Value::as_str) == Some("place_counters_on_set")
                        && child.get("amount") == Some(&serde_json::json!({
                            "kind": "existing_named_counter_count", "schema_version": 1
                        })))
        }
        _ => false,
    }
}

/// Lower exact single-target `place_counters_on_targets` into [`Operation::AddCounters`].
///
/// Strict zero-fake-lowering gate:
/// - In `corpus_enriched_jsonl` (128 `place_counters_on_targets` nodes inspected):
///   - `(max=1, up_to=1, support=None)`: **41** nodes (optional "up to one target")
///   - `(max=2, up_to=2, support=None)`: **39** nodes
///   - `(max=2, up_to=None, support=None)`: **9** nodes
///   - `(max=2, up_to=2, support="permanent")`: **8** nodes (CR 701.35 *support 2*, e.g.
///     `Expedition Raptor`, `Aerie Auxiliary`; also set `targets.source_exclusion: true`)
///   - `(max=1, up_to=None, support=None)`: **5** nodes (exact single target)
///   - `(max=3, up_to=3, support=None)`: **5** nodes (includes `Protection Magic`:
///     `{"op": "place_counters_on_targets", "source": "$source", "cards": "$targets", "counter": "shield", "amount": 1, "maximum_targets": 3}`
///     with `targets: {"categories": ["permanent"], "types_any": ["creature"], "up_to": 3, "zones": ["battlefield"]}`)
///   - `(max=selected_target_count, ...)`: **6** nodes, `(max=3, up_to=None)`: **4** nodes,
///     `(max=None)`: **3** nodes, `(max=6, up_to=6, support="permanent")`: **2** nodes,
///     `(max=2, up_to=2, support="spell")`: **2** nodes.
/// - This handler admits `maximum_targets == 1` **only** when `target_schema` has no
///   `up_to`, `count_parameter`, or `support_source_context` fields and `targets` is
///   a single permanent target (`is_permanent_target_list`).
///
/// The grouped handler consumes fixed three-counter allocations from
/// the declaration. The flat route must never infer missing shares.
/// Unbounded life-gained allocations remain unsupported.
pub fn lower_place_counters_on_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counters_on_targets")?;
    let ab = require_ability(ctx)?;

    if targets.is_empty()
        && let Some(schema) = ab.target_schema.as_ref()
        && let [payment] = ab.effects.as_slice()
        && nested_counter_target_group(schema, &ab.effects)
        && payment.pointer("/effects/0").and_then(Value::as_object) == Some(map)
    {
        let group = np_lower_targets::targets::lower_target_group(ctx, schema)?;
        return lower_place_counters_on_targets_with_group(ctx, map, &[], &[group], derivatives, hooks);
    }

    if map.get("announced_target_count").and_then(Value::as_bool) == Some(true)
        && str_field(map, "counter") == Some("decayed")
    {
        let kind = (hooks.lower_decayed_counter_renew_kind)(ctx, map)?;
        let op = Operation::AddCountersToTargets {
            targets: vec![],
            kind,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: None,
            support_source_context: None,
            announced_target_count: true,
        };
        op.validate()
            .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
        return Ok(op);
    }

    if map.get("announced_target_count").and_then(Value::as_bool) == Some(true) {
        if map.contains_key("schema_version") {
            require_exact_keys(
                map,
                &[
                    "op",
                    "source",
                    "cards",
                    "counter",
                    "amount",
                    "maximum_targets",
                    "announced_target_count",
                    "schema_version",
                ],
            )?;
            if as_u16(&map["schema_version"]) != Some(2) {
                return Err(err(
                    "place_counters_on_targets `schema_version` must be 2 when present",
                ));
            }
        } else {
            require_exact_keys(
                map,
                &[
                    "op",
                    "source",
                    "cards",
                    "counter",
                    "amount",
                    "maximum_targets",
                    "announced_target_count",
                ],
            )?;
        }
        if str_field(map, "source") != Some("$source") {
            return Err(err(
                "place_counters_on_targets requires `source: \"$source\"`",
            ));
        }
        if str_field(map, "cards") != Some("$targets") {
            return Err(err(
                "place_counters_on_targets requires `cards: \"$targets\"`",
            ));
        }
        let max_obj = req_field(map, "maximum_targets")?
            .as_object()
            .ok_or_else(|| {
                err(
                    "place_counters_on_targets with `announced_target_count: true` requires object `maximum_targets`",
                )
            })?;
        require_exact_keys(max_obj, &["kind", "schema_version"])?;
        if req_str(max_obj, "kind")? != "selected_target_count"
            || as_u16(&max_obj["schema_version"]) != Some(1)
        {
            return Err(err(
                "place_counters_on_targets with `announced_target_count: true` requires `selected_target_count` schema_version 1",
            ));
        }
        let count = as_positive_u32(req_field(map, "amount")?).ok_or_else(|| {
            err(
                "place_counters_on_targets with `announced_target_count: true` requires a positive integer `amount`",
            )
        })?;
        let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
        if !is_admitted_batch_target_event(event_zone.0, event_zone.1) {
            return Err(err(format!(
                "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
                ab.event, ab.active_zone
            )));
        }
        if targets.is_empty() || !targets.iter().all(is_permanent_target_req) {
            return Err(err(
                "place_counters_on_targets with `announced_target_count: true` requires permanent target requirements",
            ));
        }
        let schema = ab
            .target_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err(
                    "place_counters_on_targets with `announced_target_count: true` requires `target_schema` with `count_parameter`",
                )
            })?;
        let count_param = schema
            .get("count_parameter")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err(
                    "place_counters_on_targets with `announced_target_count: true` requires `count_parameter` object",
                )
            })?;
        require_exact_keys(count_param, &["parameter", "schema_version", "selection"])?;
        if str_field(count_param, "parameter") != Some("any_number")
            || as_u16(&count_param["schema_version"]) != Some(2)
            || str_field(count_param, "selection") != Some("up_to")
        {
            return Err(err(
                "place_counters_on_targets with `announced_target_count: true` requires `count_parameter` any_number/up_to v2",
            ));
        }
        let support_source_context = match schema.get("support_source_context") {
            None => None,
            Some(raw) => match raw.as_str() {
                Some("permanent") => Some(SupportSourceContext::Permanent),
                Some("spell") => Some(SupportSourceContext::Spell),
                _ => {
                    return Err(err(
                        "place_counters_on_targets unsupported `support_source_context`",
                    ));
                }
            },
        };
        let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
        let op = Operation::AddCountersToTargets {
            targets: vec![],
            kind,
            count: MultiTargetCounterAmount::Fixed(count),
            up_to: None,
            support_source_context,
            announced_target_count: true,
        };
        op.validate()
            .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
        return Ok(op);
    }

    for field in [
        "end_combat_block_counterparts",
        "multikicker_target_spell_version",
        "combat_d20_reflexive_counters",
        "announced_target_count",
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counters_on_targets field `{field}` is unrepresented; \
                 minimal artifact addition: dedicated `Operation::AddCountersToTargets` (or reflexive/combat op)"
            )));
        }
    }

    if map.contains_key("schema_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "cards",
                "counter",
                "amount",
                "maximum_targets",
                "schema_version",
            ],
        )?;
        if as_u16(&map["schema_version"]) != Some(2) {
            return Err(err(
                "place_counters_on_targets `schema_version` must be 2 when present",
            ));
        }
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "cards",
                "counter",
                "amount",
                "maximum_targets",
            ],
        )?;
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "place_counters_on_targets requires `source: \"$source\"`",
        ));
    }
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "place_counters_on_targets requires `cards: \"$targets\"` (target_group bindings require `Operation::AddCountersToTargets`)",
        ));
    }

    if let Some(amount_kind) = req_field(map, "amount")?
        .as_object()
        .and_then(|obj| obj.get("kind"))
        .and_then(Value::as_str)
    {
        match amount_kind {
            "announced_three_counter_target_allocation" => {
                return Err(err(
                    "place_counters_on_targets `announced_three_counter_target_allocation` is unrepresented: \
                     `TargetDivisionKind::Counters` exists on `TargetGroup`, but `Operation` lacks \
                     `DistributeCounters { group: TargetGroupId, kind: CounterKind }`",
                ));
            }
            "life_gained_counter_shares" => {
                return Err(err(
                    "place_counters_on_targets `life_gained_counter_shares` is unrepresented: \
                     requires `Operation::DistributeCounters { group: TargetGroupId, kind: CounterKind }`, \
                     `TargetDivision::up_to`, `TargetDivisionTotal::LifeGainedThisTurn`, and unbounded `TargetCount`",
                ));
            }
            _ => {}
        }
    }

    let max_targets_val = req_field(map, "maximum_targets")?;
    if max_targets_val.as_u64() == Some(0) {
        return Err(err(
            "place_counters_on_targets with maximum_targets=0 (any number) is unrepresented; \
             minimal artifact addition: `Operation::DistributeCounters` / `AddCountersToTargets` with unbounded `TargetCount`",
        ));
    }
    let max_targets = as_positive_u32(max_targets_val).ok_or_else(|| {
        err(
            "place_counters_on_targets dynamic `maximum_targets` is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets`",
        )
    })?;
    if max_targets != 1 {
        if max_targets == 2 {
            let target_schema = ab.target_schema.as_ref().and_then(Value::as_object);
            let (spec, support_source_context) = match target_schema
                .and_then(|ts| ts.get("support_source_context"))
                .and_then(Value::as_str)
            {
                Some("spell") => {
                    let mut stripped = target_schema
                        .expect("present when support_source_context is Some")
                        .clone();
                    stripped.remove("support_source_context");
                    let spec = crate::counters_tokens::placement::validate_multi_target_counters(
                        map,
                        Some(&stripped),
                        ctx.schema_version,
                    )?;
                    (spec, Some(SupportSourceContext::Spell))
                }
                _ => {
                    let spec = crate::counters_tokens::placement::validate_multi_target_counters(
                        map,
                        target_schema,
                        ctx.schema_version,
                    )?;
                    let support = if spec.support_source_context {
                        Some(SupportSourceContext::Permanent)
                    } else {
                        None
                    };
                    (spec, support)
                }
            };
            let count = match spec.amount {
                crate::counters_tokens::placement::MultiTargetCounterAmount::Fixed(n) => {
                    MultiTargetCounterAmount::Fixed(n)
                }
                crate::counters_tokens::placement::MultiTargetCounterAmount::SplitTwoCounterTargetAmount {
                    ..
                } => MultiTargetCounterAmount::SplitTwo,
                crate::counters_tokens::placement::MultiTargetCounterAmount::SourceEntryPaidWhitePairs {
                    schema_version,
                } => {
                    return Err(err(format!(
                        "place_counters_on_targets with `source_entry_paid_white_pairs` \
                         (schema_version={schema_version}) is unrepresented in `MultiTargetCounterAmount`"
                    )));
                }
            };
            let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
            if !is_admitted_batch_target_event(event_zone.0, event_zone.1) {
                return Err(err(format!(
                    "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
                    ab.event, ab.active_zone
                )));
            }
            if targets.is_empty()
                || targets.len() > 2
                || !targets.iter().all(is_permanent_target_req)
            {
                return Err(err(format!(
                    "place_counters_on_targets(max=2) requires 1 or 2 lowered permanent target slots (got {})",
                    targets.len()
                )));
            }
            if let Some(limit) = spec.up_to {
                if limit == 0 || limit > targets.len() as u32 {
                    return Err(err(format!(
                        "place_counters_on_targets(max=2) `up_to={limit}` exceeds lowered target slot count {}",
                        targets.len()
                    )));
                }
            } else if targets.len() != 2 {
                return Err(err(format!(
                    "place_counters_on_targets(max=2) without `up_to` requires 2 lowered target slots (got {})",
                    targets.len()
                )));
            }
            let target_slots: Vec<u8> = (0..targets.len() as u8).collect();
            let op = Operation::AddCountersToTargets {
                targets: target_slots,
                kind: spec.kind,
                count,
                up_to: spec.up_to,
                support_source_context,
                announced_target_count: false,
            };
            op.validate()
                .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
            return Ok(op);
        }
        if max_targets == 3 {
            let count = as_positive_u32(req_field(map, "amount")?).ok_or_else(|| {
                err(
                    "place_counters_on_targets dynamic `amount` is unrepresented for maximum_targets=3; \
                     minimal artifact addition: `Operation::AddCountersToTargets` with `AmountExpr`",
                )
            })?;
            let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
            let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
            if !is_admitted_batch_target_event(event_zone.0, event_zone.1) {
                return Err(err(format!(
                    "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
                    ab.event, ab.active_zone
                )));
            }
            if targets.len() != 3 || !targets.iter().all(is_permanent_target_req) {
                return Err(err(format!(
                    "place_counters_on_targets(max=3) requires 3 lowered permanent target slots (got {})",
                    targets.len()
                )));
            }
            let (up_to, support_source_context) =
                if let Some(schema) = ab.target_schema.as_ref().and_then(Value::as_object) {
                    if schema.contains_key("count_parameter") {
                        return Err(err(
                            "place_counters_on_targets(max=3) with `count_parameter` is unrepresented",
                        ));
                    }
                    let up_to = match schema.get("up_to") {
                        None => None,
                        Some(raw) => {
                            let val = as_positive_u32(raw).ok_or_else(|| {
                                err("place_counters_on_targets(max=3) `up_to` must be a positive integer")
                            })?;
                            if val != 3 {
                                return Err(err(format!(
                                    "place_counters_on_targets(max=3) `up_to` must be 3 when present (got {val})"
                                )));
                            }
                            Some(val)
                        }
                    };
                    let support = match schema.get("support_source_context") {
                        None => None,
                        Some(raw) => match raw.as_str() {
                            Some("permanent") => Some(SupportSourceContext::Permanent),
                            Some("spell") => Some(SupportSourceContext::Spell),
                            _ => {
                                return Err(err(
                                    "place_counters_on_targets(max=3) unsupported `support_source_context`",
                                ));
                            }
                        },
                    };
                    (up_to, support)
                } else {
                    (None, None)
                };
            let op = Operation::AddCountersToTargets {
                targets: vec![0, 1, 2],
                kind,
                count: MultiTargetCounterAmount::Fixed(count),
                up_to,
                support_source_context,
                announced_target_count: false,
            };
            op.validate()
                .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
            return Ok(op);
        }
        return Err(err(format!(
            "place_counters_on_targets with maximum_targets={max_targets} is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets {{ group, kind, count }}`"
        )));
    }

    let count = as_positive_u32(req_field(map, "amount")?).ok_or_else(|| {
        err(
            "place_counters_on_targets dynamic `amount` is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets` with `AmountExpr`",
        )
    })?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;

    if targets.len() != 1 || !is_permanent_target_req(&targets[0]) {
        return Err(err(
            "place_counters_on_targets exact single-target form requires a single permanent target slot",
        ));
    }
    if let Some(schema) = ab.target_schema.as_ref().and_then(Value::as_object) {
        if schema.contains_key("count_parameter") {
            return Err(err(
                "place_counters_on_targets with target `count_parameter` cannot be lowered to mandatory `Operation::AddCounters`; \
                 minimal artifact addition: optional/multi-target `Operation::AddCountersToTargets`",
            ));
        }
        if schema.contains_key("up_to") {
            let spec = crate::counters_tokens::placement::validate_up_to_single_target_counters(
                map,
                schema,
                ctx.schema_version,
            )?;
            let support_source_context = match schema.get("support_source_context") {
                None => None,
                Some(raw) => match raw.as_str() {
                    Some("permanent") => Some(SupportSourceContext::Permanent),
                    Some("spell") => Some(SupportSourceContext::Spell),
                    _ => {
                        return Err(err(
                            "place_counters_on_targets(up_to=1) unsupported `support_source_context`",
                        ));
                    }
                },
            };
            let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
            if !is_admitted_batch_target_event(event_zone.0, event_zone.1) {
                return Err(err(format!(
                    "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
                    ab.event, ab.active_zone
                )));
            }
            if spec.up_to == 0 || spec.up_to > targets.len() as u32 {
                return Err(err(format!(
                    "place_counters_on_targets(up_to=1) `up_to={}` exceeds lowered target slot count {}",
                    spec.up_to,
                    targets.len()
                )));
            }
            let op = Operation::AddCountersToTargets {
                targets: vec![0],
                kind: spec.kind,
                count: MultiTargetCounterAmount::Fixed(spec.count),
                up_to: Some(spec.up_to),
                support_source_context,
                announced_target_count: false,
            };
            op.validate()
                .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
            return Ok(op);
        }
        if schema.contains_key("support_source_context") {
            return Err(err(
                "place_counters_on_targets with target `support_source_context` cannot be lowered to mandatory `Operation::AddCounters`; \
                 minimal artifact addition: optional/multi-target `Operation::AddCountersToTargets`",
            ));
        }
    }

    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if !is_admitted_batch_target_event(event_zone.0, event_zone.1) {
        return Err(err(format!(
            "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }

    Ok(Operation::AddCounters {
        target: 0,
        kind,
        count,
    })
}

/// Lower `place_counters_on_targets` backed by a single [`TargetGroup`] carrying
/// `TargetCount::UpTo(max)` or `TargetCount::Range { minimum, maximum }`.
///
/// Expands target slots to `0..max as u8` with `up_to: Some(max as u32)`, capped
/// strictly within `Operation::AddCountersToTargets::validate()` (`1..=6`).
/// Supports fixed positive integer amounts and (when `max == 2`)
/// `split_two_counter_target_amount`, plus optional `support_source_context`.
/// Fails closed on dynamic counts, multiple groups, non-empty flat `targets`,
/// division specs, mismatched `maximum_targets`, or `max > 6`.
pub fn lower_place_counters_on_targets_with_group(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if target_groups.is_empty() {
        return lower_place_counters_on_targets(ctx, map, targets, derivatives, hooks);
    }
    require_v6(ctx, "place_counters_on_targets")?;
    let ab = require_ability(ctx)?;

    if !targets.is_empty() {
        return Err(err(
            "place_counters_on_targets cannot mix flat targets with target_groups",
        ));
    }
    let [group] = target_groups else {
        return Err(err(format!(
            "place_counters_on_targets ranged target_groups requires exactly 1 group, got {}",
            target_groups.len()
        )));
    };
    if group.count == (TargetCount::AnyNumber { minimum: 0 })
        && np_lowering_input::context::is_spell_source(ctx)
        && hooks.lower_spell_cost(ctx, ab)?
            .is_some_and(|cost| cost.per_target_mana.is_some())
    {
        let doubling = map.get("amount") == Some(&serde_json::json!({
            "kind":"existing_named_counter_count", "schema_version":1
        }));
        let expected_amount = if doubling {
            serde_json::json!({"kind":"existing_named_counter_count", "schema_version":1})
        } else {
            serde_json::json!(1)
        };
        let expected = serde_json::json!({
            "op":"place_counters_on_targets", "source":"$source", "cards":"$targets",
            "counter":"+1/+1", "amount":expected_amount, "schema_version":2, "announced_target_count":true,
            "maximum_targets":{"kind":"selected_target_count", "schema_version":1}
        });
        if expected.as_object() != Some(map)
            || ab.effects.as_slice() != std::slice::from_ref(&expected)
            || !ab.has_capability("counter.producer.fixed_effect")
            || !ab.has_capability("counter.producer.fixed_permanent_target_set_effect")
            || !group.requirement.is_battlefield_object()
            || group.division.is_some() || group.division_spec.is_some()
        {
            return Err(err("Invalid selected-target counter batch"));
        }
        if doubling {
            if !ab.has_capability("counter.producer.named_doubling")
                || !ab.has_capability("counter.producer.quantified_target_set")
                || !np_lower_targets::targets::is_creature_target_list(std::slice::from_ref(&group.requirement))
            {
                return Err(err("selected counter doubling needs its exact creature group"));
            }
            return Ok(Operation::DoubleCountersOnTargets {
                targets: vec![], kind: Some(CounterKind::PlusOnePlusOne), announced_target_count: true,
            });
        }
        return Ok(Operation::AddCountersToTargets {
            targets: vec![], kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::Fixed(1), up_to: None,
            support_source_context: None, announced_target_count: true,
        });
    }
    if group.division.is_some() || group.division_spec.is_some() {
        use np_card_program::artifacts::action_targets::{TargetDivision, TargetGroupId};
        let expected = serde_json::json!({
            "op": "place_counters_on_targets", "cards": "$targets", "source": "$source",
            "counter": "+1/+1", "maximum_targets": 3, "schema_version": 2,
            "amount": { "kind": "announced_three_counter_target_allocation", "schema_version": 1 }
        });
        if expected.as_object() != Some(map)
            || ab.effects.as_slice() != std::slice::from_ref(&expected)
            || ab.active_zone != "battlefield"
            || !matches!(ab.event.as_str(), "activate" | "permanent.enter.self" | "saga.chapter.2")
            || group.id != TargetGroupId(0)
            || group.count != (TargetCount::Range { minimum: 1, maximum: 3 })
            || group.division.is_some()
            || group.division_spec != Some(TargetDivision::fixed_counters(3))
            || !matches!(&group.requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Battlefield]
                    && predicate.controller == ControllerRelation::ContextController
                    && predicate.types_any == [CardType::Creature])
        {
            return Err(err("unsupported divided counter allocation"));
        }
        return Ok(Operation::DistributeCounters { kind: CounterKind::PlusOnePlusOne });
    }
    if map.contains_key("multikicker_target_spell_version") {
        if !np_lowering_input::context::is_spell_source(ctx) || ab.effects.len() != 1 {
            return Err(err(
                "multikicker place_counters_on_targets requires its single resolving spell body",
            ));
        }
        require_exact_keys(map, &["op", "source", "multikicker_target_spell_version"])?;
        if str_field(map, "source") != Some("$source")
            || as_u16(&map["multikicker_target_spell_version"]) != Some(1)
            || !ctx.has_capability("casting.multikicker.fixed_mana")
            || !ctx.has_capability("target.cardinality.multikicker_distinct")
            || !ctx.has_capability("counter.producer.fixed_permanent_target_set_effect")
        {
            return Err(err(
                "multikicker place_counters_on_targets lacks its authored X and distinct target cohort",
            ));
        }
        let schema = ab
            .target_schema
            .as_ref()
            .and_then(Value::as_object)
            .ok_or_else(|| err("multikicker place_counters_on_targets requires a target schema"))?;
        let raw_cost = schema.get("multikicker_target_cost").ok_or_else(|| {
            err("multikicker place_counters_on_targets requires multikicker_target_cost")
        })?;
        let cost_spec = np_lower_costs::costs::multikicker::parse_multikicker_target_cost(
            ctx.schema_version,
            raw_cost,
        )?;
        if cost_spec.requirements.generic != 1 || cost_spec.requirements.colored != [0; 6] {
            return Err(err("multikicker target cost must be {GENERIC: 1}"));
        }
        let mana_cost = ctx
            .face
            .and_then(|f| f.mana_cost.as_deref())
            .or(ctx.record.mana_cost.as_deref());
        if !mana_cost.is_some_and(|m| m.starts_with("{X}")) {
            return Err(err(
                "multikicker place_counters_on_targets requires an {X} printed mana cost",
            ));
        }
        let expected_slot = np_lower_costs::costs::multikicker::resolve_multikicker_addon_slot(
            ctx,
            ab,
            &cost_spec.instance_id,
        )?;
        if !matches!(
            group.count,
            TargetCount::PaidAddon { slot, base: 1 } if slot.0 == expected_slot
        ) {
            return Err(err(
                "multikicker place_counters_on_targets target group slot does not match add-on slot",
            ));
        }
        if !is_permanent_target_req(&group.requirement) {
            return Err(err(
                "multikicker place_counters_on_targets requires battlefield permanent targets",
            ));
        }
        let op = Operation::AddCountersToTargets {
            targets: Vec::new(),
            kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::AnnouncedX,
            up_to: None,
            support_source_context: None,
            announced_target_count: true,
        };
        op.validate()
            .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
        return Ok(op);
    }
    let max = match group.count {
        TargetCount::UpTo(max) => max,
        TargetCount::Range { minimum, maximum } if minimum <= maximum => maximum,
        other => {
            return Err(err(format!(
                "place_counters_on_targets requires target group count `UpTo` or `Range`, got {other:?}"
            )));
        }
    };
    if max == 0 || max > 6 {
        return Err(err(format!(
            "place_counters_on_targets target group max={max} exceeds Operation::AddCountersToTargets 6-slot cap"
        )));
    }
    if !is_permanent_target_req(&group.requirement) {
        return Err(err(
            "place_counters_on_targets requires battlefield permanent targets",
        ));
    }

    for field in [
        "end_combat_block_counterparts",
        "multikicker_target_spell_version",
        "combat_d20_reflexive_counters",
        "announced_target_count",
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counters_on_targets field `{field}` is unrepresented; \
                 minimal artifact addition: dedicated `Operation::AddCountersToTargets` (or reflexive/combat op)"
            )));
        }
    }

    if map.contains_key("schema_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "cards",
                "counter",
                "amount",
                "maximum_targets",
                "schema_version",
            ],
        )?;
        if as_u16(&map["schema_version"]) != Some(2) {
            return Err(err(
                "place_counters_on_targets `schema_version` must be 2 when present",
            ));
        }
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "cards",
                "counter",
                "amount",
                "maximum_targets",
            ],
        )?;
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "place_counters_on_targets requires `source: \"$source\"`",
        ));
    }
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "place_counters_on_targets requires `cards: \"$targets\"` (target_group bindings require `Operation::AddCountersToTargets`)",
        ));
    }

    let max_targets_val = req_field(map, "maximum_targets")?;
    let max_targets = as_positive_u32(max_targets_val).ok_or_else(|| {
        err("place_counters_on_targets ranged target_groups requires positive fixed `maximum_targets`")
    })?;
    if max_targets != u32::from(max) {
        return Err(err(format!(
            "place_counters_on_targets `maximum_targets` ({max_targets}) does not match target group max={max}"
        )));
    }

    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if !is_admitted_batch_target_event(event_zone.0, event_zone.1)
        && !np_lower_layouts::layouts_extra::has_checked_room_unlock(ctx)
        && !super::event_player_counters::is_cycling_counter_modifier_pair(ctx, map, group)
    {
        return Err(err(format!(
            "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }

    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let amount_val = req_field(map, "amount")?;
    let count = if let Some(n) = as_positive_u32(amount_val) {
        MultiTargetCounterAmount::Fixed(n)
    } else if max == 2
        && amount_val
            .as_object()
            .and_then(|obj| obj.get("kind"))
            .and_then(Value::as_str)
            == Some("split_two_counter_target_amount")
    {
        let obj = amount_val
            .as_object()
            .expect("checked as_object above");
        require_exact_keys(obj, &["kind", "schema_version"])?;
        if !matches!(as_u16(&obj["schema_version"]), Some(1 | 2)) {
            return Err(err(
                "place_counters_on_targets `split_two_counter_target_amount` requires schema_version 1 or 2",
            ));
        }
        MultiTargetCounterAmount::SplitTwo
    } else {
        return Err(err(
            "place_counters_on_targets dynamic `amount` is unrepresented for ranged target_groups",
        ));
    };

    let support_source_context = match ab
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|ts| ts.get("support_source_context"))
    {
        None => None,
        Some(raw) => match raw.as_str() {
            Some("permanent") => Some(SupportSourceContext::Permanent),
            Some("spell") => Some(SupportSourceContext::Spell),
            _ => {
                return Err(err(
                    "place_counters_on_targets unsupported `support_source_context`",
                ));
            }
        },
    };

    let op = Operation::AddCountersToTargets {
        targets: (0..max as u8).collect(),
        kind,
        count,
        up_to: Some(u32::from(max)),
        support_source_context,
        announced_target_count: false,
    };
    op.validate()
        .map_err(|e| err(format!("invalid AddCountersToTargets: {e}")))?;
    Ok(op)
}

// ============================================================================
// Unit tests
// ============================================================================

pub fn lower_double_controller_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || ctx.current_mode.is_none() || ctx.has_instruction_children()
        || !targets.is_empty()
        || !ctx.current_ability.is_some_and(|ability|
            ability.event == "activate" && ability.active_zone == "battlefield")
        || !ctx.has_capability("counter.producer.player_all_kind_doubling")
        || !ctx.has_capability("choice.modal.fixed_nonrepeating")
        || Value::Object(map.clone()) != serde_json::json!({
            "op":"double_counters_on_controller","schema_version":1,"source":"$source"
        })
    {
        return Err(err("controller counter doubling requires its untargeted activated mode"));
    }
    Ok(Operation::DoubleControllerCounters)
}

pub fn implicit_counter_kind_increment_target(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
    hooks: &crate::CountersTokensHooks,
) -> bool {
    let matches_printed_legacy_activation = hooks.matches_printed_legacy_activation;
    let printed_activation_line = hooks.printed_activation_line;
    let raw = serde_json::json!({
        "op":"p2_b5_31_powerful_broker", "player":"$controller", "p2_b5_31_version":1,
    });
    matches_printed_legacy_activation(ctx, ability, &raw,
        "activated.powerful_broker.double_counter_kinds_on_target")
        && printed_activation_line(ctx, ability) == Some(concat!(
            "{T}: For each kind of counter on target permanent or player, give that permanent or player ",
            "another counter of that kind. Activate only as a sorcery."))
}

pub fn lower_activated_increment_counter_kinds(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || targets != [TargetRequirement::PermanentOrPlayer]
        || !ctx.current_ability.is_some_and(|ability|
            implicit_counter_kind_increment_target(ctx, ability, hooks)
                && ability.effects[0].as_object() == Some(map))
    {
        return Err(err("activated counter-kind increment requires exactly one permanent or player"));
    }
    Ok(Operation::IncrementTargetCounterKinds { target: 0 })
}

pub fn lower_increment_counter_kinds(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let has_effect = ctx.current_ability.is_some_and(|ability|
        ability.active_zone == "battlefield"
        && matches!(ability.event.as_str(), "permanent.enter" | "damage.dealt.self")
        && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map)));
    if ctx.schema_version < 6 || !has_effect || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !matches!(targets, [TargetRequirement::PermanentOrPlayer])
        || !["counter.producer.target_each_kind_increment", "counter.producer.fixed_effect", "target.revalidate_resolution"]
            .into_iter().all(|cap| ctx.has_capability(cap))
        || Value::Object(map.clone()) != serde_json::json!({
            "op":"increment_each_counter_kind_on_target","schema_version":1,"source":"$source","target":"$target.0"
        })
    {
        return Err(err("counter-kind increment requires one announced permanent or player"));
    }
    Ok(Operation::IncrementTargetCounterKinds { target: 0 })
}

#[cfg(test)]
mod tests {
    use np_card_program::artifacts::quantity::AmountExpr;
    use super::*;
    use super::super::support::{as_map, creature_query, make_ctx_data};
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn entry_tap_then_stun_preserves_all_three_opposing_creature_targets() {
        use np_card_program::artifacts::action_targets::TargetGroupId;
        let tap = json!({"op":"tap_targets","cards":"$targets","maximum_targets":3});
        let stun = json!({
            "op":"place_counters_on_targets", "source":"$source", "cards":"$targets",
            "counter":"stun", "amount":1, "maximum_targets":3, "schema_version":2
        });
        let (rec, prog) = make_ctx_data("permanent.enter.self", "battlefield", None, vec![tap.clone(), stun.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let requirement = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::Opponent, ..Default::default()
        } };
        let group = TargetGroup::new(TargetGroupId(0), requirement, TargetCount::up_to(3));
        assert_eq!(lower_entry_tap_then_stun(&ctx.for_instruction(0), &tap, &group).unwrap(),
            Some(Operation::SetAnnouncedTargetsTapped { tapped: true }));
        assert!(matches!(lower_place_counters_on_targets_with_group(&ctx.for_instruction(1),
            as_map(&stun), &[], std::slice::from_ref(&group), &mut Vec::new(), &crate::test_hooks()).unwrap(),
            Operation::AddCountersToTargets { targets, kind: CounterKind::Stun, up_to: Some(3), .. }
                if targets == vec![0, 1, 2]));
        let wrong_group = TargetGroup { count: TargetCount::UpTo(2), ..group };
        assert!(lower_entry_tap_then_stun(&ctx.for_instruction(0), &tap, &wrong_group).is_err());
    }

    #[test]
    fn resolution_counter_quantities_preserve_live_power_and_exact_experience_target() {
        use np_card_program::artifacts::quantity::{EffectiveStat, ObjectRead, QueryDomain};
        let mut power = json!({
            "op":"place_counters", "source":"$source", "card":"$source.zone_object",
            "counter":"+1/+1", "source_power_self_counters":1,
            "amount":{"kind":"scalar_effect_amount","schema_version":1,"origin":"source_characteristic",
                      "characteristic":"power","coefficient":1,"binding_id":null,"history_fact":null}
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", None, vec![power.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        assert!(matches!(try_lower_resolution_counter_quantity(&ctx, as_map(&power), &[]).unwrap(),
            Some(Operation::AddSourceCountersAmount {
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::Current },
            })
        ));
        power["amount"]["characteristic"] = json!("toughness");
        assert!(try_lower_resolution_counter_quantity(&ctx, as_map(&power), &[]).is_err());
        let experience = json!({
            "op":"place_counters", "source":"$source", "card":"$target.0",
            "counter":"+1/+1", "controller_experience_target_counter_quantity":1, "amount":1
        });
        let (rec, prog) = make_ctx_data("step.begin", "battlefield", None, vec![experience.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, exclude_source: true, ..Default::default()
        };
        assert!(matches!(
            try_lower_resolution_counter_quantity(&ctx, as_map(&experience),
                &[TargetRequirement::Object { predicate: predicate.clone() }]).unwrap(),
            Some(Operation::AddCountersAmount {
                target: 0, amount: AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, ..
            }) if quantity.domain == QueryDomain::ControllerExperienceCounters
        ));
        predicate.exclude_source = false;
        assert!(try_lower_resolution_counter_quantity(&ctx, as_map(&experience),
            &[TargetRequirement::Object { predicate }]).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_groups"]
    fn grouped_counter_clauses_preserve_optional_members_and_followup_order() {
        for (schema, effects) in [
            (json!({
    "groups": [
        {
            "categories": [
                "spell"
            ],
            "id": "clause_0",
            "max": 1,
            "min": 1,
            "source_exclusion": true,
            "types_any": [
                "creature"
            ],
            "zones": [
                "stack"
            ]
        },
        {
            "categories": [
                "permanent"
            ],
            "controller_relation": "you",
            "id": "clause_1",
            "max": 1,
            "min": 0,
            "types_any": [
                "creature"
            ],
            "zones": [
                "battlefield"
            ]
        }
    ]
}), vec![json!({
    "op": "counter_stack_target",
    "stack": "$target_group.clause_0.0"
}), json!({
    "amount": 1,
    "cards": "$target_group.clause_1",
    "counter": "+1/+1",
    "maximum_targets": 1,
    "op": "place_counters_on_targets",
    "source": "$source"
})]),
            (json!({
    "groups": [
        {
            "categories": [
                "player"
            ],
            "id": "clause_0",
            "max": 1,
            "min": 1,
            "player_relation": "opponent",
            "zones": [
                "player"
            ]
        },
        {
            "categories": [
                "permanent"
            ],
            "id": "clause_1",
            "max": 1,
            "min": 0,
            "types_any": [
                "creature"
            ],
            "zones": [
                "battlefield"
            ]
        }
    ]
}), vec![json!({
    "action": "discard",
    "inspection": "reveal",
    "op": "fixed_hand_inspection",
    "player": "$controller",
    "predicate": {
        "excluded_supertypes": [],
        "mana_value_max": null,
        "mana_value_min": null,
        "query": {
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [
                "land"
            ],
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
            "zones": [
                "hand"
            ]
        }
    },
    "target": "$target_group.clause_0.0"
}), json!({
    "amount": 2,
    "cards": "$target_group.clause_1",
    "counter": "+1/+1",
    "maximum_targets": 1,
    "op": "place_counters_on_targets",
    "source": "$source"
})]),
            (json!({
    "groups": [
        {
            "categories": [
                "permanent"
            ],
            "id": "clause_0",
            "max": 2,
            "min": 0,
            "support_source_context": "spell",
            "types_any": [
                "creature"
            ],
            "zones": [
                "battlefield"
            ]
        },
        {
            "categories": [
                "permanent"
            ],
            "id": "clause_1",
            "max": 1,
            "min": 1,
            "types_any": [
                "creature"
            ],
            "zones": [
                "battlefield"
            ]
        }
    ]
}), vec![json!({
    "amount": 1,
    "cards": "$target_group.clause_0",
    "counter": "+1/+1",
    "maximum_targets": 2,
    "op": "place_counters_on_targets",
    "source": "$source"
}), json!({
    "card": "$target_group.clause_1.0",
    "controller": "$controller",
    "duration": "until_end_of_turn",
    "op": "gain_control",
    "source": "$source"
}), json!({
    "card": "$target_group.clause_1.0",
    "op": "untap"
}), json!({
    "card": "$target_group.clause_1.0",
    "keyword": "Haste",
    "op": "grant_keyword_until_end_of_turn"
})]),
            (json!({
    "groups": [
        {
            "categories": [
                "spell"
            ],
            "id": "clause_0",
            "max": 1,
            "min": 1,
            "source_exclusion": true,
            "types_any": [
                "creature"
            ],
            "zones": [
                "stack"
            ]
        },
        {
            "categories": [
                "permanent"
            ],
            "id": "clause_1",
            "max": 1,
            "min": 0,
            "types_any": [
                "creature"
            ],
            "zones": [
                "battlefield"
            ]
        }
    ]
}), vec![json!({
    "op": "counter_stack_target",
    "stack": "$target_group.clause_0.0"
}), json!({
    "amount": 2,
    "cards": "$target_group.clause_1",
    "counter": "+1/+1",
    "maximum_targets": 1,
    "op": "place_counters_on_targets",
    "source": "$source"
})])
        ] {
            let (rec, prog) = make_ctx_data("resolve", "stack", Some(schema.clone()), effects.clone());
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            let groups = counter_clause_groups(&ctx, &schema).unwrap();
            let mut body = Vec::new();
            for (index, effect) in effects.iter().enumerate() {
                let _ = (index, effect, &mut body);
                let _: Operation = unreachable!("ignored: requires unextracted np-lowering::instructions::lower_instruction_with_groups");
            }
            assert_eq!(body.len(), effects.len());
            assert!(body.iter().any(|op| matches!(op, Operation::ApplyCreatureClause {
                action: np_card_program::artifacts::instruction::CreatureClauseAction::PlacePlusOneCounters { .. }, ..
            })));
            let mut malformed = schema.clone();
            malformed["groups"][1]["id"] = json!("swapped");
            let (rec, prog) = make_ctx_data("resolve", "stack", Some(malformed.clone()), effects);
            let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
            assert!(counter_clause_groups(&ctx, &malformed).is_err());
        }
    }

    #[test]
    fn place_counters_on_set_lowers_fixed_and_fails_closed_on_extensions() {
        let ok_payload = json!({
            "op": "place_counters_on_set",
            "source": "$source",
            "counter": "+1/+1",
            "amount": 1,
            "set": {
                "controller_relation": "actor",
                "exclude_source": false,
                "target_controller": null,
                "query": creature_query()
            }
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![ok_payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        match lower_place_counters_on_set(&ctx, as_map(&ok_payload), &[], &mut derivs, &crate::test_hooks()).unwrap() {
            Operation::PlaceCountersOnSet {
                predicate,
                kind,
                count,
            } => {
                assert_eq!(kind, CounterKind::PlusOnePlusOne);
                assert_eq!(count, 1);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert!(!predicate.exclude_source);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Dynamic amount fails closed with AmountExpr diagnostic.
        let mut dyn_amt = ok_payload.clone();
        dyn_amt["amount"] =
            json!({ "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 });
        let err =
            lower_place_counters_on_set(&ctx, as_map(&dyn_amt), &[], &mut derivs, &crate::test_hooks()).unwrap_err();
        assert!(err.message.contains("AmountExpr"), "got: {}", err.message);

        // A target_player binding requires an actual player slot.
        let mut tp_rel = ok_payload.clone();
        tp_rel["set"]["controller_relation"] = json!("target_player");
        tp_rel["set"]["target_controller"] = json!("$target.0");
        assert!(lower_place_counters_on_set(&ctx, as_map(&tp_rel), &[], &mut derivs, &crate::test_hooks()).is_err());

        let player = [TargetRequirement::Player];
        let lowered = lower_place_counters_on_set(&ctx, as_map(&tp_rel), &player, &mut derivs, &crate::test_hooks()).unwrap();
        assert_eq!(lowered.target_slot(), Some(0));
        assert!(matches!(lowered, Operation::PlaceCountersOnTargetPlayerSet {
            target: 0, kind: CounterKind::PlusOnePlusOne, count: 1, predicate,
        } if predicate.controller == ControllerRelation::Any && predicate.types_all == [CardType::Creature]));
        assert!(lower_place_counters_on_set(
            &ctx, as_map(&tp_rel), &[TargetRequirement::Creature], &mut derivs, &crate::test_hooks()).is_err());
        for bad in [json!(null), json!("$target.1"), json!("$target_group.clause_1.0")] {
            let mut malformed = tp_rel.clone();
            malformed["set"]["target_controller"] = bad;
            assert!(lower_place_counters_on_set(&ctx, as_map(&malformed), &player, &mut derivs, &crate::test_hooks()).is_err());
        }

        // Paired planeswalker loyalty extension lowers faithfully:
        // version 1 => "each other planeswalker" (exclude_source: true),
        // version 2 => "each planeswalker" (exclude_source: false).
        for (ver, expect_exclude) in [(1, true), (2, false)] {
            let mut paired = ok_payload.clone();
            paired["paired_other_planeswalker_loyalty_version"] = json!(ver);
            match lower_place_counters_on_set(&ctx, as_map(&paired), &[], &mut derivs, &crate::test_hooks()).unwrap() {
                Operation::Sequence { body } => {
                    assert_eq!(body.len(), 2);
                    assert!(matches!(
                        &body[0],
                        Operation::PlaceCountersOnSet {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                            ..
                        }
                    ));
                    match &body[1] {
                        Operation::PlaceCountersOnSet {
                            predicate,
                            kind,
                            count,
                        } => {
                            assert_eq!(*kind, CounterKind::Loyalty);
                            assert_eq!(*count, 1);
                            assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                            assert_eq!(predicate.controller, ControllerRelation::ContextController);
                            assert_eq!(predicate.types_all, vec![CardType::Planeswalker]);
                            assert_eq!(predicate.exclude_source, expect_exclude);
                        }
                        other => panic!("unexpected second op: {other:?}"),
                    }
                }
                other => panic!("unexpected op for version {ver}: {other:?}"),
            }
        }
        // Unknown paired version fails closed.
        let mut bad_paired = ok_payload.clone();
        bad_paired["paired_other_planeswalker_loyalty_version"] = json!(3);
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_paired), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Paired source + controlled subtype (Ich-Tekik, Salvage Splicer shape).
        let mut ich_tekik = ok_payload.clone();
        ich_tekik["source_and_controlled_subtype_counter_version"] = json!(1);
        ich_tekik["set"]["query"]["types_all"] = json!([]);
        ich_tekik["set"]["query"]["subtypes_all"] = json!(["golem"]);
        match lower_place_counters_on_set(&ctx, as_map(&ich_tekik), &[], &mut derivs, &crate::test_hooks()).unwrap() {
            Operation::Sequence { body } => {
                assert_eq!(body.len(), 2);
                assert_eq!(
                    body[0],
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    }
                );
                assert!(matches!(
                    &body[1],
                    Operation::PlaceCountersOnSet {
                        predicate,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    } if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.subtypes_all == vec!["golem".to_string()]
                        && !predicate.exclude_source
                ));
            }
            other => panic!("unexpected op for source_and_controlled_subtype: {other:?}"),
        }
        let mut bad_ich_ver = ich_tekik.clone();
        bad_ich_ver["source_and_controlled_subtype_counter_version"] = json!(2);
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_ich_ver), &[], &mut derivs, &crate::test_hooks()).is_err());
        let mut bad_ich_ctrl = ich_tekik.clone();
        bad_ich_ctrl["set"]["controller_relation"] = json!("any");
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_ich_ctrl), &[], &mut derivs, &crate::test_hooks()).is_err());
        let mut bad_ich_combo = ich_tekik.clone();
        bad_ich_combo["paired_other_planeswalker_loyalty_version"] = json!(1);
        assert!(
            lower_place_counters_on_set(&ctx, as_map(&bad_ich_combo), &[], &mut derivs, &crate::test_hooks()).is_err()
        );

        // Unrepresented counter kind fails closed.
        let mut bad_counter = ok_payload.clone();
        bad_counter["counter"] = json!("impostor");
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_counter), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Schema v5 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_place_counters_on_set(&ctx_v5, as_map(&ok_payload), &[], &mut derivs, &crate::test_hooks()).is_err()
        );
    }

    #[test]
    fn place_player_counters_lowers_all_recipients_and_rejects_unrepresented() {
        let ctrl = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "controller",
            "counter": "energy",
            "amount": 2
        });
        let each_opp = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "each-opponent",
            "counter": "poison",
            "amount": 1
        });
        let rad_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": "$target.0",
            "counter": "rad",
            "amount": 2,
            "rad_producer_version": 1
        });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            None,
            vec![ctrl.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_place_player_counters(&ctx, as_map(&ctrl), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::Controller,
                counter: PlayerCounterName::energy(),
                amount: 2,
            }
        );
        assert_eq!(
            lower_place_player_counters(&ctx, as_map(&each_opp), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::Opponents,
                counter: PlayerCounterName::poison(),
                amount: 1,
            }
        );
        assert_eq!(
            lower_place_player_counters(
                &ctx,
                as_map(&rad_target),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::rad(),
                amount: 2,
            }
        );

        // rad_producer_version on non-rad rejected.
        let mut bad_rad = ctrl.clone();
        bad_rad["rad_producer_version"] = json!(1);
        assert!(lower_place_player_counters(&ctx, as_map(&bad_rad), &[], &mut derivs).is_err());

        // $context.previous_controller rejected.
        let ctx_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": "$context.previous_controller",
            "counter": "poison",
            "amount": 2
        });
        assert!(lower_place_player_counters(&ctx, as_map(&ctx_target), &[], &mut derivs).is_err());

        // Dynamic amount / zero_is_noop / faction_result rejected.
        let zero_noop = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "controller",
            "counter": "energy",
            "amount": 2,
            "zero_is_noop": true
        });
        assert!(lower_place_player_counters(&ctx, as_map(&zero_noop), &[], &mut derivs).is_err());
        let faction = json!({
            "op": "place_player_counters",
            "faction_result": "attack_rad",
            "schema_version": 1
        });
        assert!(lower_place_player_counters(&ctx, as_map(&faction), &[], &mut derivs).is_err());

        // $context.target lowers to RecipientRef::ContextPlayer with no target slots.
        let ctx_dmg_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": "$context.target",
            "counter": "poison",
            "amount": 1
        });
        assert_eq!(
            lower_place_player_counters(&ctx, as_map(&ctx_dmg_target), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::ContextPlayer,
                counter: PlayerCounterName::poison(),
                amount: 1,
            }
        );
        assert!(
            lower_place_player_counters(
                &ctx,
                as_map(&ctx_dmg_target),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // target_controller_information v1 lowers to RecipientRef::TargetController { slot: 0 } (Pistus Strike shape).
        let tci_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "counter": "poison",
            "amount": 1
        });
        assert_eq!(
            lower_place_player_counters(
                &ctx,
                as_map(&tci_target),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::TargetController { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 1,
            }
        );
        // Reject player target, wrong index, wrong schema_version, extra key.
        assert!(
            lower_place_player_counters(
                &ctx,
                as_map(&tci_target),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
        for bad_tci in [
            json!({ "index": 1, "kind": "target_controller_information", "schema_version": 1 }),
            json!({ "index": 0, "kind": "target_controller_information", "schema_version": 2 }),
            json!({ "index": 0, "kind": "target_controller_information", "schema_version": 1, "extra": 1 }),
        ] {
            let mut bad = tci_target.clone();
            bad["target"] = bad_tci;
            assert!(
                lower_place_player_counters(
                    &ctx,
                    as_map(&bad),
                    &[TargetRequirement::Creature],
                    &mut derivs
                )
                .is_err()
            );
        }

        // Dynamic amount with zero_is_noop lowers to PlacePlayerCountersAmount (Robobrain War Mind shape).
        let robobrain = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "controller",
            "counter": "energy",
            "zero_is_noop": true,
            "amount": {
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {
                    "controller_relation": "source_controller",
                    "exclude_source": false,
                    "kind": "live_battlefield_quantity",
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
                        "types_all": ["artifact", "creature"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1
                },
                "schema_version": 1
            }
        });
        assert!(matches!(
            lower_place_player_counters(&ctx, as_map(&robobrain), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCountersAmount {
                recipient: RecipientRef::Controller,
                counter,
                amount: AmountExpr::PublicQuery { .. },
            } if counter == PlayerCounterName::energy()
        ));
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::targets::lower_targets"]
    fn source_death_counters_require_exact_trigger_and_placement_bindings() {
        let payload = json!({"card": "$target.0", "op": "place_counter_batch", "placements": "$context.death_counter_placements", "source": "$stack", "source_death_counter_placement": 1});
        let schema = json!({"categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["creature"], "zones": ["battlefield"]});
        for event in ["creature.dies.self", "creature.dies", "permanent.leave.self"] {
            let (rec, prog) = make_ctx_data(event, "battlefield", Some(schema.clone()), vec![payload.clone()]);
            let ctx = LoweringContext::new(&rec, &prog, 6)
                .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let targets: Vec<TargetRequirement> =
                unreachable!("ignored: requires unextracted np-lowering::targets::lower_targets");
            let lower = |body: &Value| lower_place_counter_batch(&ctx, as_map(body), &targets, &mut Vec::new(), &crate::test_hooks());
            if event != "creature.dies.self" {
                assert!(lower(&payload).is_err());
                continue;
            }
            assert_eq!(lower(&payload).unwrap(), Operation::PlaceSourceDepartureCounters { target: 0, death_only: true });
            for (field, value) in [
                ("source", json!("$source")),
                ("placements", json!("$context.counters")),
                ("card", json!("$target.1")),
                ("source_death_counter_placement", json!(true)),
                ("source_death_counter_shuffle", json!(1)),
            ] {
                let mut malformed = payload.clone();
                malformed[field] = value;
                assert!(lower(&malformed).is_err());
            }
        }
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::targets::lower_targets"]
    fn leave_counters_bind_to_the_source_departure_snapshot() {
        let payload = json!({
            "op": "place_departure_counters", "player": "$controller",
            "card": "$target.0", "counters": "$context.departure_counter_snapshot"
        });
        let schema = json!({
            "categories": ["permanent"], "zones": ["battlefield"],
            "types_any": ["creature"], "controller_relation": "you", "count": 1
        });
        let (rec, mut prog) = make_ctx_data("permanent.leave", "battlefield", Some(schema.clone()), vec![payload.clone()]);
        for guarded in [false, true] {
            prog.abilities[0].event_condition = guarded.then(|| json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "departure_counter_snapshot", "op": "truthy"}
            ]}));
            let ctx = LoweringContext::new(&rec, &prog, 6)
                .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let targets: Vec<TargetRequirement> =
                unreachable!("ignored: requires unextracted np-lowering::targets::lower_targets");
            let result = lower_place_counter_batch(&ctx, as_map(&payload), &targets, &mut Vec::new(), &crate::test_hooks());
            if guarded {
                assert_eq!(result.unwrap(), Operation::PlaceSourceDepartureCounters { target: 0, death_only: false });
            } else {
                assert!(result.is_err());
            }
        }
    }

    #[test]
    fn place_counter_batch_lowers_fixed_self_and_graveyard_target_batches() {
        // Target batch from graveyard activation (Sagu Pummeler / Renew shape).
        let target_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "placements": [
                { "counter": "+1/+1", "amount": 2 },
                { "counter": "reach", "amount": 1 }
            ]
        });
        let (rec_t, prog_t) =
            make_ctx_data("activate", "graveyard", None, vec![target_batch.clone()]);
        let base_t = LoweringContext::new(&rec_t, &prog_t, 6);
        let ctx_t = base_t
            .for_ability(&prog_t.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&target_batch),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Reach
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Self batch on battlefield activation (Captain Marvel shape).
        let self_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$source.zone_object",
            "placements": [
                { "counter": "+1/+1", "amount": 1 },
                { "counter": "indestructible", "amount": 1 }
            ]
        });
        let (rec_s, prog_s) =
            make_ctx_data("activate", "battlefield", None, vec![self_batch.clone()]);
        let base_s = LoweringContext::new(&rec_s, &prog_s, 6);
        let ctx_s = base_s
            .for_ability(&prog_s.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counter_batch(&ctx_s, as_map(&self_batch), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Indestructible
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Paired source+target counter batch (Arwen, Mortal Queen shape).
        let arwen_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "paired_source_card": "$source.zone_object",
            "source_target_counter_batch_version": 1,
            "placements": [
                { "counter": "+1/+1", "amount": 1 },
                { "counter": "lifelink", "amount": 1 }
            ]
        });
        assert_eq!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&arwen_batch),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Paired batch fails closed when version != 1 or target slot missing.
        let mut bad_arwen = arwen_batch.clone();
        bad_arwen["source_target_counter_batch_version"] = json!(2);
        assert!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&bad_arwen),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        assert!(lower_place_counter_batch(&ctx_s, as_map(&arwen_batch), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Graveyard exile-cost batch (Scavenged Brawler shape).
        let brawler_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "graveyard_exile_cost_counter_batch_version": 1,
            "placements": [
                { "counter": "+1/+1", "amount": 4 },
                { "counter": "flying", "amount": 1 },
                { "counter": "vigilance", "amount": 1 },
                { "counter": "trample", "amount": 1 },
                { "counter": "lifelink", "amount": 1 }
            ]
        });
        assert_eq!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&brawler_batch),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 4,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Flying
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Vigilance
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Trample
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            np_card_program::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Adjacent rejects for graveyard_exile_cost_counter_batch_version.
        let mut bad_brawler_ver = brawler_batch.clone();
        bad_brawler_ver["graveyard_exile_cost_counter_batch_version"] = json!(2);
        assert!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&bad_brawler_ver),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        // Wrong active_zone (battlefield instead of graveyard).
        assert!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&brawler_batch),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        // Self card instead of $target.0.
        let mut bad_brawler_self = brawler_batch.clone();
        bad_brawler_self["card"] = json!("$source.zone_object");
        assert!(
            lower_place_counter_batch(&ctx_t, as_map(&bad_brawler_self), &[], &mut derivs, &crate::test_hooks()).is_err()
        );
        // Missing target slot.
        assert!(
            lower_place_counter_batch(&ctx_t, as_map(&brawler_batch), &[], &mut derivs, &crate::test_hooks()).is_err()
        );

        // Specialized extensions fail closed.
        let ozolith = json!({
            "op": "place_counter_batch",
            "card": "$source",
            "departure_counter_copy_snapshot": "$context.departure_counter_copy_snapshot"
        });
        assert!(lower_place_counter_batch(&ctx_s, as_map(&ozolith), &[], &mut derivs, &crate::test_hooks()).is_err());
    }

    #[test]
    fn place_counters_on_targets_accepts_exact_one_and_rejects_up_to_or_multi() {
        let one_exact = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 2,
            "maximum_targets": 1,
            "schema_version": 2
        });
        let exact_schema = Some(
            json!({ "categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"] }),
        );
        let (rec_ok, prog_ok) =
            make_ctx_data("resolve", "stack", exact_schema, vec![one_exact.clone()]);
        let base_ok = LoweringContext::new(&rec_ok, &prog_ok, 6);
        let ctx_ok = base_ok
            .for_ability(&prog_ok.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_ok,
                as_map(&one_exact),
                &[TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }
                }],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }
        );

        // up_to: 1 lowers to AddCountersToTargets with a single optional slot.
        let up_to_schema = Some(
            json!({ "categories": ["permanent"], "up_to": 1, "types_any": ["creature"], "zones": ["battlefield"] }),
        );
        let (rec_up, prog_up) =
            make_ctx_data("resolve", "stack", up_to_schema, vec![one_exact.clone()]);
        let base_up = LoweringContext::new(&rec_up, &prog_up, 6);
        let ctx_up = base_up
            .for_ability(&prog_up.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_up,
                as_map(&one_exact),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(2),
                up_to: Some(1),
                support_source_context: None,
                announced_target_count: false,
            }
        );

        // maximum_targets: 2 without up_to rejects a single lowered target slot.
        let mut two = one_exact.clone();
        two["maximum_targets"] = json!(2);
        assert!(
            lower_place_counters_on_targets(
                &ctx_ok,
                as_map(&two),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // maximum_targets: 2 with 2 lowered permanent slots lowers to AddCountersToTargets.
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_ok,
                as_map(&two),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(2),
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            }
        );

        // maximum_targets: 2 with split_two_counter_target_amount and support_source_context="spell".
        let mut two_split = two.clone();
        two_split["amount"] =
            json!({ "kind": "split_two_counter_target_amount", "schema_version": 1 });
        let spell_support_schema = Some(json!({
            "categories": ["permanent"],
            "count": 2,
            "support_source_context": "spell",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let (rec_sp, prog_sp) = make_ctx_data(
            "resolve",
            "stack",
            spell_support_schema,
            vec![two_split.clone()],
        );
        let base_sp = LoweringContext::new(&rec_sp, &prog_sp, 6);
        let ctx_sp = base_sp
            .for_ability(&prog_sp.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_sp,
                as_map(&two_split),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::SplitTwo,
                up_to: None,
                support_source_context: Some(SupportSourceContext::Spell),
                announced_target_count: false,
            }
        );

        // maximum_targets: 2 with up_to: 2 and only 1 lowered target slot fails closed.
        let up_to_two_schema = Some(json!({
            "categories": ["permanent"],
            "up_to": 2,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let (rec_u2, prog_u2) =
            make_ctx_data("resolve", "stack", up_to_two_schema, vec![two.clone()]);
        let base_u2 = LoweringContext::new(&rec_u2, &prog_u2, 6);
        let ctx_u2 = base_u2
            .for_ability(&prog_u2.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_place_counters_on_targets(
                &ctx_u2,
                as_map(&two),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
    }

    #[test]
    fn divided_counter_targets_require_the_exact_announced_group() {
        let mut derivs = Vec::new();
        let alloc_three = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "announced_three_counter_target_allocation", "schema_version": 1 },
            "maximum_targets": 3,
            "schema_version": 2
        });
        let alloc_three_schema = Some(json!({
            "groups": [{
                "categories": ["permanent"],
                "controller_relation": "you",
                "max": 3,
                "min": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            }],
            "target_counter_allocation": { "schema_version": 1, "total": 3 }
        }));
        // Ajani (activate/battlefield), Armament Dragon & Jade Seedstones (permanent.enter.self),
        // Revival of the Ancestors (saga.chapter.2).
        for (event, zone) in [
            ("activate", "battlefield"),
            ("permanent.enter.self", "battlefield"),
            ("saga.chapter.2", "battlefield"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                alloc_three_schema.clone(),
                vec![alloc_three.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let mut groups = np_lower_targets::targets::lower_target_groups(
                &ctx, alloc_three_schema.as_ref().unwrap(),
            ).unwrap();
            let lower = |raw: &Value, groups: &[TargetGroup]| lower_place_counters_on_targets_with_group(
                &ctx, as_map(raw), &[], groups, &mut Vec::new(), &crate::test_hooks());
            assert_eq!(lower(&alloc_three, &groups).unwrap(),
                Operation::DistributeCounters { kind: CounterKind::PlusOnePlusOne });
            let mut malformed = alloc_three.clone();
            malformed["amount"]["schema_version"] = json!(2);
            assert!(lower(&malformed, &groups).is_err());
            groups[0].division_spec = Some(
                np_card_program::artifacts::action_targets::TargetDivision::fixed_damage(3)
            );
            assert!(lower(&alloc_three, &groups).is_err());
            // The flat-target route must still reject a divided allocation.
            let err = lower_place_counters_on_targets(
                &ctx,
                as_map(&alloc_three),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap_err();
            assert!(
                err.message.contains("DistributeCounters"),
                "event={event} got: {}",
                err.message
            );
        }

        // Lathiel, the Bounteous Dawn (step.begin/battlefield, life_gained_counter_shares, up_to: true).
        let lathiel = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "life_gained_counter_shares", "schema_version": 1 },
            "maximum_targets": 0,
            "schema_version": 2
        });
        let lathiel_schema = Some(json!({
            "groups": [{
                "categories": ["permanent"],
                "exclude_source_incarnation": true,
                "max": 0,
                "min": 0,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            }],
            "target_counter_allocation": { "schema_version": 3, "total": null, "up_to": true }
        }));
        let (rec_l, prog_l) = make_ctx_data(
            "step.begin",
            "battlefield",
            lathiel_schema,
            vec![lathiel.clone()],
        );
        let base_l = LoweringContext::new(&rec_l, &prog_l, 6);
        let ctx_l = base_l
            .for_ability(&prog_l.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_l = lower_place_counters_on_targets(
            &ctx_l,
            as_map(&lathiel),
            &[TargetRequirement::Creature],
            &mut derivs, &crate::test_hooks())
        .unwrap_err();
        assert!(
            err_l.message.contains("LifeGainedThisTurn"),
            "got: {}",
            err_l.message
        );
    }

    #[test]
    fn support_after_optional_payment_keeps_the_declared_group() {
        let schema = json!({
            "categories": ["permanent"], "source_exclusion": true,
            "support_source_context": "permanent", "types_any": ["creature"],
            "up_to": 2, "zones": ["battlefield"]
        });
        let mut payment = json!({
            "op": "offer_optional_mana_payment", "player": "$controller",
            "cost": {"B":0,"C":0,"G":0,"GENERIC":3,"R":0,"U":0,"W":1},
            "effects": [{"op":"place_counters_on_targets", "amount":1, "cards":"$targets",
                         "counter":"+1/+1", "maximum_targets":2, "source":"$source"}]
        });
        let (rec, prog) = make_ctx_data("step.begin", "battlefield", Some(schema.clone()), vec![payment.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let op = lower_place_counters_on_targets(
            &ctx, as_map(&payment["effects"][0]), &[], &mut Vec::new(), &crate::test_hooks()).unwrap();
        assert!(matches!(op, Operation::AddCountersToTargets {
            targets, up_to: Some(2), support_source_context: Some(SupportSourceContext::Permanent), ..
        } if targets == [0, 1]));
        payment["effects"][0]["maximum_targets"] = json!(1);
        assert!(!nested_counter_target_group(&schema, &[payment]));
    }

    #[test]
    fn lowers_ranged_target_group_counters_and_enforces_three_slot_cap() {
        use np_card_program::artifacts::action_targets::TargetGroupId;

        let card = CardRecord {
            oracle_id: "card".to_string(),
            name: "Protection Magic".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let mut ability = AbilityIR {
            ability_id: "test:ab".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        ability.target_schema = Some(json!({
            "categories": ["permanent"],
            "types_any": ["creature"],
            "up_to": 3,
            "zones": ["battlefield"],
            "support_source_context": "permanent"
        }));
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let base = LoweringContext::new(&card, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let make_group = |count: TargetCount| TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Creature,
            count,
            division: None,
            division_spec: None,
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        };

        let node3 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "shield",
            "amount": 1,
            "maximum_targets": 3
        });
        assert_eq!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node3),
                &[],
                &[make_group(TargetCount::UpTo(3))],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2],
                kind: CounterKind::Shield,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(3),
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: false,
            }
        );

        let node2 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "split_two_counter_target_amount", "schema_version": 1 },
            "maximum_targets": 2
        });
        assert_eq!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node2),
                &[],
                &[make_group(TargetCount::Range {
                    minimum: 1,
                    maximum: 2
                })],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::SplitTwo,
                up_to: Some(2),
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: false,
            }
        );

        let node4 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 4
        });
        assert_eq!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node4),
                &[],
                &[make_group(TargetCount::UpTo(4))],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2, 3],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(4),
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: false,
            }
        );

        let node6 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 6
        });
        assert_eq!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node6),
                &[],
                &[make_group(TargetCount::UpTo(6))],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2, 3, 4, 5],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(6),
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: false,
            }
        );

        let node0 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 0
        });
        assert!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node0),
                &[],
                &[make_group(TargetCount::UpTo(0))],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        let node7 = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 7
        });
        assert!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node7),
                &[],
                &[make_group(TargetCount::UpTo(7))],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        assert!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node3),
                &[],
                &[make_group(TargetCount::UpTo(2))],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        assert!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node3),
                &[],
                &[make_group(TargetCount::Fixed(3))],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        assert!(
            lower_place_counters_on_targets_with_group(
                &ctx,
                as_map(&node3),
                &[TargetRequirement::Creature],
                &[make_group(TargetCount::UpTo(3))],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
    }

    #[test]
    fn place_counters_on_targets_admits_saga_cast_channel_object_alts_and_max_three() {
        let mut derivs = Vec::new();
        let one_exact = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 1,
            "schema_version": 2
        });
        let up_to_one = Some(json!({
            "categories": ["permanent"],
            "up_to": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));

        // Saga chapters (Oath of Eorl / Origin of Captain America) and spell.cast:stack (Petrifying Meddler).
        for (event, zone) in [
            ("saga.chapter.1", "battlefield"),
            ("saga.chapter.3", "battlefield"),
            ("spell.cast", "stack"),
        ] {
            let (rec, prog) = make_ctx_data(event, zone, up_to_one.clone(), vec![one_exact.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_place_counters_on_targets(
                    &ctx,
                    as_map(&one_exact),
                    &[TargetRequirement::Creature],
                    &mut derivs, &crate::test_hooks())
                .unwrap(),
                Operation::AddCountersToTargets {
                    targets: vec![0],
                    kind: CounterKind::PlusOnePlusOne,
                    count: MultiTargetCounterAmount::Fixed(1),
                    up_to: Some(1),
                    support_source_context: None,
                    announced_target_count: false,
                }
            );
        }

        // Malformed saga chapter events fail closed.
        for bad_event in ["saga.chapter.0", "saga.chapter.01", "saga.chapter.1_2"] {
            let (rec, prog) = make_ctx_data(
                bad_event,
                "battlefield",
                up_to_one.clone(),
                vec![one_exact.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_place_counters_on_targets(
                    &ctx,
                    as_map(&one_exact),
                    &[TargetRequirement::Creature],
                    &mut derivs, &crate::test_hooks())
                .is_err(),
                "expected {bad_event} to fail closed"
            );
        }

        // Channel activate:hand with max=2 (Jukai Preserver).
        let two_up = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 2
        });
        let up_to_two = Some(json!({
            "categories": ["permanent"],
            "up_to": 2,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let (rec_h, prog_h) = make_ctx_data("activate", "hand", up_to_two, vec![two_up.clone()]);
        let base_h = LoweringContext::new(&rec_h, &prog_h, 6);
        let ctx_h = base_h
            .for_ability(&prog_h.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_h,
                as_map(&two_up),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(2),
                support_source_context: None,
                announced_target_count: false,
            }
        );

        // ObjectAlternatives permanent target (Agonasaur Rex shape) accepted when all on battlefield.
        let (rec_r, prog_r) = make_ctx_data("resolve", "stack", up_to_one, vec![one_exact.clone()]);
        let base_r = LoweringContext::new(&rec_r, &prog_r, 6);
        let ctx_r = base_r
            .for_ability(&prog_r.abilities[0])
            .unwrap()
            .for_instruction(0);
        let bf_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["vehicle".to_string()],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert!(
            lower_place_counters_on_targets(&ctx_r, as_map(&one_exact), &[bf_alts], &mut derivs, &crate::test_hooks())
                .is_ok()
        );
        let mixed_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert!(
            lower_place_counters_on_targets(&ctx_r, as_map(&one_exact), &[mixed_alts], &mut derivs, &crate::test_hooks())
                .is_err()
        );

        // max_targets=3 with 3 permanent target slots lowers to AddCountersToTargets.
        let three_up = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": 3
        });
        let up_to_three = Some(json!({
            "categories": ["permanent"],
            "up_to": 3,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let (rec_3, prog_3) =
            make_ctx_data("creature.enter", "battlefield", up_to_three, vec![three_up.clone()]);
        let base_3 = LoweringContext::new(&rec_3, &prog_3, 6);
        let ctx_3 = base_3
            .for_ability(&prog_3.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_3,
                as_map(&three_up),
                &[
                    TargetRequirement::Creature,
                    TargetRequirement::Creature,
                    TargetRequirement::Creature,
                ],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(3),
                support_source_context: None,
                announced_target_count: false,
            }
        );
        // Reject when fewer than 3 target slots are lowered.
        assert!(
            lower_place_counters_on_targets(
                &ctx_3,
                as_map(&three_up),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
    }

    #[test]
    fn place_counters_on_targets_lowers_announced_selected_target_count_and_rejects_invalid() {
        let mut derivs = Vec::new();
        let any_number_schema = Some(json!({
            "categories": ["permanent"],
            "count_parameter": {
                "parameter": "any_number",
                "schema_version": 2,
                "selection": "up_to"
            },
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));

        // Nature's Panoply shape (resolve/stack, amount 1).
        let natures_panoply = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 1,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "announced_target_count": true,
            "schema_version": 2
        });
        let (rec_np, prog_np) = make_ctx_data(
            "resolve",
            "stack",
            any_number_schema.clone(),
            vec![natures_panoply.clone()],
        );
        let base_np = LoweringContext::new(&rec_np, &prog_np, 6);
        let ctx_np = base_np
            .for_ability(&prog_np.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&natures_panoply),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: None,
                support_source_context: None,
                announced_target_count: true,
            }
        );

        // Sweet-Gum Recluse shape (permanent.enter.self/battlefield, amount 3).
        let mut recluse = natures_panoply.clone();
        recluse["amount"] = json!(3);
        let mut recluse_schema = any_number_schema.clone().unwrap();
        recluse_schema["support_source_context"] = json!("permanent");
        let (rec_sg, prog_sg) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            Some(recluse_schema),
            vec![recluse.clone()],
        );
        let base_sg = LoweringContext::new(&rec_sg, &prog_sg, 6);
        let ctx_sg = base_sg
            .for_ability(&prog_sg.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_sg,
                as_map(&recluse),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .unwrap(),
            Operation::AddCountersToTargets {
                targets: vec![],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(3),
                up_to: None,
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: true,
            }
        );

        // Solidarity of Heroes dynamic amount fails closed.
        let mut solidarity = natures_panoply.clone();
        solidarity["amount"] =
            json!({ "kind": "existing_named_counter_count", "schema_version": 1 });
        assert!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&solidarity),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // Invalid maximum_targets kind or version fails closed.
        let mut bad_max = natures_panoply.clone();
        bad_max["maximum_targets"] = json!({ "kind": "cast_x_effect_amount", "schema_version": 1 });
        assert!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&bad_max),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // Invalid cards binding or schema_version fails closed.
        let mut bad_cards = natures_panoply.clone();
        bad_cards["cards"] = json!("$target_group.clause_0");
        assert!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&bad_cards),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
        let mut bad_sv = natures_panoply.clone();
        bad_sv["schema_version"] = json!(1);
        assert!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&bad_sv),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // Empty or non-permanent target requirement fails closed.
        assert!(
            lower_place_counters_on_targets(&ctx_np, as_map(&natures_panoply), &[], &mut derivs, &crate::test_hooks())
                .is_err()
        );
        assert!(
            lower_place_counters_on_targets(
                &ctx_np,
                as_map(&natures_panoply),
                &[TargetRequirement::Player],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // Missing count_parameter on target_schema fails closed.
        let no_param_schema = Some(json!({
            "categories": ["permanent"],
            "up_to": 2,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        }));
        let (rec_no, prog_no) = make_ctx_data(
            "resolve",
            "stack",
            no_param_schema,
            vec![natures_panoply.clone()],
        );
        let base_no = LoweringContext::new(&rec_no, &prog_no, 6);
        let ctx_no = base_no
            .for_ability(&prog_no.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_place_counters_on_targets(
                &ctx_no,
                as_map(&natures_panoply),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
    }

    #[test]
    fn offer_graft_counter_movement_lowers_exact_envelope_and_fails_closed() {
        let valid = json!({
            "op": "offer_graft_counter_movement",
            "player": "$controller",
            "from_ref": "$source",
            "from_identity": "$context.source_logical_object_id",
            "to_ref": "$context.card",
            "to_identity": "$context.graft_recipient_identity"
        });
        let (rec, prog) =
            make_ctx_data("permanent.enter", "battlefield", None, vec![valid.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_offer_graft_counter_movement(&ctx, as_map(&valid), &[], &mut derivs).unwrap(),
            Operation::OfferGraftCounterMovement
        );

        // Schema v5 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_offer_graft_counter_movement(&ctx_v5, as_map(&valid), &[], &mut derivs).is_err()
        );

        // Non-empty targets fail closed.
        assert!(
            lower_offer_graft_counter_movement(
                &ctx,
                as_map(&valid),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Non-triggered ability fails closed.
        let (rec_res, prog_res) = make_ctx_data("resolve", "stack", None, vec![valid.clone()]);
        let base_res = LoweringContext::new(&rec_res, &prog_res, 6);
        let ctx_res = base_res
            .for_ability(&prog_res.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_offer_graft_counter_movement(&ctx_res, as_map(&valid), &[], &mut derivs).is_err()
        );

        // Wrong event fails closed.
        let (rec_dies, prog_dies) =
            make_ctx_data("permanent.dies", "battlefield", None, vec![valid.clone()]);
        let base_dies = LoweringContext::new(&rec_dies, &prog_dies, 6);
        let ctx_dies = base_dies
            .for_ability(&prog_dies.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_offer_graft_counter_movement(&ctx_dies, as_map(&valid), &[], &mut derivs)
                .is_err()
        );

        // Extra key or mutated binding fails closed.
        for bad in [
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$source",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$context.card",
                "to_identity": "$context.graft_recipient_identity",
                "extra": true
            }),
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$opponent",
                "from_ref": "$source",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$context.card",
                "to_identity": "$context.graft_recipient_identity"
            }),
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$target.0",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$context.card",
                "to_identity": "$context.graft_recipient_identity"
            }),
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$source",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$target.0",
                "to_identity": "$context.graft_recipient_identity"
            }),
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$source",
                "from_identity": "$context.other",
                "to_ref": "$context.card",
                "to_identity": "$context.graft_recipient_identity"
            }),
            json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$source",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$context.card",
                "to_identity": "$context.other"
            }),
        ] {
            assert!(
                lower_offer_graft_counter_movement(&ctx, as_map(&bad), &[], &mut derivs).is_err(),
                "expected failure for payload: {bad}"
            );
        }
    }
}
