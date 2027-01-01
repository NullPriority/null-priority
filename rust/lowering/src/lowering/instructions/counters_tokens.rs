//! Counter placement/removal (reuses `quantities::lower_counter_kind`: 21 fixed + 12 kw),
//! populate, token creation, Living Weapon, and created-token-fights lowering.

pub(crate) mod endure;
pub(crate) mod event_binding;
pub(crate) mod fabricate;
pub(crate) mod placement;
pub(crate) mod placement_counters;
pub(crate) mod placement_s01_remaining;
pub(crate) mod time_travel;
pub(crate) mod token_batch_tokens_ext;
pub(crate) mod transfer_counters;
pub(crate) mod transfer_s01_keywords;
pub(crate) mod transfer_s01_remaining;

pub(crate) mod adapt;
pub(crate) mod amass;
pub(crate) mod bolster;
pub(crate) mod sets;
pub(crate) mod support;
pub(crate) mod token_batch;
pub(crate) mod transfer;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{InvestigateCount, Operation, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::state::{PlayerCounterName, Zone};
use super::super::context::{
    LoweringContext,
    LoweringResult,
    as_u16,
    err,
    is_spell_source,
    req_field,
    str_field,
};
use super::super::predicates::lower_object_predicate_ext;
use super::super::targets::{is_creature_target_list, is_permanent_target_list};
use super::super::tokens::{
    extract_token_creation_options,
    is_token_copy_effect,
    lower_fixed_token,
    parse_create_token_then_counters_spec,
    parse_incubate_spec,
    register_token,
    validate_token_copy_effect,
};
use crate::lowering::tokens::copy_overrides_copy_spec_mishra::{
    CopySpecOrigin,
    merge_copy_spec_cleanup,
    parse_extended_copy_spec,
};
use super::lower_counter_kind;

use super::helpers::*;
use super::permanent_state::parse_regeneration;

pub(super) fn lower_investigate_sequential(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("investigate_sequential requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("investigate_sequential does not accept targets"));
    }
    let spec = token_batch_tokens_ext::parse_investigate_sequential(
        &Value::Object(map.clone()),
        ctx.schema_version,
    )?;
    let count = match spec.count {
        token_batch_tokens_ext::InvestigateCountSpec::Fixed { value } => {
            InvestigateCount::Amount {
                expr: AmountExpr::Fixed(i32::try_from(value).map_err(|_| {
                    err("investigate_sequential fixed count overflows i32")
                })?),
            }
        }
        token_batch_tokens_ext::InvestigateCountSpec::CommittedEventAmount {
            coefficient, ..
        } => {
            let base = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
            let expr = if coefficient == 1 {
                base
            } else {
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: AmountArithmetic {
                        multiplier: i32::try_from(coefficient).map_err(|_| {
                            err("investigate_sequential coefficient overflows i32")
                        })?,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                }
            };
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::CastX { coefficient, .. } => {
            let base = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
            let expr = if coefficient == 1 {
                base
            } else {
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: AmountArithmetic {
                        multiplier: i32::try_from(coefficient).map_err(|_| {
                            err("investigate_sequential coefficient overflows i32")
                        })?,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                }
            };
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::PublicQuery(pq) => {
            let expr = pq.lowered_expr.ok_or_else(|| {
                err("investigate_sequential public_query_effect_amount missing lowered AmountExpr")
            })?;
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::OpponentsWithLargerHands { .. } => {
            InvestigateCount::OpponentsWithLargerHands
        }
    };
    let clue_raw = serde_json::json!({
        "op": "create_token",
        "controller": "$controller",
        "name": "Clue",
        "quantity": 1,
        "characteristics": {
            "type_line": "Token Artifact \u{2014} Clue",
            "literal_token_name_version": 1,
            "activated_ability_profile": "two_sac_draw_card_v1",
            "display_text": "{2}, Sacrifice this token: Draw a card.",
        }
    });
    let clue_def = lower_fixed_token(ctx, &clue_raw)?;
    let clue_token = register_token(derivatives, clue_def);
    let op = Operation::InvestigateSequential { clue_token, count };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

pub(super) fn lower_populate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("populate requires schema version 6+"));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::Populate)
}

const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

const TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
    ("resolve", "stack"),
];

const ATTACH_TOKEN_CAPABILITIES: &[&str] = &[
    "trigger.keyword.living_weapon",
    "trigger.keyword.for_mirrodin",
    "trigger.keyword.job_select",
];

fn is_existing_named_counter_count(raw: &Value) -> bool {
    matches!(
        crate::lowering::quantities::counter_amount::parse_dynamic_counter_amount(raw),
        Ok(crate::lowering::quantities::counter_amount::DynamicCounterAmount::ExistingNamedCounterCount {
            schema_version: 1
        })
    )
}

pub(super) fn lower_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && map.len() == 5
        && map.contains_key("op")
        && map.contains_key("card")
        && map.contains_key("counter")
        && map.contains_key("amount")
        && map.contains_key("source")
        && let (Ok(ab), Ok(counter_name), Ok(card), Some(raw_amount)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            req_str(map, "card"),
            map.get("amount"),
        )
    {
        let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
        let is_saga_chapter =
            ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");
        let is_source_card = (card == "$source.zone_object" || card == "$source")
            && targets.is_empty()
            && (SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter);
        let target_slot = parse_target_slot_ref(card).filter(|slot| {
            targets.get(usize::from(*slot)).is_some_and(|req| {
                is_permanent_target_list(std::slice::from_ref(req))
                    || matches!(req, TargetRequirement::MentorAttackingCreature)
            }) && (TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
        });
        if is_source_card || target_slot.is_some() {
            if !is_source_card
                && is_existing_named_counter_count(raw_amount)
                && let Some(slot) = target_slot
            {
                let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
                return Ok(Operation::DoubleCountersOnTargets {
                    targets: vec![slot],
                    kind: Some(kind),
                    announced_target_count: false,
                });
            }
            let paid_slot =
                crate::lowering::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                    ctx, raw_amount,
                )?;
            return match crate::lowering::quantities::counter_amount::plan_add_counters_amount(
                raw_amount,
                paid_slot,
                None,
                counter_name,
                is_source_card,
                if is_source_card { None } else { target_slot },
                ctx.schema_version,
            ) {
                Ok(crate::lowering::quantities::counter_amount::DynamicCounterOpPlan::AddSourceCountersAmount {
                    kind,
                    amount,
                }) => {
                    if crate::lowering::quantities::counter_amount::contains_announced_x(&amount) {
                        require_announced_x(ctx)?;
                    }
                    Ok(Operation::AddSourceCountersAmount { kind, amount })
                }
                Ok(crate::lowering::quantities::counter_amount::DynamicCounterOpPlan::AddCountersAmount {
                    target,
                    kind,
                    amount,
                }) => {
                    if crate::lowering::quantities::counter_amount::contains_announced_x(&amount) {
                        require_announced_x(ctx)?;
                    }
                    Ok(Operation::AddCountersAmount {
                        target,
                        kind,
                        amount,
                    })
                }
                Ok(_) => Err(err("unexpected dynamic counter plan for place_counters")),
                Err(dyn_err) => Err(dyn_err),
            };
        }
    }
    match lower_place_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if ctx.schema_version >= 6
                && let Some(op) = try_lower_event_object_counters(ctx, map)?
            {
                return Ok(op);
            }
            crate::lowering::instructions::counters_tokens::placement_counters::lower_place_counters_w8(ctx, map, targets, derivatives)
                .map_err(|w8_err| if ctx.schema_version >= 6 { w8_err } else { existing_err })
        }
    }
}

fn try_lower_event_object_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::instruction::EventCounterBinding;

    if require_exact_keys(map, &["op", "card", "counter", "amount", "source"]).is_err()
        || str_field(map, "source") != Some("$source")
    {
        return Ok(None);
    }
    let Some(ab) = ctx.current_ability else {
        return Ok(None);
    };
    if ab.active_zone != "battlefield" {
        return Ok(None);
    }
    let binding = match (str_field(map, "card"), ab.event.as_str()) {
        (Some("$event.entry_object"), "creature.enter" | "permanent.enter") => {
            EventCounterBinding::EntryObject
        }
        (
            Some("$event.counter_object"),
            "creature.attacks"
            | "damage.dealt"
            | "permanent.turned_face_up"
            | "permanent.untap",
        ) => EventCounterBinding::CounterObject,
        (Some("$event.counter_object"), "damage.received") => {
            EventCounterBinding::DamageRecipientObject
        }
        _ => return Ok(None),
    };
    let count = req_positive_u32(map, "amount")?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    Ok(Some(Operation::AddEventObjectCounters {
        binding,
        kind,
        count,
    }))
}

fn lower_place_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::CounterKind;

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
    let is_saga_chapter = ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");
    if (card == "$source.zone_object" || card == "$source")
        && targets.is_empty()
        && (SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
    {
        return Ok(Operation::AddSourceCounters { kind, count });
    }
    if card == "$target.0"
        && (is_permanent_target_list(targets)
            || targets
                .first()
                .is_some_and(|first| is_permanent_target_list(std::slice::from_ref(first)))
            || matches!(targets, [TargetRequirement::MentorAttackingCreature]))
        && (TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
    {
        return Ok(Operation::AddCounters {
            target: 0,
            kind,
            count,
        });
    }
    Err(err(
        "place_counters lacks an admitted source/target binding or event frame",
    ))
}

pub(super) fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && map.len() == 5
        && map.contains_key("op")
        && map.contains_key("source")
        && map.contains_key("set")
        && map.contains_key("counter")
        && map.contains_key("amount")
        && let (Ok(_ab), Ok(counter_name), Some(raw_amount), Some(set)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            map.get("amount"),
            map.get("set").and_then(Value::as_object),
        )
        && set.len() == 4
        && set["target_controller"].is_null()
        && let Some(controller) = set
            .get("controller_relation")
            .and_then(Value::as_str)
            .and_then(|rel| match rel {
                "actor" => Some(ControllerRelation::ContextController),
                "any" => Some(ControllerRelation::Any),
                "opponents" => Some(ControllerRelation::Opponent),
                _ => None,
            })
        && let (Some(exclude_source), Some(query)) =
            (set.get("exclude_source").and_then(Value::as_bool), set.get("query"))
    {
        let predicate = lower_object_predicate_ext(
            query,
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(exclude_source),
            ctx.schema_version,
            true,
            true,
            false,
        )?;
        if is_existing_named_counter_count(raw_amount) {
            predicate
                .validate()
                .map_err(|e| err(e.to_string()))?;
            if predicate.zones.as_slice() != [Zone::Battlefield] {
                return Err(err(
                    "place_counters_on_set doubling predicate must restrict to Zone::Battlefield",
                ));
            }
            let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
            return Ok(Operation::DoubleCountersOnSet { predicate, kind });
        }
        let paid_slot =
            crate::lowering::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                ctx, raw_amount,
            )?;
        return match crate::lowering::quantities::counter_amount::plan_place_counters_on_set_amount(
            raw_amount,
            paid_slot,
            None,
            predicate,
            counter_name,
            ctx.schema_version,
        ) {
            Ok(crate::lowering::quantities::counter_amount::DynamicCounterOpPlan::PlaceCountersOnSetAmount {
                predicate,
                kind,
                amount,
            }) => Ok(Operation::PlaceCountersOnSetAmount {
                predicate,
                kind,
                amount,
            }),
            Ok(_) => Err(err("unexpected dynamic counter plan for place_counters_on_set")),
            Err(dyn_err) => Err(dyn_err),
        };
    }
    match lower_place_counters_on_set_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            sets::lower_place_counters_on_set(ctx, map, targets, derivatives)
                .map_err(|w9_err| if ctx.schema_version >= 6 { w9_err } else { existing_err })
        }
    }
}

fn lower_place_counters_on_set_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_counters_on_set requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "set", "counter", "amount"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_set requires `$source` binding"));
    }
    let count = req_positive_u32(map, "amount")?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("place_counters_on_set `set` must be an object"))?;
    require_exact_keys(
        set,
        &[
            "controller_relation",
            "exclude_source",
            "query",
            "target_controller",
        ],
    )?;
    if !set["target_controller"].is_null() {
        return Err(err(
            "place_counters_on_set does not support target_controller binding",
        ));
    }
    let controller = match req_str(set, "controller_relation")? {
        "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        other => {
            return Err(err(format!(
                "place_counters_on_set has unsupported controller_relation `{other}`"
            )));
        }
    };
    let exclude_source = req_bool(set, "exclude_source")?;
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
    Ok(Operation::PlaceCountersOnSet {
        predicate,
        kind,
        count,
    })
}

pub(super) fn lower_place_player_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && let (Ok(_ab), Ok(counter_str), Ok(subjects), Some(raw_amount)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            req_str(map, "subjects"),
            map.get("amount"),
        )
    {
        let counter = match counter_str {
            "poison" => Some(PlayerCounterName::poison()),
            "energy" => Some(PlayerCounterName::energy()),
            "experience" => Some(PlayerCounterName::experience()),
            "rad" => Some(PlayerCounterName::rad()),
            "ticket" => Some(PlayerCounterName::ticket()),
            _ => None,
        };
        let has_rad_version =
            counter_str == "rad" && map.contains_key("rad_producer_version");
        let rad_ok = !has_rad_version || as_u16(&map["rad_producer_version"]) == Some(1);
        let recipient = if rad_ok {
            match subjects {
                "controller" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::Controller)
                }
                "each-opponent" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::Opponents)
                }
                "each-player" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::AllPlayers)
                }
                "target" => {
                    let expected = if has_rad_version { 7 } else { 6 };
                    (map.len() == expected
                        && str_field(map, "target") == Some("$target.0")
                        && matches!(
                            targets,
                            [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                        ))
                    .then_some(RecipientRef::AnnouncedTarget { slot: 0 })
                }
                _ => None,
            }
        } else {
            None
        };
        if let (Some(counter), Some(recipient)) = (counter, recipient) {
            let paid_slot =
                crate::lowering::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                    ctx, raw_amount,
                )?;
            return match crate::lowering::quantities::counter_amount::plan_place_player_counters_amount(
                raw_amount,
                paid_slot,
                None,
                recipient,
                counter,
                ctx.schema_version,
            ) {
                Ok(crate::lowering::quantities::counter_amount::DynamicCounterOpPlan::PlacePlayerCountersAmount {
                    recipient,
                    counter,
                    amount,
                }) => Ok(Operation::PlacePlayerCountersAmount {
                    recipient,
                    counter,
                    amount,
                }),
                Ok(_) => Err(err("unexpected dynamic counter plan for place_player_counters")),
                Err(dyn_err) => Err(dyn_err),
            };
        }
    }
    match lower_place_player_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            sets::lower_place_player_counters(ctx, map, targets, derivatives)
                .map_err(|w9_err| if ctx.schema_version >= 6 { w9_err } else { existing_err })
        }
    }
}

fn lower_place_player_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_player_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_player_counters requires `$source` binding"));
    }
    let counter = match req_str(map, "counter")? {
        "poison" => PlayerCounterName::poison(),
        "energy" => PlayerCounterName::energy(),
        "experience" => PlayerCounterName::experience(),
        "rad" => PlayerCounterName::rad(),
        "ticket" => PlayerCounterName::ticket(),
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported counter `{other}`"
            )));
        }
    };
    let has_rad_version = counter.as_str() == "rad" && map.contains_key("rad_producer_version");
    if has_rad_version && as_u16(&map["rad_producer_version"]) != Some(1) {
        return Err(err("place_player_counters rad_producer_version must be 1"));
    }
    let amount = req_positive_u32(map, "amount")?;
    let recipient = match req_str(map, "subjects")? {
        "controller" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Controller
        }
        "each-opponent" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Opponents
        }
        "each-player" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::AllPlayers
        }
        "target" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "target",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "target"],
                )?;
            }
            if str_field(map, "target") != Some("$target.0")
                || !matches!(
                    targets,
                    [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                )
            {
                return Err(err(
                    "place_player_counters target requires `$target.0` bound to a player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported subjects `{other}`"
            )));
        }
    };
    Ok(Operation::PlacePlayerCounters {
        recipient,
        counter,
        amount,
    })
}

pub(super) fn lower_remove_all_counters(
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
        return Err(err(
            "remove_all_counters lacks counter.removal.all_effect capability",
        ));
    }
    if str_field(map, "source") != Some("$source") || !targets.is_empty() {
        return Err(err(
            "remove_all_counters requires untargeted `$source` binding",
        ));
    }

    // Named counter sweep (e.g. Oblivion Stone ab2: counter = "fate").
    if map.contains_key("all_permanents_named_version") {
        require_exact_keys(
            map,
            &["op", "source", "all_permanents_named_version", "counter"],
        )?;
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
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        false,
    )?;
    Ok(Operation::RemoveAllCounters {
        predicate,
        counter: None,
    })
}

pub(super) fn lower_create_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Copy-token creation (V6): {"op": "create_token", "controller": "$controller",
    // "quantity": <int|expr>, "copy_of": "$target.0", [tapped, attacking, cleanup]}.
    if is_token_copy_effect(map) {
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        let copy_of = validate_token_copy_effect(&normalized)?;
        if copy_of != "$target.0" {
            return Err(err(format!(
                "copy-token `copy_of` must be `$target.0`, got `{copy_of}`"
            )));
        }
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        });
    }

    // Extended `copy_spec` token copy (V6): supports schema_version 1/6/9,
    // source/target/graveyard_target origins, closed CR 707.9 exceptions, and temporary keywords.
    if map.contains_key("copy_spec") {
        // Wave 8: origin-aware arity (unlocks `CopySpecOrigin::Source` with 0 targets).
        // Preserve existing dynamic `quantity` object support for targeted copies.
        if !map.get("quantity").is_some_and(Value::is_object) {
            return crate::lowering::tokens::copy_source::lower_create_token_copy_spec(
                ctx,
                map,
                targets,
                derivatives,
            );
        }
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, opt_cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        require_exact_keys(&normalized, &["op", "controller", "quantity", "copy_spec"])?;
        if str_field(&normalized, "controller") != Some("$controller") {
            return Err(err("copy-token `copy_spec` requires `$controller`"));
        }
        let parsed = parse_extended_copy_spec(&normalized["copy_spec"])?;
        let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.cleanup)?;
        let keyword_duration = parsed.effective_keyword_duration();
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: parsed.origin,
            copy_exception: parsed.copy_exception,
            temporary_keywords: parsed.temporary_keywords,
            keyword_duration,
        });
    }

    // Target-controller token result (e.g. following destroy or V6 exile_permanent on $target.0).
    let (recipient, strip_target_key) = if let Some(ctrl_obj) =
        map.get("controller").and_then(Value::as_object)
    {
        if ctx.schema_version < 3
            || !is_target_info_ref(ctrl_obj, "target_controller_information")
            || !is_permanent_target_list(targets)
            || !ctx.has_capability("resolution.target_controller_information")
        {
            return Err(err(
                "target-controller token lacks proved controller binding",
            ));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx == 0 || idx >= ability.effects.len() {
            return Err(err("target-controller token lacks preceding removal"));
        }
        let prefix = ability.effects[idx - 1]
            .as_object()
            .ok_or_else(|| err("preceding instruction must be an object"))?;
        let after_destroy = str_field(prefix, "op") == Some("destroy")
            && str_field(prefix, "card") == Some("$target.0");
        let after_exile =
            ctx.schema_version >= 6 && is_exile_permanent_target0(&ability.effects[idx - 1]);
        if !after_destroy && !after_exile {
            return Err(err(
                "target-controller token lacks preceding destroy or V6 exile_permanent on `$target.0`",
            ));
        }
        if after_destroy {
            let _ = parse_regeneration(prefix)?;
        }
        (Some(RecipientRef::TargetController { slot: 0 }), false)
    } else if ctx.schema_version >= 6
        && str_field(map, "controller") == Some("$target.current_controller.0")
    {
        if targets.len() != 1 {
            return Err(err("target-controller token requires exactly one target"));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx >= ability.effects.len() {
            return Err(err(
                "target-controller token instruction index out of bounds",
            ));
        }
        // Inside `resolve_stack_counter_followup` / `counter_stack_followup` child body:
        // the enclosing effect at `idx` is the stack-counter op on `$target.0`.
        let inside_counter_followup = ctx.instruction_child_depth > 0
            && ability.effects[idx].as_object().is_some_and(|parent| {
                matches!(
                    str_field(parent, "op"),
                    Some(
                        "resolve_stack_counter_followup"
                            | "counter_stack_followup"
                            | "counter_spell"
                    )
                ) && (str_field(parent, "stack") == Some("$target.0")
                    || str_field(parent, "target") == Some("$target.0"))
            });
        // Or flat sequence immediately following a stack-counter or permanent-removal op on `$target.0`.
        let after_removal_or_counter = idx > 0
            && ability.effects[idx - 1].as_object().is_some_and(|prefix| {
                let is_counter = str_field(prefix, "op") == Some("counter_stack_target")
                    && str_field(prefix, "stack") == Some("$target.0");
                let is_destroy = str_field(prefix, "op") == Some("destroy")
                    && str_field(prefix, "card") == Some("$target.0");
                let is_exile = is_exile_permanent_target0(&ability.effects[idx - 1]);
                is_counter || is_destroy || is_exile
            });
        if !inside_counter_followup && !after_removal_or_counter {
            return Err(err(
                "target-controller token `$target.current_controller.0` lacks stack-counter or permanent-removal op on `$target.0`",
            ));
        }
        if !inside_counter_followup {
            if let Some(prefix) = ability.effects[idx - 1].as_object() {
                if str_field(prefix, "op") == Some("destroy") {
                    let _ = parse_regeneration(prefix)?;
                }
            }
        }
        (Some(RecipientRef::TargetController { slot: 0 }), false)
    } else if let Some((slot, from_target_key)) = (ctx.schema_version >= 6)
        .then(|| {
            if let Some(slot) = str_field(map, "controller").and_then(parse_target_slot_ref) {
                Some((slot, false))
            } else if !map.contains_key("controller") {
                str_field(map, "target")
                    .and_then(parse_target_slot_ref)
                    .map(|slot| (slot, true))
            } else {
                None
            }
        })
        .flatten()
    {
        if !matches!(
            targets.get(usize::from(slot)),
            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        ) {
            return Err(err(
                "targeted create_token requires a declared player or opponent target",
            ));
        }
        (Some(RecipientRef::AnnouncedTarget { slot }), from_target_key)
    } else {
        if !targets.is_empty() {
            let multi_independent = ctx.schema_version >= 6
                && str_field(map, "controller") == Some("$controller")
                && (ctx
                    .current_ability
                    .is_some_and(|ab| ab.effects.len() > 1 || ctx.instruction_child_depth > 0)
                    || (ctx.current_mode.is_some()
                        && ctx.current_instruction_index.is_some_and(|idx| idx > 0)))
                && !json_mentions_target(map);
            if !multi_independent {
                return Err(err("controller create_token does not accept targets"));
            }
        }
        (None, false)
    };

    // Normalize controller to "$controller" when deriving the token definition.
    let mut normalized = map.clone();
    if recipient.is_some() {
        if strip_target_key {
            normalized.remove("target");
        }
        normalized.insert(
            "controller".to_owned(),
            Value::String("$controller".to_owned()),
        );
    }

    // Attack-this-combat token creation (V5+).
    if ctx.schema_version >= 5
        && (map.contains_key("created_token_attack_this_combat")
            || map.contains_key("created_token_haste_version"))
    {
        let ability = require_ability(ctx)?;
        let condition_ok = ability.event_condition.as_ref().is_none_or(|cond| {
            cond == &serde_json::json!({
                "all": [
                    { "field": "player", "op": "eq", "value": "$source.controller" },
                    { "field": "step", "op": "eq", "value": "beginning_combat" },
                ]
            })
        });
        if map.get("created_token_attack_this_combat").and_then(as_u16) != Some(1)
            || map.get("created_token_haste_version").and_then(as_u16) != Some(1)
            || map.get("quantity").and_then(as_u16) != Some(1)
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || !condition_ok
            || !has_all_caps(
                ctx,
                &[
                    "token.creation.fixed_attack_this_combat",
                    "token.creation.fixed_temporary_haste",
                ],
            )
        {
            return Err(err(
                "attack-this-combat token lacks exact beginning-combat frame",
            ));
        }
        normalized.remove("created_token_attack_this_combat");
        normalized.remove("created_token_haste_version");
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAttackThisCombat { token });
    }

    // Extract operation-level entry/cleanup options (`tapped`, `attacking`, `cleanup`).
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;

    // Dynamic power/toughness AmountExpr objects (V6+) lowered onto
    // `Operation::CreateTokenDynamicPT`, using placeholder "0" on TokenDefinition.
    let mut power_expr = None;
    let mut toughness_expr = None;
    if let Some(chars) = normalized
        .get_mut("characteristics")
        .and_then(Value::as_object_mut)
    {
        if let Some(val) = chars.get("power").filter(|v| v.is_object()).cloned() {
            if ctx.schema_version < 6 {
                return Err(err("dynamic token power requires schema version 6+"));
            }
            power_expr = Some(super::damage_life::life_changes::lower_dynamic_amount(
                ctx,
                targets,
                &val,
                "token.characteristics.power",
            )?);
            chars.insert("power".to_owned(), Value::String("0".to_owned()));
        }
        if let Some(val) = chars.get("toughness").filter(|v| v.is_object()).cloned() {
            if ctx.schema_version < 6 {
                return Err(err("dynamic token toughness requires schema version 6+"));
            }
            toughness_expr = Some(super::damage_life::life_changes::lower_dynamic_amount(
                ctx,
                targets,
                &val,
                "token.characteristics.toughness",
            )?);
            chars.insert("toughness".to_owned(), Value::String("0".to_owned()));
        }
    }

    // Dynamic quantity token creation (V3+).
    let quantity_val = req_field(map, "quantity")?;
    if quantity_val.is_object() {
        if ctx.schema_version < 3 {
            return Err(err("dynamic token quantity requires schema version 3+"));
        }
        let amount = lower_batch_amount(ctx, quantity_val, "quantity")?;
        normalized.insert("quantity".to_owned(), Value::from(1));
        let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        if power_expr.is_some() || toughness_expr.is_some() {
            return Ok(Operation::CreateTokenDynamicPT {
                token,
                amount,
                power_expr,
                toughness_expr,
                recipient,
                tapped,
                attacking,
                cleanup,
            });
        }
        return Ok(Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        });
    }

    // Fixed creature, artifact creature (Germ), or predefined ability token
    // (Treasure, Gold, Food, Clue, Map, Shard).
    let count = quantity_val
        .as_u64()
        .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
        .ok_or_else(|| err("create_token quantity must be a positive u32"))?;
    let token_def = lower_fixed_token(ctx, &Value::Object(normalized))?;
    let token = register_token(derivatives, token_def);
    if power_expr.is_some() || toughness_expr.is_some() {
        let count_i32 = i32::try_from(count)
            .map_err(|_| err("create_token quantity exceeds i32 range"))?;
        return Ok(Operation::CreateTokenDynamicPT {
            token,
            amount: AmountExpr::Fixed(count_i32),
            power_expr,
            toughness_expr,
            recipient,
            tapped,
            attacking,
            cleanup,
        });
    }
    Ok(Operation::CreateToken {
        token,
        count,
        recipient,
        tapped,
        attacking,
        cleanup,
    })
}

fn is_attachable_equipment_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = super::super::input::parse_type_line(&face.type_line);
    let has_equip_subtype = subtypes.iter().any(|s| s == "equipment")
        && !subtypes.iter().any(|s| s == "aura" || s == "fortification");
    let is_equipment = types.len() == 1 && types[0] == "artifact" && has_equip_subtype;
    let is_reconfigure = ctx.schema_version >= 6
        && types.iter().any(|t| t == "artifact")
        && types.iter().any(|t| t == "creature")
        && has_equip_subtype;
    is_equipment || is_reconfigure
}

pub(super) fn lower_living_weapon(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
    {
        return Err(err(
            "create_token_then_attach_source requires V6 untargeted self-entry trigger",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "token",
            "token_mechanics",
        ],
    )?;
    let has_attach_keyword = ATTACH_TOKEN_CAPABILITIES
        .iter()
        .any(|cap| ctx.has_capability(cap));
    let is_plain_equipment_etb_token = !has_attach_keyword
        && ctx.schema_version >= 6
        && is_attachable_equipment_face(ctx)
        && ctx.has_capability("trigger.event.normalized_zone_change")
        && ctx.has_capability("trigger.placement.apnap");
    if as_u16(&map["schema_version"]) != Some(1)
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "controller") != Some("$controller")
        || !has_all_caps(
            ctx,
            &[
                "attachment.action.fixed_source",
                "token.creation.fixed_definition",
            ],
        )
        || !(has_attach_keyword || is_plain_equipment_etb_token)
    {
        return Err(err(
            "Living Weapon / For Mirrodin! / Job Select lacks its exact source or capabilities",
        ));
    }
    let extra_mechanics: Vec<&str> = if has_attach_keyword {
        if !is_single_str_array(&map["token_mechanics"], "cr-111-tokens") {
            return Err(err(
                "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
            ));
        }
        Vec::new()
    } else {
        let mechanics = map["token_mechanics"].as_array().ok_or_else(|| {
            err("Equipment token-entry trigger requires an array of token_mechanics")
        })?;
        let mut names = Vec::with_capacity(mechanics.len());
        let mut has_cr_111 = false;
        for entry in mechanics {
            let name = entry
                .as_str()
                .ok_or_else(|| err("Equipment token_mechanics entry must be a string"))?;
            if name == "cr-111-tokens" {
                has_cr_111 = true;
            } else {
                names.push(name);
            }
        }
        if !has_cr_111 {
            return Err(err(
                "Equipment token-entry trigger requires cr-111-tokens in token_mechanics",
            ));
        }
        names
    };
    let token_obj = map["token"]
        .as_object()
        .ok_or_else(|| err("Living Weapon token must be an object"))?;
    if as_u16(&token_obj["quantity"]) != Some(1)
        || str_field(token_obj, "controller") != Some("$controller")
    {
        return Err(err("Living Weapon requires one controller-owned token"));
    }
    let token_ctx = match ctx.current_instruction_index {
        Some(_) => *ctx,
        None => ctx.for_instruction(0),
    };
    let token_def = lower_fixed_token(&token_ctx, &map["token"])?;
    for mechanic in extra_mechanics {
        let covered = token_def.keywords.iter().any(|kw| {
            let label = kw.label();
            label.eq_ignore_ascii_case(mechanic)
                || label.to_ascii_lowercase().replace(' ', "-") == mechanic
        });
        if !covered {
            return Err(err(format!(
                "Equipment token-entry trigger token_mechanics entry {mechanic:?} is not represented on the lowered token"
            )));
        }
    }
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenThenAttachSource { token })
}

pub(super) fn lower_created_token_fights(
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
        return Err(err(
            "created_token_fights requires one untargeted V6 resolving spell",
        ));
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
        return Err(err(
            "created_token_fights lacks required version or capabilities",
        ));
    }
    let token_spec = map["token"]
        .as_object()
        .ok_or_else(|| err("created_token_fights token must be an object"))?;
    require_exact_keys(token_spec, &["name", "characteristics"])?;
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert(
        "controller".to_owned(),
        Value::String("$controller".to_owned()),
    );
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("name".to_owned(), token_spec["name"].clone());
    synth.insert(
        "characteristics".to_owned(),
        token_spec["characteristics"].clone(),
    );
    let token_def = lower_fixed_token(ctx, &Value::Object(synth))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenFightOpponents { token })
}

pub(super) fn lower_incubate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("incubate requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("incubate does not accept targets"));
    }
    let spec = parse_incubate_spec(&Value::Object(map.clone()), ctx.schema_version)?;
    if matches!(spec.amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err("incubate amount must be positive"));
    }
    let op = Operation::Incubate {
        amount: spec.amount,
        repetitions: spec.repetitions,
    };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

pub(super) fn lower_create_token_then_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "create_token_then_counters requires schema version 6+",
        ));
    }
    let spec = parse_create_token_then_counters_spec(ctx, &Value::Object(map.clone()))?;
    if matches!(spec.amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err(
            "create_token_then_counters counter amount must be positive",
        ));
    }
    if !spec.token.validate_for_pack(6) {
        return Err(err(
            "create_token_then_counters token definition failed v6 validation",
        ));
    }
    let _ = register_token(derivatives, spec.token.clone());
    let op = Operation::CreateTokenThenCounters {
        token: spec.token,
        amount: spec.amount,
    };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

#[cfg(test)]
mod monstrosity_tests {
    use _np_rules_native::game::artifacts::instruction::Operation;
    use serde_json::json;

    use crate::lowering::context::LoweringContext;

    use super::adapt::lower_adapt;
    use super::support::{as_map, make_ctx_data};

    #[test]
    fn monstrosity_lowers_fixed_amounts_and_rejects_invalid_or_dynamic() {
        let fixed = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", None, vec![fixed.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_adapt(&ctx, as_map(&fixed), &[], &mut derivs).unwrap(),
            Operation::Monstrosity { amount: 3 }
        );

        let large = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 10
        });
        assert_eq!(
            lower_adapt(&ctx, as_map(&large), &[], &mut derivs).unwrap(),
            Operation::Monstrosity { amount: 10 }
        );

        // Zero amount fails closed.
        let zero = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 0
        });
        assert!(lower_adapt(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Dynamic public_query_effect_amount (e.g. Maester Seymour) still fails closed.
        let dynamic = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "front:front:n2:quantity:x:controlled-creature-counter-monstrosity",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 2
            }
        });
        assert!(lower_adapt(&ctx, as_map(&dynamic), &[], &mut derivs).is_err());

        // Schema v5 rejects monstrosity.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_adapt(&ctx_v5, as_map(&fixed), &[], &mut derivs).is_err());
    }

    #[test]
    fn create_token_then_counters_lowers_v6_registers_derivative_and_fails_closed() {
        let fixed = json!({
            "op": "create_token_then_counters",
            "controller": "$controller",
            "source": "$source",
            "amount": 3,
            "schema_version": 1,
            "token_mechanics": ["cr-111-tokens"],
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Fractal Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Fractal",
                    "colors": ["U", "G"],
                    "power": "0",
                    "toughness": "0",
                    "literal_token_name_version": 1
                }
            }
        });
        let (rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![fixed.clone()]);
        prog.abilities[0]
            .capability_dependencies
            .push("token.creation.fixed_definition".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let op = super::lower_create_token_then_counters(&ctx, as_map(&fixed), &[], &mut derivs)
            .expect("v6 create_token_then_counters should lower");
        match op {
            Operation::CreateTokenThenCounters { token, amount } => {
                assert_eq!(amount, _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(3));
                assert_eq!(token.subtypes, vec!["fractal".to_string()]);
                assert_eq!(derivs.len(), 1);
                assert_eq!(derivs[0].id, token.id);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Zero counter amount fails closed.
        let mut zero = fixed.clone();
        zero["amount"] = json!(0);
        let mut zero_derivs = Vec::new();
        assert!(super::lower_create_token_then_counters(&ctx, as_map(&zero), &[], &mut zero_derivs).is_err());
        assert!(zero_derivs.is_empty());

        // Schema v5 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut v5_derivs = Vec::new();
        assert!(super::lower_create_token_then_counters(&ctx_v5, as_map(&fixed), &[], &mut v5_derivs).is_err());
        assert!(v5_derivs.is_empty());
    }
}
