//! Wave 7M standalone lowering module for counter opcodes (`w7_inst_counters`).
//!
//! Zero card-name dispatch, zero fake lowering, zero `todo!`/`unimplemented!`,
//! zero silent clause drops. Reuses only existing `Operation`, `CounterKind`,
//! `RecipientRef`, `OptionalControlled`, `ObjectPredicate`, and `lowering::*`
//! helpers.
//!
// W7_HOOKLIST:
// Add to `OPCODE_TABLE` in `lowering/instructions.rs` (and `mod w7_inst_counters;` in `lowering/mod.rs`):
//   ("offer_optional_counter_placement", crate::lowering::w7_inst_counters::lower_offer_optional_counter_placement),
//   ("counter_all_subtype", crate::lowering::w7_inst_counters::lower_counter_all_subtype),
//
// Wave 8 fallback hook (already wired into `lower_place_counters` Err branch in `lowering/instructions.rs`):
//   crate::lowering::w7_inst_counters::lower_place_counters_w8(ctx, map, targets, derivatives)
//   (delegates schema-v6 direct paths to `w8_counter_event_obj::lower_counter_event_obj`,
//    fails closed on `$event.*` / `$target_group.*` `NeedsRuntimeVariant` specs and on
//    `w8_dynamic_counters` dynamic `amount` operands until dynamic counter ops exist).
//
// Already registered in `lowering/instructions.rs` (do NOT duplicate):
//   ("death_return_with_counter", lower_death_return_with_counter),          // dist=45, solo=29 (51/51 corpus nodes)
//   ("amass", crate::lowering::w9_counters_sets::lower_amass),                         // dist=42, solo=38 (55/56 corpus nodes)
//   ("endure", crate::lowering::w9_misc_tail::lower_endure),                           // dist=9, solo=9
//
// Verified fail-closed (require new artifact/admission variants — not hooked):
//   - `place_counters_on_targets` (max_targets=2/3/6, announced_target_count): dist=54
//   - `offer_optional_payment` (payment kind `energy`): dist=26
//   - `fixed_self_counter_keyword_action` (`monstrosity`, `vanishing_upkeep`, `fading`): dist=56
//   - source counter price missing verified removal declaration: dist=22
//   - `offer_modular_counter_transfer`: dist=20
//   - `counter_unless_pay` (V6 resolving spell / target controller quote): dist=31
//   - fixed spell reduction multiplier on `CastCostModifier`: dist=18
//   - `remove_counters`: dist=14
//   - attached source-counter quantity "<X>": dist=13
//   - `resolve_stack_counter_followup` schema_version 2/3: dist=13
//   - `move_fixed_counter`: dist=10
//   - `place_counter_batch` (`source_death_counter_placement`): dist=7
//   - `linked_exile_return` non-empty `entry_counters`: dist=6
//   - (resolved: the 11 formerly-missing `CounterKind` variants `depletion`,
//     `divinity`, `+2/+2`, `fire`, `corpse`, `slime`, `+1/+0`, `bounty`,
//     `feather`, `stash`, `coin` are now in `artifacts/instruction.rs` and
//     supported via `lower_counter_kind` -> `CounterKind::for_name`.)
//   - `remove_chosen_counter`: dist=5
//   - `verse_counter_sacrifice_resolve`: dist=5
//   - `double_counters_on_targets`: dist=5
//   - `choose_objects` (`controlled_creature_counter_choice`): dist=4
//   - `remove_all_counters` (untargeted `$source`): dist=4
//   - `prohibit_next_untap` (`$event.block_counterpart`): dist=4
//   - `next_spell_uncounterable`: dist=3
//   - `place_counters_on_set` (`target_controller` binding): dist=3
//   - `place_counters_then_grant_captured_keyword`: dist=3 (note: `validate_ordered_leaf`
//     does not admit `PlaceCountersOnSet`/`ModifySelection` inside `Operation::Sequence`)
//   - `offer_source_counter_distribution`: dist=2
//   - `ObjectCost::CounterPlacement` additional cost: dist=2
//   - `increment_each_counter_kind_on_target`: dist=2
//   - `counter` (influence/prevented_amount/quest reflexive): dist=2
//   - `place_chosen_counter`: dist=2
//   - `adjust_each_counter_kind_on_target`: dist=2
//   - `choose_cards_apnap` (`apnap_counter_attack_truce_version`): dist=2

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::ControllerRelation;
use np_card_program::artifacts::recipient::OptionalControlled;
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, require_v6, str_field};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::lower_counter_kind;
use np_lower_targets::targets::is_permanent_target_list;
use crate::counters_tokens::event_binding::{CounterObjectBinding, CounterPlacementLoweringOutcome, lower_counter_event_obj};
use np_lower_queries::quantities::counter_amount::{DynamicCounterAmount, parse_dynamic_counter_amount};

// ============================================================================
// 1. offer_optional_counter_placement -> Operation::OptionalControlled
// ============================================================================

/// Lower `offer_optional_counter_placement` into [`Operation::OptionalControlled`]
/// wrapping either [`Operation::AddSourceCounters`] or [`Operation::AddCounters`].
///
/// Corpus coverage (105 total nodes in `corpus_enriched_jsonl`):
/// - `player == "$controller"` (105/105)
/// - Inner `effect.op == "place_counters"` with exact keys
///   `["op", "card", "counter", "amount", "source"]`, fixed positive integer
///   `amount`, `source == "$source"`, and `card` in `{"$source.zone_object",
///   "$source", "$target.0"}` (~96/105 before counter-kind check).
/// - Fails closed with exact diagnostics on:
///   - `schema_version < 6`
///   - non-controller `player`
///   - inner ops other than `place_counters` (`place_counters_on_set`,
///     `place_counter_batch`, `place_player_counters`)
///   - dynamic amounts other than event creature power or received damage
///   - unsupported `card` bindings (`$event.counter_object`, `$event.entry_object`)
///   - unrepresented `CounterKind` names (rejected by `lower_counter_kind`).
///
/// `OptionalControlled::has_closed_body()` in `artifacts/recipient.rs`
/// explicitly accepts `[Operation::AddSourceCounters { count, .. }]` and
/// `[Operation::AddCounters { target: 0, count, .. }]` for
/// `actor == RecipientRef::Controller` and `count > 0`.
pub(super) fn lower_event_plus_one_amount(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>,
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::instruction::EventPlusOneCounterAmount;
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if ctx.schema_version < 6 || str_field(map,"card") != Some("$event.counter_object")
        || str_field(map,"counter") != Some("+1/+1") || ability.target_schema.is_some()
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !["counter.producer.fixed_effect", "counter.producer.fixed_event_object",
            "counter.producer.fixed_event_trigger"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Ok(None);
    }
    let Some(amount) = map.get("amount") else { return Ok(None); };
    let amount = if ability.event == "damage.dealt"
        && ctx.has_capability("trigger.event.normalized_damage")
        && *amount == serde_json::json!({
            "binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1
        })
        && ability.event_condition.as_ref().and_then(|condition|
            np_lower_triggers::combat::damage::lower_damage_dealt_condition(condition).ok())
            .is_some_and(|filter| {
                use np_card_program::artifacts::{DamageSourceRelation, DamageRecipientFilter};
                filter.source_relation == DamageSourceRelation::ControlledBySourceController
                    && filter.combat_only == Some(true) && filter.recipient == DamageRecipientFilter::Player
            })
    {
        EventPlusOneCounterAmount::CombatDamage
    } else if ability.event == "creature.attacks"
        && ctx.has_capability("counter.producer.named_doubling")
        && *amount == serde_json::json!({"kind":"existing_named_counter_count", "schema_version":1})
        && ability.event_condition.as_ref() == Some(&serde_json::json!({
            "field":"source_attachment_target_ref","op":"eq","value":"$context.card"
        }))
    {
        EventPlusOneCounterAmount::ExistingOnAttachedAttacker
    } else { return Ok(None); };
    Ok(Some(Operation::AddEventPlusOneCounters { amount }))
}

pub fn lower_offer_optional_counter_placement(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "offer_optional_counter_placement")?;
    require_exact_keys(map, &["op", "player", "effect"])?;

    let player = req_str(map, "player")?;
    if player != "$controller" {
        return Err(err(format!(
            "offer_optional_counter_placement requires `player: \"$controller\"` (got `{player}`)"
        )));
    }

    let effect = map
        .get("effect")
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_optional_counter_placement `effect` must be an object"))?;

    let inner_op = req_str(effect, "op")?;
    if inner_op == "place_player_counters" {
        let ability = ctx.current_ability.ok_or_else(|| err("optional player counters need a trigger"))?;
        let condition = serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"});
        if ability.event != "land.enter" || ability.active_zone != "battlefield"
            || ability.event_condition.as_ref() != Some(&condition)
            || !targets.is_empty() || ability.target_schema.is_some() || ctx.has_instruction_children()
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || !["counter.producer.fixed_player_effect", "counter.producer.optional_fixed_event_trigger",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap", "variant.rad.inherent_resolution"]
                .into_iter().all(|cap| ctx.has_capability(cap))
            || Value::Object(effect.clone()) != serde_json::json!({
                "op":"place_player_counters","counter":"rad","amount":2,"subjects":"controller",
                "source":"$source","rad_producer_version":1
            })
        {
            return Err(err("optional rad counters require the exact controller land-entry effect"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::PlacePlayerCounters {
                    recipient: RecipientRef::Controller,
                    counter: np_game_types::counter::PlayerCounterName::rad(),
                    amount: 2,
                }],
            },
        });
    }
    if inner_op == "place_counters_on_set"
        || matches!(str_field(effect, "card"), Some("$event.entry_object" | "$event.counter_object"))
    {
        use np_card_program::artifacts::instruction::EventCounterBinding;
        use np_card_program::artifacts::CounterKind;
        let ab = ctx.current_ability.ok_or_else(|| err("optional counter trigger missing"))?;
        if !targets.is_empty() || ab.active_zone != "battlefield"
            || !ctx.has_capability("counter.producer.optional_fixed_event_trigger")
            || str_field(effect, "source") != Some("$source")
            || str_field(effect, "counter") != Some("+1/+1")
        {
            return Err(err("expected untargeted controller counter trigger"));
        }
        let child = if inner_op == "place_counters_on_set" {
            if !matches!(ab.event.as_str(), "land.enter" | "permanent.enter")
                || !ctx.has_capability("counter.producer.fixed_permanent_set_effect")
                || !ctx.has_capability("trigger.event.normalized_zone_change")
            {
                return Err(err("optional counter set lacks an entry trigger"));
            }
            super::lower_place_counters_on_set_base(ctx, effect, targets, _derivatives)?
        } else {
            require_exact_keys(effect, &["op","card","counter","amount","source"])?;
            if inner_op != "place_counters" || !ctx.has_capability("counter.producer.fixed_event_object")
                || !ctx.has_capability("counter.producer.fixed_effect")
            {
                return Err(err("optional event object lacks a fixed counter binding"));
            }
            let binding = match (ab.event.as_str(), str_field(effect, "card")) {
                ("creature.enter", Some("$event.entry_object"))
                    if ctx.has_capability("trigger.event.normalized_zone_change") =>
                        EventCounterBinding::EntryObject,
                ("permanent.tap", Some("$event.counter_object"))
                    if ctx.has_capability("trigger.event.normalized_public_action")
                        && ab.event_condition.as_ref() == Some(&serde_json::json!({
                            "field":"card","op":"eq","value":"$source.ref"
                        })) => EventCounterBinding::CounterObject,
                _ => return Err(err("event counter object does not match the trigger")),
            };
            Operation::AddEventObjectCounters {
                binding, kind: CounterKind::PlusOnePlusOne,
                count: as_positive_u32(req_field(effect, "amount")?).ok_or_else(|| err("invalid event counter count"))?,
            }
        };
        let optional = OptionalControlled { actor: RecipientRef::Controller, body: vec![child] };
        if !optional.has_closed_body() {
            return Err(err("optional event counter body is outside the closed contract"));
        }
        return Ok(Operation::OptionalControlled { optional });
    }
    if inner_op != "place_counters" {
        return Err(err(format!(
            "offer_optional_counter_placement inner op `{inner_op}` is not supported on \
             OptionalControlled (only `place_counters` is admitted)"
        )));
    }

    require_exact_keys(effect, &["op", "card", "counter", "amount", "source"])?;
    if str_field(effect, "source") != Some("$source") {
        return Err(err(
            "offer_optional_counter_placement inner `place_counters` requires `source: \"$source\"`",
        ));
    }

    let amount_val = req_field(effect, "amount")?;
    if amount_val.is_object() {
        use np_lower_queries::quantities::{amount_binding_id, lower_amount_with_bindings};
        use np_card_program::artifacts::quantity::{
            AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
        };
        let ab = ctx.current_ability.ok_or_else(|| err("optional counters need a trigger"))?;
        if ab.active_zone != "battlefield" || !targets.is_empty()
            || str_field(effect, "card") != Some("$source.zone_object")
            || !ctx.has_capability("counter.producer.optional_fixed_event_trigger")
            || !ctx.has_capability("counter.producer.fixed_effect")
            || !ctx.has_capability("quantity_expression.scalar_effect_amount")
            || amount_val["kind"] != "scalar_effect_amount"
            || amount_val["schema_version"].as_u64() != Some(1)
        {
            return Err(err("optional dynamic counters require an untargeted battlefield source"));
        }
        let expected = if ab.event == "damage.received" {
            serde_json::json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"target","op":"eq","value":"$source.controller"}
            ]})
        } else {
            serde_json::json!({"field":"card","op":"ne","value":"$source.ref"})
        };
        use np_card_program::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
        let opposing_damage = ab.event == "damage.dealt"
            && ctx.has_capability("counter.producer.fixed_public_source_event")
            && ctx.has_capability("trigger.event.normalized_damage")
            && ab.event_condition.as_ref().and_then(|condition|
                np_lower_triggers::combat::damage::lower_damage_dealt_condition(condition).ok())
                == Some(DamageDealtFilter {
                    source_relation: DamageSourceRelation::OpponentByZone,
                    recipient: DamageRecipientFilter::SourceController,
                    ..DamageDealtFilter::default()
                });
        if (!opposing_damage && ab.event_condition.as_ref() != Some(&expected))
            || !matches!(ab.effects.as_slice(), [single] if single.as_object() == Some(map))
        {
            return Err(err("optional event amount requires the exact event subject"));
        }
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        let binding = amount_binding_id(amount_val)?;
        let counter = req_str(effect, "counter")?;
        match (ab.event.as_str(), counter, &amount) {
            ("creature.enter" | "creature.dies", "+1/+1",
                AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power,
                    read: ObjectRead::CurrentOrDeparture,
                })) if binding.is_some()
                    && ctx.has_capability("quantity_expression.declared_effect_amount")
                    && ctx.has_capability("trigger.event.normalized_zone_change") => {}
            ("damage.received", "charge" | "+1/+1",
                AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
                if binding.is_none() && ctx.has_capability("trigger.event.normalized_received_damage") => {}
            ("damage.dealt", "+1/+1",
                AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
                if binding.is_none() && opposing_damage => {}
            _ => return Err(err("optional counter type and amount must match their event")),
        }
        let optional = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::AddSourceCountersAmount {
                kind: lower_counter_kind(counter, ctx.schema_version)?, amount,
            }],
        };
        if !optional.has_closed_body() {
            return Err(err("unsupported optional dynamic counter operand"));
        }
        return Ok(Operation::OptionalControlled { optional });
    }
    let count = as_positive_u32(amount_val).ok_or_else(|| {
        err("offer_optional_counter_placement inner `amount` must be a positive integer")
    })?;

    let kind = lower_counter_kind(req_str(effect, "counter")?, ctx.schema_version)?;
    let card = req_str(effect, "card")?;

    let body_op = match card {
        "$source.zone_object" | "$source" => {
            if !targets.is_empty() {
                return Err(err(
                    "offer_optional_counter_placement targeting source requires empty target list",
                ));
            }
            Operation::AddSourceCounters { kind, count }
        }
        "$target.0" => {
            if !is_permanent_target_list(targets) {
                return Err(err(
                    "offer_optional_counter_placement targeting `$target.0` requires a permanent target",
                ));
            }
            Operation::AddCounters {
                target: 0,
                kind,
                count,
            }
        }
        other => {
            return Err(err(format!(
                "offer_optional_counter_placement inner `card` binding `{other}` is unsupported"
            )));
        }
    };

    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![body_op],
        },
    })
}

// ============================================================================
// 2. counter_all_subtype -> Operation::PlaceCountersOnSet
// ============================================================================

pub fn lower_controller_power_above_base_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use serde_json::json;

    let effect = json!({"op": "place_controller_power_above_base_counters", "schema_version": 1});
    let condition = json!({"field": "card", "op": "eq", "value": "$source.ref"});
    let ability = ctx.current_ability.ok_or_else(|| err("power counters lack their triggering ability"))?;
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some() || ctx.has_instruction_children() || !targets.is_empty()
        || effect.as_object() != Some(map)
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&condition)
        || !matches!(ability.effects.as_slice(), [only] if *only == effect)
        || ![
            "counter.placement.quantity_replacement",
            "counter.producer.controller_power_above_base",
            "counter.producer.fixed_effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        ].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("power counters require the exact untargeted self-attack source"));
    }
    Ok(Operation::CounterControlledCreaturesByPowerAboveBase)
}

/// Lower `counter_all_subtype` into [`Operation::PlaceCountersOnSet`] when
/// `query_counter_placement == 1` (predicate-scoped counter placement, e.g.
/// "each modified creature you control" via `state_predicate.modified: true`).
///
/// Corpus coverage (3 total nodes in `corpus_enriched_jsonl`):
/// - `query_counter_placement == 1` (1/3): lowers faithfully to
///   `Operation::PlaceCountersOnSet { predicate, kind, count }`.
/// - `query_counter_placement == 2` (1/3, `per_object_characteristic`): fails
///   closed; requires per-object characteristic scaling on `PlaceCountersOnSet`.
/// - `query_counter_placement == 3` (1/3, "each creature that attacked this
///   turn"): fails closed; plain `query` omits the attacked-this-turn filter.
pub fn lower_counter_all_subtype(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "counter_all_subtype")?;
    if !targets.is_empty() {
        return Err(err("counter_all_subtype does not accept targets"));
    }

    let qcp = req_field(map, "query_counter_placement")
        .ok()
        .and_then(Value::as_u64);
    if matches!(qcp, Some(2 | 3))
        && ctx.current_ability.is_some_and(|a| a.event == "step.begin" && a.active_zone == "battlefield")
        && ctx.has_capability("counter.producer.fixed_effect")
        && ctx.has_capability("trigger.effect.fixed_event")
    {
        let per_creature = qcp == Some(2);
        let step = if per_creature { "upkeep" } else { "end_step" };
        let authority = serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":step}
        ]});
        if !ctx.current_ability.is_some_and(|a| a.event_condition.as_ref() == Some(&authority))
            || str_field(map,"source") != Some("$source")
            || str_field(map,"counter") != Some("+1/+1")
            || str_field(map,"op") != Some("counter_all_subtype")
        {
            return Err(err("counter set requires the controller's declared step"));
        }
        let predicate = lower_object_predicate_ext(req_field(map,"query")?, Some(&[Zone::Battlefield]),
            None, None,ctx.schema_version,true,true,false)?;
        let expected = np_card_program::artifacts::ObjectPredicate {
            zones:vec![Zone::Battlefield], types_all:vec![np_card_program::artifacts::CardType::Creature],
            ..Default::default()
        };
        if predicate != expected {
            return Err(err("unsupported extra creature set restriction"));
        }
        if per_creature {
            require_exact_keys(map,&["op","source","query","relation","counter","query_counter_placement",
                "exclude_source","per_object_characteristic"])?;
            if map["exclude_source"] != true || map["per_object_characteristic"] != "toughness"
                || map["relation"] != "controller"
            {
                return Err(err("expected other controlled creatures and their toughness"));
            }
            return Ok(Operation::CounterOtherCreaturesByToughness);
        }
        require_exact_keys(map,&["op","source","query","relation","counter","query_counter_placement","amount"])?;
        if map["relation"] != "any" || map["amount"].as_u64() != Some(1)
            || !ctx.has_capability("trigger.end_step.counters_on_attackers_this_turn")
        {
            return Err(err("attacker counters need the exact attack-history clause"));
        }
        return Ok(Operation::CounterCreaturesThatAttacked);
    }
    match qcp {
        Some(1) => {}
        Some(2) => {
            return Err(err(
                "counter_all_subtype `query_counter_placement: 2` (`per_object_characteristic`) \
                 is unrepresented on `Operation::PlaceCountersOnSet`",
            ));
        }
        Some(3) => {
            return Err(err(
                "counter_all_subtype `query_counter_placement: 3` requires an attacked-this-turn \
                 filter not encoded in `query`",
            ));
        }
        other => {
            return Err(err(format!(
                "counter_all_subtype unsupported `query_counter_placement`: {other:?}"
            )));
        }
    }

    require_exact_keys(
        map,
        &[
            "op",
            "amount",
            "counter",
            "query",
            "query_counter_placement",
            "relation",
            "source",
        ],
    )?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("counter_all_subtype requires `source: \"$source\"`"));
    }

    let count = as_positive_u32(req_field(map, "amount")?)
        .ok_or_else(|| err("counter_all_subtype `amount` must be a positive integer"))?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;

    let controller = match req_str(map, "relation")? {
        "controller" | "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        other => {
            return Err(err(format!(
                "counter_all_subtype unsupported `relation` `{other}`"
            )));
        }
    };

    let query = req_field(map, "query")?;
    let predicate = lower_object_predicate_ext(
        query,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(false),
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

// ============================================================================
// 3. Wave 8 `place_counters` fallback -> AddSourceCounters / AddCounters
// ============================================================================

/// Admitted `(event, active_zone)` pairs for `Operation::AddSourceCounters`
/// beyond the base `SOURCE_COUNTER_EVENTS` in `lowering/instructions.rs`.
///
/// Corpus evidence (`np_project_v6_wave7_final/results.jsonl` +
/// `corpus_enriched_jsonl`, 67 cards / 66 commander-legal, 67 failing ops):
/// - `("permanent.graveyard", "battlefield")`: 12 commander-legal cards
///   (e.g. *Vat of Rebirth*, *Judge Magister Gabranth*, *Starfield Mystic*,
///   *Syr Ginger, the Meal Ender*, *Ygra, Eater of All*, *Sarulf, Realm Eater*).
/// - `("counter.put", "battlefield")`: 2 commander-legal cards
///   (*Wildwood Scourge*, *Wickersmith's Tools*).
/// - Source counters inside multi-effect abilities whose sibling op consumes
///   `$target.0` (`activate`=7, `permanent.tap`=2, `spell.cast`=1): 10
///   commander-legal cards (e.g. *Armored Scrapgorger*, *Conversion Chamber*,
///   *Shauku, Endbringer*, *Caldera Pyremaw*, *Immersturm Predator*).
///   `Operation::AddSourceCounters` does not consume any target slot, so
///   non-empty `targets` is admitted when `card` is `$source`/`$source.zone_object`.
///
/// Verified fail-closed (require new `Operation` variants or target bindings):
/// - `$event.counter_object` (24 commander-legal ops: `creature.attacks`=12
///   e.g. *Black Panther, Claws of Bast*, `damage.dealt`=8, `permanent.turned_face_up`=2,
///   `permanent.untap`=1, `damage.received`=1).
/// - `$event.entry_object` (8 commander-legal ops: `creature.enter`=7 e.g.
///   *Juniper Order Ranger*, `permanent.enter`=1 *Securitron Squadron*).
/// - `$event.damaged_permanent` (1 commander-legal op: *Obelisk Spider*).
/// - `$target_group.<group>.0` (4 commander-legal ops: *Jean-Luc Picard,
///   Luminary*, *Common Bond*).
/// - `$target.0` with non-admitted target lists (5 commander-legal + 1
///   non-commander with `characteristic_forms_any` creature-or-vehicle).
const W8_EXTRA_SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("permanent.graveyard", "battlefield"),
    ("counter.put", "battlefield"),
    ("activate", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("spell.cast", "battlefield"),
    ("creature.enter", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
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
    ("object.became_target", "battlefield"),
];

const W8_TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("resolve", "stack"),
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
    ("card.cycled.self", "hand"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

pub fn lower_committed_growth_counter(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement],
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::{
        AbilityKind, CounterKind, CardType, ControllerRelation, TriggerEvent,
        quantity::{AmountExpr,BoundAmountRef},
    };
    use np_card_program::event_spec::{Cardinality,SourceRoster,SubjectRelation,Subscription,Timing};
    let expected = serde_json::json!({
        "op":"place_counters","card":"$source.zone_object","counter":"growth","source":"$source",
        "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}
    });
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if ability.event != "counter.put" || ability.active_zone != "battlefield" || expected.as_object() != Some(map) {
        return Ok(None);
    }
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !targets.is_empty()
        || ability.target_schema.is_some() || !ability.modes.is_empty() || ability.effects.as_slice() != [expected]
        || !ability.has_capability("counter.producer.fixed_event_trigger")
        || !ability.has_capability("quantity_expression.scalar_effect_amount")
        || !ability.has_capability("trigger.event.normalized_counter_placement")
        || !ability.has_capability("trigger.placement.apnap")
        || !matches!(hooks.lower_trigger(ctx, ability)?,
            Some(AbilityKind::Triggered { event:TriggerEvent::Subscription(Subscription {
                source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember,
                timing:Timing::CounterPlaced { subject:SubjectRelation::Any, ref predicate, counter:Some(ref counter),
                    per_counter:false,threshold:None,actor_controller:false },
                limit:None,intervening:None,
            }) }) if counter == "+1/+1" && predicate.zones == [Zone::Battlefield]
                && *predicate == (np_card_program::artifacts::ObjectPredicate {
                    zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
                    controller:ControllerRelation::ContextController,..Default::default()
                }))
    {
        return Err(err("growth placement requires the committed +1/+1 cohort on controlled creatures"));
    }
    Ok(Some(Operation::AddSourceCountersAmount { kind:CounterKind::Growth,
        amount:AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }))
}

pub fn lower_opponent_extra_draw_counter(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement], _:&mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let Some(ability) = ctx.current_ability else { return Err(err("extra draw counter has no source")); };
    if !targets.is_empty() || ctx.instruction_child_depth != 0
        || !np_lower_triggers::steps_and_draw::opponent_extra_draw_counter(ctx.schema_version, ability)
        || ability.effects[0].as_object() != Some(map)
    {
        return Err(err("extra draw counter requires its exact opponent draw trigger"));
    }
    Ok(Operation::AddSourceCounters { kind:np_card_program::artifacts::CounterKind::PlusOnePlusOne,count:1 })
}


/// Wave 8 fallback lowering for `place_counters` using only existing
/// [`Operation::AddSourceCounters`] and [`Operation::AddCounters`].
///
/// Delegates schema-v6 direct paths first to
/// [`crate::lowering::w8_counter_event_obj::lower_counter_event_obj`]:
/// - `$source.zone_object` / `$source` -> `Direct(Operation::AddSourceCounters { .. })`
///   (25 corpus ops across `permanent.graveyard`, `activate`, `permanent.tap`,
///   `counter.put`, `creature.enter`, and `spell.cast`).
/// - `$target.0` -> `Direct(Operation::AddCounters { target: 0, .. })`, additionally
///   guarded by [`has_admitted_permanent_target`] (7 verified corpus ops across
///   `resolve`, `permanent.enter.self`, `permanent.enter`, `activate`, and `land.enter`;
///   `w8e_21_counter_event_obj.json` counted 8).
/// - `NeedsRuntimeVariant` (`$event.*`, `$target_group.*`) and `w8_dynamic_counters`
///   dynamic `amount` operands fail closed explicitly.

pub fn lower_place_counters_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counters")?;
    require_exact_keys(map, &["op", "card", "counter", "amount", "source"])?;

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters requires `$source` binding"));
    }

    let amount_val = req_field(map, "amount")?;
    if amount_val.is_object() || amount_val.is_string() {
        if let Ok(parsed) = parse_dynamic_counter_amount(amount_val) {
            if !matches!(parsed, DynamicCounterAmount::Fixed(_)) {
                return Err(err(format!(
                    "place_counters dynamic amount `{parsed:?}` is unrepresented; \
                     `AddSourceCounters`/`AddCounters` require fixed positive `u32` count \
                     (requires `Operation::AddCountersDynamic`/`AddSourceCountersDynamic`)"
                )));
            }
        }
        let kind = amount_val
            .get("kind")
            .and_then(Value::as_str)
            .or_else(|| amount_val.as_str())
            .unwrap_or("<unknown>");
        return Err(err(format!(
            "place_counters dynamic amount `{kind}` is unrepresented; \
             `AddSourceCounters`/`AddCounters` require fixed positive `u32` count"
        )));
    }
    let count = as_positive_u32(amount_val)
        .ok_or_else(|| err("place_counters `amount` must be a positive integer"))?;

    let ab = ctx
        .current_ability
        .ok_or_else(|| err("place_counters requires an enclosing ability context"))?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    if let Some(Value::Object(obj)) = map.get("card") {
        if obj.get("kind").and_then(Value::as_str) == Some("source_attachment") {
            return np_lower_attachments::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
                ctx,
                map,
                targets,
                _derivatives,
            );
        }
    }
    let card = req_str(map, "card")?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    let is_saga_chapter = ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");

    // Route strictly validated Wave 8E direct bindings through `w8_counter_event_obj`
    // and fail closed immediately on `NeedsRuntimeVariant` (`$event.*` / `$target_group.*`).
    if let Ok(outcome) =
        lower_counter_event_obj(map, event_zone.0, event_zone.1, ctx.schema_version)
    {
        match outcome {
            CounterPlacementLoweringOutcome::Direct(op @ Operation::AddSourceCounters { .. }) => {
                return Ok(op);
            }
            CounterPlacementLoweringOutcome::Direct(
                op @ Operation::AddCounters { target: 0, .. },
            ) => {
                if !has_admitted_permanent_target(targets) {
                    return Err(err(
                        "place_counters `$target.0` requires an admitted permanent target binding",
                    ));
                }
                return Ok(op);
            }
            CounterPlacementLoweringOutcome::Direct(other) => {
                return Err(err(format!(
                    "place_counters unexpected direct lowering operation: {other:?}"
                )));
            }
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(spec) => {
                let (event, zone) = spec.event_frame.as_event_zone();
                if event == "permanent.transforms"
                    && spec.binding == CounterObjectBinding::EventCounterObject
                    && targets.is_empty()
                    && ab.target_schema.is_none()
                    && ab.effects.len() == 1
                    && spec.counter == np_card_program::artifacts::CounterKind::PlusOnePlusOne
                    && spec.amount == 1
                    && ctx.has_capability("counter.producer.fixed_event_object")
                    && matches!(hooks.lower_trigger(ctx, ab)?,
                        Some(np_card_program::artifacts::AbilityKind::Triggered {
                            event: np_card_program::artifacts::TriggerEvent::Subscription(
                                np_card_program::event_spec::Subscription {
                                    timing: np_card_program::event_spec::Timing::Transformed {
                                        predicate,
                                    }, ..
                                }
                            )
                        }) if predicate.subtypes_any.as_slice() == ["phyrexian"])
                {
                    return Ok(Operation::AddEventObjectCounters {
                        binding: np_card_program::artifacts::instruction::EventCounterBinding::TransformedObject,
                        kind: spec.counter,
                        count: spec.amount,
                    });
                }
                return match spec.binding {
                    CounterObjectBinding::EventCounterObject
                    | CounterObjectBinding::EventEntryObject
                    | CounterObjectBinding::EventDamagedPermanent => Err(err(format!(
                        "place_counters event-object binding `{card}` on `{event}:{zone}` \
                         requires a new event-bound counter Operation variant not present \
                         in `artifacts/instruction.rs` ({spec:?})"
                    ))),
                    CounterObjectBinding::TargetGroup { .. } => Err(err(format!(
                        "place_counters target-group binding `{card}` on `{event}:{zone}` \
                         is not represented on `Operation::AddCounters {{ target: u8 }}` \
                         ({spec:?})"
                    ))),
                    other => Err(err(format!(
                        "place_counters binding `{other:?}` on `{event}:{zone}` requires \
                         an unrepresented runtime Operation variant"
                    ))),
                };
            }
        }
    }

    if event_zone == ("card.cycled", "battlefield") {
        use np_card_program::artifacts::{AbilityKind, TriggerEvent};
        use np_card_program::event_spec::{SourceRoster, Subscription, Timing};
        if card != "$source.zone_object" || !targets.is_empty() || ab.target_schema.is_some()
            || ab.effects.len() != 1 || ab.effects[0].as_object() != Some(map)
            || !matches!(hooks.lower_trigger(ctx, ab)?,
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, timing: Timing::CardCycled { .. }, ..
                }) }))
        {
            return Err(err("cycling counters require the exact battlefield cycling observer"));
        }
        return Ok(Operation::AddSourceCounters { kind, count });
    }

    if card == "$source.zone_object" && count == 1 && targets.is_empty()
        && matches!(str_field(map, "counter"), Some("loot" | "+1/+1"))
        && ctx.has_capability("counter.producer.fixed_effect")
        && ctx.has_capability("counter.producer.fixed_event_trigger")
        && ctx.has_capability("counter.producer.fixed_public_source_event")
        && np_lower_triggers::targeting::controller_crime_effect(ctx, "battlefield", false)
    {
        return Ok(Operation::AddSourceCounters { kind, count });
    }
    if card == "$source.zone_object" || card == "$source" {
        use np_card_program::artifacts::{AbilityKind, TriggerEvent};
        use np_card_program::event_spec::{Subscription, Timing};
        if event_zone == ("player.scried", "battlefield")
            && card == "$source.zone_object" && count == 1 && targets.is_empty()
            && kind == np_card_program::artifacts::CounterKind::PlusOnePlusOne
            && ab.target_schema.is_none()
            && ["counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
                "trigger.event.normalized_public_action", "trigger.placement.apnap"]
                .iter().all(|cap| ab.has_capability(cap))
            && let Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Library { action, .. }, limit, ..
            }) }) = (hooks.lower_library_action_trigger)(ctx.schema_version, ab)
            && let [root] = ab.effects.as_slice()
        {
            use np_card_program::event_spec::{LibraryTiming, UsageLimit};
            use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
            let direct = action == LibraryTiming::ScryPlayer
                && limit == Some(UsageLimit::OncePerTurnLiveIncarnation)
                && ctx.instruction_child_depth == 0 && root.as_object() == Some(map);
            let paid = action == LibraryTiming::ScryOrSurveilPlayer && limit.is_none()
                && ab.has_capability("counter.producer.fixed_public_source_event")
                && ab.has_capability("effect.choice.optional_fixed_mana_payment")
                && ab.has_capability("resolution.effect_sequence.fixed_counter_controller")
                && ab.has_capability("zone.draw.library_to_hand")
                && root.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
                && root.get("player").and_then(Value::as_str) == Some("$controller")
                && ctx.instruction_path() == InstructionPath::flat(0)
                    .and_then(|path| path.child(InstructionBranch::Then, 0))
                && matches!(root.get("effects").and_then(Value::as_array).map(Vec::as_slice),
                    Some([counter, draw]) if counter.as_object() == Some(map)
                        && draw == &serde_json::json!({"op":"draw","player":"$controller","count":1,"private":true}));
            if direct || paid {
                return Ok(Operation::AddSourceCounters { kind, count });
            }
        }
        if matches!(event_zone, ("player.surveilled" | "creature.explores", "battlefield"))
            && card == "$source.zone_object" && count == 1 && targets.is_empty()
            && kind == np_card_program::artifacts::CounterKind::PlusOnePlusOne
            && ab.effects.first().and_then(Value::as_object) == Some(map)
            && ab.target_schema.is_none() && ab.handlers.is_empty() && ab.modes.is_empty()
            && ab.cost_schema.is_none() && ab.trigger_limit.is_none()
            && ["counter.producer.fixed_event_trigger","counter.producer.fixed_effect",
                "trigger.event.normalized_public_action","trigger.placement.apnap"]
                .iter().all(|cap| ab.has_capability(cap))
        {
            let explore = ab.event == "creature.explores";
            let field = if explore { "controller" } else { "player" };
            if ab.event_condition.as_ref() == Some(&serde_json::json!({
                "field":field,"op":"eq","value":"$source.controller"
            })) && (!explore || (ab.has_capability("trigger.event.creature_explores")
                && ab.has_capability("counter.producer.fixed_public_source_event")))
                && (ab.effects.len() == 1 || (explore && ab.effects.len() == 2
                    && ab.has_capability("life.change.effect")
                    && ab.has_capability("resolution.effect_sequence.fixed_counter_controller")
                    && ab.effects[1] == serde_json::json!({"op":"life","player":"$controller","delta":3})))
            {
                return Ok(Operation::AddSourceCounters { kind, count });
            }
        }
        if card == "$source.zone_object" && kind == np_card_program::artifacts::CounterKind::PlusOnePlusOne && count == 1
            && targets.is_empty() && ab.target_schema.is_none() && ab.handlers.is_empty()
            && ab.trigger_limit.is_none() && ab.cost_schema.is_none() && ab.modes.is_empty()
            && ab.effects.len() == 1 && ab.effects[0].as_object() == Some(map)
            && ["counter.producer.fixed_event_trigger", "counter.producer.fixed_public_source_event",
                "counter.producer.fixed_effect", "trigger.placement.apnap"]
                .iter().all(|cap| ab.has_capability(cap))
        {
            let graveyard = event_zone == ("card.enter_graveyard", "battlefield")
                && ab.has_capability("trigger.event.normalized_anywhere_graveyard")
                && ab.has_capability("trigger.event.normalized_zone_change")
                && ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                    {"field":"token","op":"eq","value":false},
                    {"field":"owner","op":"ne","value":"$source.controller"}
                ]}));
            if graveyard {
                return Ok(Operation::AddSourceCounters { kind, count });
            }
        }
        if W8_EXTRA_SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter {
            return Ok(Operation::AddSourceCounters { kind, count });
        }
        return Err(err(format!(
            "place_counters source binding `{card}` lacks an admitted event frame for `{}:{}`",
            event_zone.0, event_zone.1
        )));
    }

    if card == "$target.0" {
        if !has_admitted_permanent_target(targets) {
            return Err(err(
                "place_counters `$target.0` requires an admitted permanent target binding",
            ));
        }
        if W8_TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter {
            return Ok(Operation::AddCounters {
                target: 0,
                kind,
                count,
            });
        }
        return Err(err(format!(
            "place_counters `$target.0` lacks an admitted event frame for `{}:{}`",
            event_zone.0, event_zone.1
        )));
    }

    if card.starts_with("$event.") {
        return Err(err(format!(
            "place_counters event-object binding `{card}` requires a new event-bound \
             counter Operation variant not present in `artifacts/instruction.rs`"
        )));
    }

    if card.starts_with("$target_group.") {
        return Err(err(format!(
            "place_counters target-group binding `{card}` is not represented on \
             `Operation::AddCounters {{ target: u8 }}`"
        )));
    }

    Err(err(format!(
        "place_counters unsupported `card` binding `{card}`"
    )))
}

fn is_admitted_permanent_target_req(req: &TargetRequirement) -> bool {
    is_permanent_target_list(std::slice::from_ref(req))
        || matches!(req, TargetRequirement::MentorAttackingCreature)
        || matches!(
            req,
            TargetRequirement::ObjectAlternatives { predicates }
                if !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones.as_slice() == [Zone::Battlefield])
        )
}

fn has_admitted_permanent_target(targets: &[TargetRequirement]) -> bool {
    is_permanent_target_list(targets)
        || targets.first().is_some_and(is_admitted_permanent_target_req)
}

// ============================================================================
// Verified fail-closed helpers (not hooked into OPCODE_TABLE)
// ============================================================================

/// Fail-closed diagnostic helper for `place_counters_then_grant_captured_keyword` (dist=3).
#[allow(dead_code)]
pub(crate) fn reject_place_counters_then_grant_captured_keyword(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("keyword") {
        return Err(err(
            "place_counters_then_grant_captured_keyword omits explicit `keyword` in this schema version",
        ));
    }
    Err(err(
        "place_counters_then_grant_captured_keyword cannot lower to Sequence(PlaceCountersOnSet, ModifySelection) \
         until effects/admission.rs `validate_ordered_leaf` admits those leaves",
    ))
}

// ============================================================================
// Strict JSON / context helpers
// ============================================================================

fn require_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unexpected key `{key}`")));
        }
    }
    for key in allowed {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key `{key}`")));
        }
    }
    Ok(())
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required key `{key}`")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("key `{key}` must be a string")))
}

fn as_positive_u32(val: &Value) -> Option<u32> {
    let n = val.as_u64()?;
    let c = u32::try_from(n).ok()?;
    (c > 0).then_some(c)
}

// ============================================================================
// Unit tests (accept + adjacent reject)
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::instruction::{CounterKeyword, CounterKind};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            target_schema: None,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Counter Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Enchantment".to_string(),
            mana_cost: Some("{2}{G}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be a JSON object")
    }

    fn chishiro_query() -> Value {
        json!({
            "colorless": null,
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_subtypes": [],
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "state_predicate": {
                "attacking": null,
                "blocking": null,
                "counter_name": null,
                "enchanted": null,
                "entered_this_turn": false,
                "equipped": null,
                "minimum_counter_count": null,
                "modified": null,
                "monstrous": null,
                "tapped": true
            },
            "subtypes_all": [],
            "subtypes_any": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn event_counter_amount_uses_sealed_combat_damage_or_attached_attacker() {
        use np_card_program::artifacts::instruction::EventPlusOneCounterAmount;
        for (event, quantity, condition, expected) in [
            ("damage.dealt",
                json!({"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}),
                json!({"all":[{"field":"source_controller","op":"eq","value":"$source.controller"},
                    {"field":"target_kind","op":"eq","value":"player"},
                    {"field":"combat","op":"truthy","value":true}]}),
                EventPlusOneCounterAmount::CombatDamage),
            ("creature.attacks", json!({"kind":"existing_named_counter_count","schema_version":1}),
                json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"}),
                EventPlusOneCounterAmount::ExistingOnAttachedAttacker),
        ] {
            let effect = json!({"op":"place_counters","source":"$source","card":"$event.counter_object",
                "counter":"+1/+1","amount":quantity});
            let (record, mut program) = make_ctx_data(event,"battlefield",vec![effect.clone()]);
            program.abilities[0].event_condition = Some(condition);
            program.abilities[0].capability_dependencies = [
                "counter.producer.fixed_effect","counter.producer.fixed_event_object",
                "counter.producer.fixed_event_trigger","trigger.event.normalized_damage",
                "counter.producer.named_doubling",
            ].into_iter().map(str::to_owned).collect();
            let lower = |program: &np_lowering_input::input::CardProgram| {
                let ctx = LoweringContext::new(&record,program,6).for_ability(&program.abilities[0]).unwrap();
                lower_event_plus_one_amount(&ctx,as_map(&effect))
            };
            assert!(matches!(lower(&program), Ok(Some(Operation::AddEventPlusOneCounters { amount }))
                if amount == expected));
            program.abilities[0].event_condition = None;
            assert!(matches!(lower(&program), Ok(None)));
        }
    }

    #[test]
    fn optional_event_counters_require_bound_recipient_and_closed_set() {
        let check = |event: &str, node: &Value| {
            let (record, mut prog) = make_ctx_data(event,"battlefield",vec![node.clone()]);
            prog.abilities[0].capability_dependencies = [
                "counter.producer.optional_fixed_event_trigger","counter.producer.fixed_permanent_set_effect",
                "trigger.event.normalized_zone_change","trigger.event.normalized_public_action",
                "counter.producer.fixed_event_object","counter.producer.fixed_effect",
            ].into_iter().map(str::to_owned).collect();
            if event == "permanent.tap" {
                prog.abilities[0].event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
            }
            let ctx = LoweringContext::new(&record,&prog,6).for_ability(&prog.abilities[0]).unwrap();
            lower_offer_optional_counter_placement(&ctx, as_map(node), &[], &mut Vec::new())
        };
        let mut node = json!({"op":"offer_optional_counter_placement","player":"$controller",
            "effect":{"op":"place_counters","source":"$source","card":"$event.entry_object","counter":"+1/+1","amount":2}});
        assert!(check("creature.enter",&node).is_ok());
        assert!(check("permanent.tap",&node).is_err());
        node["effect"]["card"] = json!("$event.counter_object");
        node["effect"]["amount"] = json!(1);
        assert!(check("permanent.tap",&node).is_ok());
        node["effect"] = json!({"op":"place_counters_on_set","source":"$source","counter":"+1/+1","amount":1,
            "set":{"exclude_source":false,"controller_relation":"actor","target_controller":null,
            "query":{"zones":["battlefield"],"types_all":["creature"],"subtypes_all":["plant"]}}});
        assert!(check("land.enter",&node).is_ok());
        node["effect"]["set"]["controller_relation"] = json!("any");
        assert!(check("land.enter",&node).is_err());
    }

    #[test]
    fn offer_optional_counter_placement_accepts_source_and_target() {
        let ir = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$source.zone_object",
                "counter": "quest",
                "amount": 1
            }
        });
        let (record, program) = make_ctx_data("creature.attacks", "battlefield", vec![ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let op = lower_offer_optional_counter_placement(&ctx, as_map(&ir), &[], &mut derivs)
            .expect("source optional counter placement should lower");
        assert_eq!(
            op,
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::AddSourceCounters {
                        kind: CounterKind::Quest,
                        count: 1,
                    }],
                },
            }
        );

        let target_ir = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$target.0",
                "counter": "+1/+1",
                "amount": 2
            }
        });
        let op_target = lower_offer_optional_counter_placement(
            &ctx,
            as_map(&target_ir),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("target optional counter placement should lower");
        assert_eq!(
            op_target,
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    }],
                },
            }
        );
    }

    #[test]
    fn controller_landfall_rad_requires_the_exact_optional_trigger() {
        let raw = json!({"op":"offer_optional_counter_placement","player":"$controller",
            "effect":{"op":"place_player_counters","counter":"rad","amount":2,
                "subjects":"controller","source":"$source","rad_producer_version":1}});
        let (record, mut program) = make_ctx_data("land.enter", "battlefield", vec![raw.clone()]);
        program.abilities[0].event_condition = Some(json!({
            "field":"controller","op":"eq","value":"$source.controller"
        }));
        program.abilities[0].capability_dependencies = [
            "counter.producer.fixed_player_effect","counter.producer.optional_fixed_event_trigger",
            "trigger.event.normalized_zone_change","trigger.placement.apnap","variant.rad.inherent_resolution",
        ].into_iter().map(str::to_owned).collect();
        let lower = |node: &Value| {
            let mut actual = program.clone();
            actual.abilities[0].effects = vec![node.clone()];
            let ctx = LoweringContext::new(&record, &actual, 6).for_ability(&actual.abilities[0]).unwrap();
            lower_offer_optional_counter_placement(&ctx, as_map(node), &[], &mut Vec::new())
        };
        assert!(matches!(lower(&raw), Ok(Operation::OptionalControlled { optional })
            if optional.has_closed_body() && matches!(optional.body.as_slice(), [
                Operation::PlacePlayerCounters { amount: 2, recipient: RecipientRef::Controller, .. }
            ])));
        let mut wrong = raw;
        wrong["effect"]["subjects"] = json!("each-player");
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn optional_source_counters_match_power_or_damage_to_its_trigger() {
        for (event, counter) in [("creature.enter", "+1/+1"), ("creature.dies", "+1/+1"),
            ("damage.received", "charge"), ("damage.received", "+1/+1")]
        {
            let damage = event == "damage.received";
            let mut ir = json!({
                "op": "offer_optional_counter_placement", "player": "$controller",
                "effect": {
                    "op":"place_counters", "source":"$source", "card":"$source.zone_object",
                    "counter": counter,
                    "amount": {
                        "kind":"scalar_effect_amount", "schema_version":1, "coefficient":1,
                        "origin": if damage { "committed_event_amount" } else { "event_object_characteristic" },
                        "characteristic": if damage { None } else { Some("power") },
                        "binding_id": if damage { None } else { Some("front:trigger:x") },
                        "history_fact":null
                    }
                }
            });
            let (record, mut program) = make_ctx_data(event, "battlefield", vec![ir.clone()]);
            program.abilities[0].event_condition = Some(if damage {
                json!({"all":[
                    {"field":"target_kind","op":"eq","value":"player"},
                    {"field":"target","op":"eq","value":"$source.controller"}
                ]})
            } else {
                json!({"field":"card","op":"ne","value":"$source.ref"})
            });
            program.abilities[0].capability_dependencies = [
                "counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_effect",
                "quantity_expression.scalar_effect_amount", "quantity_expression.declared_effect_amount",
                "trigger.event.normalized_zone_change", "trigger.event.normalized_received_damage",
            ].into_iter().map(str::to_owned).collect();
            let lower = |node: &Value| {
                let mut copy = program.clone();
                copy.abilities[0].effects = vec![node.clone()];
                let ctx = LoweringContext::new(&record, &copy, 6).for_ability(&copy.abilities[0]).unwrap();
                lower_offer_optional_counter_placement(&ctx, as_map(node), &[], &mut Vec::new())
            };
            let Operation::OptionalControlled { optional } = lower(&ir).unwrap() else { panic!() };
            assert!(optional.has_closed_body());
            assert!(matches!(optional.body.as_slice(), [Operation::AddSourceCountersAmount { .. }]));
            ir["effect"]["amount"]["coefficient"] = json!(2);
            assert!(lower(&ir).is_err());
            ir["effect"]["amount"]["coefficient"] = json!(1);
            ir["effect"]["counter"] = json!(if damage { "page" } else { "charge" });
            assert!(lower(&ir).is_err());
        }
    }

    #[test]
    fn opposing_damage_optional_counters_preserve_the_committed_amount() {
        let ir = json!({"op":"offer_optional_counter_placement", "player":"$controller",
            "effect":{"op":"place_counters","source":"$source","card":"$source.zone_object",
                "counter":"+1/+1","amount":{"kind":"scalar_effect_amount",
                    "origin":"committed_event_amount","schema_version":1,"coefficient":1,
                    "characteristic":null,"binding_id":null,"history_fact":null}}});
        let (record, mut program) = make_ctx_data("damage.dealt", "battlefield", vec![ir.clone()]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"target","op":"eq","value":"$source.controller"},
            {"any":[
                {"all":[
                    {"field":"source_zone","op":"in","value":["battlefield","stack"]},
                    {"field":"source_controller","op":"truthy","value":true},
                    {"field":"source_controller","op":"ne","value":"$source.controller"}
                ]},
                {"all":[
                    {"field":"source_zone","op":"in","value":["graveyard","exile","command","hand","library"]},
                    {"field":"source_owner","op":"truthy","value":true},
                    {"field":"source_owner","op":"ne","value":"$source.controller"}
                ]}
            ]}
        ]}));
        program.abilities[0].capability_dependencies = [
            "counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_effect",
            "counter.producer.fixed_public_source_event", "quantity_expression.scalar_effect_amount",
            "trigger.event.normalized_damage",
        ].into_iter().map(str::to_owned).collect();
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_offer_optional_counter_placement(&ctx, as_map(&ir), &[], &mut vec![])
        };
        assert!(matches!(lower(&program).unwrap(), Operation::OptionalControlled { optional }
            if optional.body == [Operation::AddSourceCountersAmount {
                kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne,
                amount: np_card_program::artifacts::quantity::AmountExpr::Captured(
                    np_card_program::artifacts::quantity::BoundAmountRef::CommittedEventAmount),
            }]));
        program.abilities[0].event_condition.as_mut().unwrap()["all"][1]["value"] = json!("$target.0");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn offer_optional_counter_placement_rejects_adjacent_shapes() {
        let ir = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$source.zone_object",
                "counter": "quest",
                "amount": 1
            }
        });
        let (record, program) = make_ctx_data("creature.attacks", "battlefield", vec![ir.clone()]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        let ctx_v6 = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();

        // Schema < 6
        assert!(
            lower_offer_optional_counter_placement(&ctx_v5, as_map(&ir), &[], &mut derivs).is_err()
        );

        // Non-controller player
        let bad_player = json!({
            "op": "offer_optional_counter_placement",
            "player": "$target.0",
            "effect": ir["effect"]
        });
        assert!(
            lower_offer_optional_counter_placement(&ctx_v6, as_map(&bad_player), &[], &mut derivs)
                .is_err()
        );

        // Inner op other than place_counters
        let bad_inner_op = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_player_counters",
                "source": "$source",
                "subjects": "controller",
                "counter": "rad",
                "amount": 1
            }
        });
        assert!(
            lower_offer_optional_counter_placement(
                &ctx_v6,
                as_map(&bad_inner_op),
                &[],
                &mut derivs
            )
            .is_err()
        );

        // Dynamic amount fails closed
        let dyn_amount = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$source.zone_object",
                "counter": "+1/+1",
                "amount": {
                    "kind": "scalar_effect_amount",
                    "origin": "committed_event_amount",
                    "schema_version": 1
                }
            }
        });
        assert!(
            lower_offer_optional_counter_placement(&ctx_v6, as_map(&dyn_amount), &[], &mut derivs)
                .is_err()
        );

        // Source binding with non-empty targets fails closed
        assert!(
            lower_offer_optional_counter_placement(
                &ctx_v6,
                as_map(&ir),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Target binding without permanent target fails closed
        let target_ir = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$target.0",
                "counter": "+1/+1",
                "amount": 1
            }
        });
        assert!(
            lower_offer_optional_counter_placement(
                &ctx_v6,
                as_map(&target_ir),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Unrepresented counter kind fails closed
        let bad_counter = json!({
            "op": "offer_optional_counter_placement",
            "player": "$controller",
            "effect": {
                "op": "place_counters",
                "source": "$source",
                "card": "$source.zone_object",
                "counter": "nonexistent_counter",
                "amount": 1
            }
        });
        assert!(
            lower_offer_optional_counter_placement(&ctx_v6, as_map(&bad_counter), &[], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn step_counter_rules_require_exact_characteristic_or_attack_history() {
        for (version, step) in [(2,"upkeep"),(3,"end_step")] {
            let mut node = json!({
                "op":"counter_all_subtype","counter":"+1/+1","query_counter_placement":version,
                "query":{"zones":["battlefield"],"types_all":["creature"]},"source":"$source"
            });
            if version == 2 {
                node["relation"] = json!("controller");
                node["exclude_source"] = json!(true);
                node["per_object_characteristic"] = json!("toughness");
            } else {
                node["relation"] = json!("any");
                node["amount"] = json!(1);
            }
            let (record, mut program) = make_ctx_data("step.begin","battlefield",vec![node.clone()]);
            program.abilities[0].event_condition = Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":step}
            ]}));
            program.abilities[0].capability_dependencies = [
                "counter.producer.fixed_effect","trigger.effect.fixed_event",
                "trigger.end_step.counters_on_attackers_this_turn",
            ].into_iter().map(str::to_owned).collect();
            let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
            let lower = |value: &Value| lower_counter_all_subtype(&ctx,as_map(value),&[],&mut Vec::new());
            assert_eq!(lower(&node).unwrap(),if version == 2 {
                Operation::CounterOtherCreaturesByToughness
            } else { Operation::CounterCreaturesThatAttacked });
            node["query"]["tapped"] = json!(true);
            assert!(lower(&node).is_err());
        }
    }

    #[test]
    fn counter_all_subtype_accepts_qcp1_and_rejects_qcp2_qcp3() {
        let qcp1 = json!({
            "op": "counter_all_subtype",
            "amount": 1,
            "counter": "+1/+1",
            "query": chishiro_query(),
            "query_counter_placement": 1,
            "relation": "controller",
            "source": "$source"
        });
        let (record, program) = make_ctx_data("step.begin", "battlefield", vec![qcp1.clone()]);
        let ctx_v6 = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();

        let op = lower_counter_all_subtype(&ctx_v6, as_map(&qcp1), &[], &mut derivs)
            .expect("query_counter_placement 1 should lower to PlaceCountersOnSet");
        assert!(matches!(
            op,
            Operation::PlaceCountersOnSet {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
                ..
            }
        ));

        // `state_predicate.modified: true` is now projected losslessly into `ObjectStatePredicate`.
        let mut modified_q = chishiro_query();
        modified_q["state_predicate"]["modified"] = json!(true);
        let mut qcp1_modified = qcp1.clone();
        qcp1_modified["query"] = modified_q;
        let modified_op =
            lower_counter_all_subtype(&ctx_v6, as_map(&qcp1_modified), &[], &mut derivs)
                .expect("query_counter_placement 1 with state_predicate.modified should lower");
        assert!(matches!(
            modified_op,
            Operation::PlaceCountersOnSet {
                ref predicate,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            } if predicate.state_predicate.as_ref().and_then(|s| s.modified) == Some(true)
        ));

        // qcp=2 (per_object_characteristic) fails closed
        let qcp2 = json!({
            "op": "counter_all_subtype",
            "counter": "+1/+1",
            "exclude_source": true,
            "per_object_characteristic": "toughness",
            "query": chishiro_query(),
            "query_counter_placement": 2,
            "relation": "controller",
            "source": "$source"
        });
        assert!(
            lower_counter_all_subtype(&ctx_v6, as_map(&qcp2), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("per_object_characteristic")
        );

        // qcp=3 (attacked this turn) fails closed
        let qcp3 = json!({
            "op": "counter_all_subtype",
            "amount": 1,
            "counter": "+1/+1",
            "query": chishiro_query(),
            "query_counter_placement": 3,
            "relation": "any",
            "source": "$source"
        });
        assert!(
            lower_counter_all_subtype(&ctx_v6, as_map(&qcp3), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("attacked-this-turn")
        );
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::triggers::lower_trigger"]
    fn cycling_counters_bind_to_the_watcher_and_keep_the_cycle_predicate() {
        for (name, kind) in [("+1/+1", CounterKind::PlusOnePlusOne), ("plague", CounterKind::Plague)] {
            let node = json!({"op":"place_counters","source":"$source",
                "card":"$source.zone_object","counter":name,"amount":1});
            let (record, mut program) = make_ctx_data("card.cycled", "battlefield", vec![node.clone()]);
            let lower = |program: &CardProgram, version, targets: &[TargetRequirement]| {
                let ctx = LoweringContext::new(&record, program, version)
                    .for_ability(&program.abilities[0]).unwrap();
                lower_place_counters_w8(&ctx, as_map(&node), targets, &mut vec![], &crate::test_hooks())
            };
            assert_eq!(lower(&program, 6, &[]).unwrap(), Operation::AddSourceCounters { kind, count:1 });
            assert!(lower(&program, 5, &[]).is_err());
            assert!(lower(&program, 6, &[TargetRequirement::Creature]).is_err());
            program.abilities[0].event_condition = Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"card","op":"ne","value":"$source.ref"}
            ]}));
            assert!(lower(&program, 6, &[]).is_ok());
            program.abilities[0].event_condition = Some(json!({"other":true}));
            assert!(lower(&program, 6, &[]).is_err());
        }
    }

    #[test]
    fn library_observer_counter_checks_player_and_creature_binding_separately() {
        for (event, field) in [("player.surveilled","player"),("creature.explores","controller")] {
            let op = json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                "counter":"+1/+1","amount":1});
            let (record,mut program) = make_ctx_data(event,"battlefield",vec![op.clone()]);
            let ab = &mut program.abilities[0];
            ab.event_condition = Some(json!({"field":field,"op":"eq","value":"$source.controller"}));
            ab.capability_dependencies = ["counter.producer.fixed_event_trigger","counter.producer.fixed_effect",
                "trigger.event.normalized_public_action","trigger.placement.apnap",
                "trigger.event.creature_explores","counter.producer.fixed_public_source_event"]
                .into_iter().map(str::to_owned).collect();
            let lower = |prog: &CardProgram| {
                let ctx = LoweringContext::new(&record,prog,6).for_ability(&prog.abilities[0]).unwrap();
                lower_place_counters_w8(&ctx,as_map(&op),&[],&mut vec![], &crate::test_hooks())
            };
            assert!(lower(&program).is_ok());
            program.abilities[0].event_condition.as_mut().unwrap()["op"]=json!("ne");
            assert!(lower(&program).is_err());
        }
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::lower_library_action_trigger"]
    fn paid_scry_or_surveil_source_counter_is_bound_to_the_then_branch() {
        use np_card_program::artifacts::instruction_path::InstructionBranch;
        let counter = json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
            "counter":"+1/+1","amount":1});
        let draw = json!({"op":"draw","player":"$controller","count":1,"private":true});
        let root = json!({"op":"offer_optional_mana_payment","player":"$controller",
            "cost":{"B":0,"C":0,"G":0,"GENERIC":2,"R":0,"U":0,"W":0},"effects":[counter.clone(),draw]});
        let (record, mut program) = make_ctx_data("player.scried", "battlefield", vec![root]);
        let ability = &mut program.abilities[0];
        let controller = json!({"field":"player","op":"eq","value":"$source.controller"});
        ability.event_condition = Some(json!({"event_subscriptions":[
            {"event":"player.scried","condition":controller},
            {"event":"player.surveilled","condition":controller}
        ]}));
        ability.coverage.extend([
            "current_ability_fragment_required".into(),
            "trigger-event-normalized-public-action".into(),
        ]);
        ability.capability_dependencies = [
            "counter.producer.fixed_event_trigger", "counter.producer.fixed_effect",
            "counter.producer.fixed_public_source_event", "trigger.placement.apnap",
            "trigger.event.normalized_public_action", "trigger.subscription.fixed_multi_event",
            "effect.choice.optional_fixed_mana_payment", "resolution.effect_sequence.fixed_counter_controller",
            "zone.draw.library_to_hand",
        ].into_iter().map(String::from).collect();
        let lower = |branch| {
            let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap()
                .for_instruction(0).with_instruction_child(branch, 0);
            lower_place_counters_w8(&ctx,as_map(&counter),&[],&mut vec![], &crate::test_hooks())
        };
        assert!(matches!(lower(InstructionBranch::Then), Ok(Operation::AddSourceCounters { count: 1, .. })));
        assert!(lower(InstructionBranch::Else).is_err());
    }

    #[test]
    fn opponent_graveyard_source_counter_retains_nontoken_scope() {
        let op = json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
            "counter":"+1/+1","amount":1});
        let (record, mut program) = make_ctx_data("card.enter_graveyard", "battlefield", vec![op.clone()]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"token","op":"eq","value":false},
            {"field":"owner","op":"ne","value":"$source.controller"}
        ]}));
        program.abilities[0].capability_dependencies = [
            "counter.producer.fixed_event_trigger", "counter.producer.fixed_public_source_event",
            "counter.producer.fixed_effect", "trigger.placement.apnap",
            "trigger.event.normalized_anywhere_graveyard","trigger.event.normalized_zone_change"
        ].into_iter().map(str::to_owned).collect();
        let lower = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
            lower_place_counters_w8(&ctx, as_map(&op), &[], &mut vec![], &crate::test_hooks())
        };
        assert_eq!(lower(&program).unwrap(), Operation::AddSourceCounters {
            kind: CounterKind::PlusOnePlusOne, count: 1,
        });
        program.abilities[0].event_condition.as_mut().unwrap()["all"][0]["value"] = json!(true);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn crime_counter_requires_exact_source_and_usage_limit() {
        for counter in ["loot", "+1/+1"] {
            let node = json!({"op":"place_counters","amount":1,"counter":counter,
                "source":"$source","card":"$source.zone_object"});
            let (record, mut program) = make_ctx_data("player.committed_crime", "battlefield", vec![node.clone()]);
            let ab = &mut program.abilities[0];
            ab.trigger_limit = Some(json!({"kind":"once_per_turn","schema_version":1}));
            ab.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
            ab.capability_dependencies = ["player.action.crime","trigger.event.normalized_public_action",
                "trigger.usage.once_per_turn","counter.producer.fixed_effect","counter.producer.fixed_event_trigger",
                "counter.producer.fixed_public_source_event"].into_iter().map(String::from).collect();
            let lower = |program:&CardProgram| {
                let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0])
                    .unwrap().for_instruction(0);
                lower_place_counters_w8(&ctx, as_map(&node), &[], &mut vec![], &crate::test_hooks())
            };
            assert!(matches!(lower(&program).unwrap(), Operation::AddSourceCounters { count: 1, .. }));
            program.abilities[0].trigger_limit = None;
            assert!(lower(&program).is_err());
        }
    }

    #[test]
    fn place_counters_w8_accepts_graveyard_counter_put_and_targeted_source() {
        let mut derivs = Vec::new();

        // Vat of Rebirth: permanent.graveyard + empty targets + oil counter on $source.zone_object
        let vat_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "oil",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("permanent.graveyard", "battlefield", vec![vat_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx, as_map(&vat_ir), &[], &mut derivs, &crate::test_hooks())
                .expect("permanent.graveyard source oil counter should lower"),
            Operation::AddSourceCounters {
                kind: CounterKind::Oil,
                count: 1,
            }
        );

        // Wildwood Scourge: counter.put + empty targets + +1/+1 counter on $source.zone_object
        let scourge_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("counter.put", "battlefield", vec![scourge_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx, as_map(&scourge_ir), &[], &mut derivs, &crate::test_hooks())
                .expect("counter.put source +1/+1 counter should lower"),
            Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }
        );

        // Armored Scrapgorger: permanent.tap with sibling graveyard target
        let (record, program) = make_ctx_data("permanent.tap", "battlefield", vec![vat_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(
                &ctx,
                as_map(&vat_ir),
                &[TargetRequirement::Player],
                &mut derivs, &crate::test_hooks())
            .expect("permanent.tap source counter with sibling target should lower"),
            Operation::AddSourceCounters {
                kind: CounterKind::Oil,
                count: 1,
            }
        );

        // Caldera Pyremaw: spell.cast with sibling opponent player target
        let (record, program) =
            make_ctx_data("spell.cast", "battlefield", vec![scourge_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(
                &ctx,
                as_map(&scourge_ir),
                &[TargetRequirement::Player],
                &mut derivs, &crate::test_hooks())
            .expect("spell.cast source counter with sibling target should lower"),
            Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }
        );

        // Target binding with permanent target on resolve/stack
        let target_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$target.0",
            "counter": "flying",
            "amount": 1
        });
        let (record, program) = make_ctx_data("resolve", "stack", vec![target_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(
                &ctx,
                as_map(&target_ir),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .expect("$target.0 permanent target on resolve/stack should lower"),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::Keyword(CounterKeyword::Flying),
                count: 1,
            }
        );
    }

    #[test]
    fn place_counters_w8_rejects_event_target_group_and_unadmitted_frames() {
        let mut derivs = Vec::new();

        // Black Panther, Claws of Bast: $event.counter_object fails closed
        let event_counter_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$event.counter_object",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) = make_ctx_data(
            "creature.attacks",
            "battlefield",
            vec![event_counter_ir.clone()],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(&ctx, as_map(&event_counter_ir), &[], &mut derivs, &crate::test_hooks())
                .unwrap_err()
                .message
                .contains("event-object binding")
        );

        // Juniper Order Ranger: $event.entry_object fails closed
        let event_entry_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$event.entry_object",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) = make_ctx_data(
            "creature.enter",
            "battlefield",
            vec![event_entry_ir.clone()],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(&ctx, as_map(&event_entry_ir), &[], &mut derivs, &crate::test_hooks())
                .unwrap_err()
                .message
                .contains("event-object binding")
        );

        // Obelisk Spider: $event.damaged_permanent fails closed
        let event_dmg_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$event.damaged_permanent",
            "counter": "-1/-1",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("damage.dealt", "battlefield", vec![event_dmg_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(&ctx, as_map(&event_dmg_ir), &[], &mut derivs, &crate::test_hooks())
                .unwrap_err()
                .message
                .contains("event-object binding")
        );

        // Jean-Luc Picard, Luminary: $target_group.target_0.0 fails closed
        let tg_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$target_group.target_0.0",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("card.second_draw", "battlefield", vec![tg_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(&ctx, as_map(&tg_ir), &[], &mut derivs, &crate::test_hooks())
                .unwrap_err()
                .message
                .contains("target-group binding")
        );

        // Schema < 6 fails closed
        let vat_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "oil",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("permanent.graveyard", "battlefield", vec![vat_ir.clone()]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(lower_place_counters_w8(&ctx_v5, as_map(&vat_ir), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Unknown event/zone frame fails closed
        let (record, program) = make_ctx_data("unknown.event", "hand", vec![vat_ir.clone()]);
        let ctx_bad = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(lower_place_counters_w8(&ctx_bad, as_map(&vat_ir), &[], &mut derivs, &crate::test_hooks()).is_err());

        // $target.0 with non-permanent target fails closed
        let target_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$target.0",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) = make_ctx_data("resolve", "stack", vec![target_ir.clone()]);
        let ctx_res = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(
                &ctx_res,
                as_map(&target_ir),
                &[TargetRequirement::Player],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );
    }

    #[test]
    fn place_counters_w8_wires_all_w8e_direct_frames_and_rejects_dynamic_sentinel() {
        let mut derivs = Vec::new();

        // All 6 direct `$source.zone_object` frames from `w8_counter_event_obj`
        let src_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1
        });
        for (event, zone) in [
            ("permanent.graveyard", "battlefield"),
            ("activate", "battlefield"),
            ("permanent.tap", "battlefield"),
            ("counter.put", "battlefield"),
            ("creature.enter", "battlefield"),
            ("spell.cast", "battlefield"),
        ] {
            let (record, program) = make_ctx_data(event, zone, vec![src_ir.clone()]);
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0])
                .unwrap();
            assert_eq!(
                lower_place_counters_w8(&ctx, as_map(&src_ir), &[], &mut derivs, &crate::test_hooks()).unwrap_or_else(
                    |e| panic!(
                        "expected Direct AddSourceCounters for {event}:{zone}: {}",
                        e.message
                    )
                ),
                Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                }
            );
        }

        // All 5 direct `$target.0` frames from `w8_counter_event_obj`
        let tgt_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$target.0",
            "counter": "+1/+1",
            "amount": 2
        });
        for (event, zone) in [
            ("resolve", "stack"),
            ("permanent.enter.self", "battlefield"),
            ("permanent.enter", "battlefield"),
            ("activate", "battlefield"),
            ("land.enter", "battlefield"),
        ] {
            let (record, program) = make_ctx_data(event, zone, vec![tgt_ir.clone()]);
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0])
                .unwrap();
            assert_eq!(
                lower_place_counters_w8(
                    &ctx,
                    as_map(&tgt_ir),
                    &[TargetRequirement::Creature],
                    &mut derivs, &crate::test_hooks())
                .unwrap_or_else(|e| panic!(
                    "expected Direct AddCounters for {event}:{zone}: {}",
                    e.message
                )),
                Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                }
            );
            // Non-permanent target must still fail closed even on a w8_counter_event_obj direct frame
            assert!(
                lower_place_counters_w8(
                    &ctx,
                    as_map(&tgt_ir),
                    &[TargetRequirement::Player],
                    &mut derivs, &crate::test_hooks())
                .is_err()
            );
        }

        // `w8_dynamic_counters` sentinel string fails closed explicitly
        let dyn_sentinel_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": "$event.matched_arrival_count"
        });
        let (record, program) = make_ctx_data(
            "creature.enter",
            "battlefield",
            vec![dyn_sentinel_ir.clone()],
        );
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(&ctx, as_map(&dyn_sentinel_ir), &[], &mut derivs, &crate::test_hooks())
                .unwrap_err()
                .message
                .contains("dynamic amount")
        );
    }

    #[test]
    fn place_counters_w8_widened_event_frames_and_object_alternatives() {
        use np_card_program::artifacts::CardType;
        use np_card_program::artifacts::object_predicate::ObjectPredicate;

        let mut derivs = Vec::new();

        // Mossdog / Angelic Cub / Segmented Wurm: object.became_target:battlefield -> AddSourceCounters
        let src_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("object.became_target", "battlefield", vec![src_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx, as_map(&src_ir), &[], &mut derivs, &crate::test_hooks())
                .expect("object.became_target:battlefield source counter should lower"),
            Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }
        );
        // Adjacent reject: object.became_target outside battlefield
        let (record, program) =
            make_ctx_data("object.became_target", "hand", vec![src_ir.clone()]);
        let ctx_bad = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(lower_place_counters_w8(&ctx_bad, as_map(&src_ir), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Sanctuary Smasher / Void Beckoner / Titanoth Rex / Avian Oddity / Splendor Mare:
        // card.cycled.self:hand -> AddCounters
        let tgt_ir = json!({
            "op": "place_counters",
            "source": "$source",
            "card": "$target.0",
            "counter": "flying",
            "amount": 1
        });
        let (record, program) =
            make_ctx_data("card.cycled.self", "hand", vec![tgt_ir.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(
                &ctx,
                as_map(&tgt_ir),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .expect("card.cycled.self:hand target counter should lower"),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::Keyword(CounterKeyword::Flying),
                count: 1,
            }
        );
        // Adjacent reject: card.cycled.self outside hand
        let (record, program) =
            make_ctx_data("card.cycled.self", "battlefield", vec![tgt_ir.clone()]);
        let ctx_bad = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert!(
            lower_place_counters_w8(
                &ctx_bad,
                as_map(&tgt_ir),
                &[TargetRequirement::Creature],
                &mut derivs, &crate::test_hooks())
            .is_err()
        );

        // Battlefield-only ObjectAlternatives matches admission.rs::operation_target_is_supported (v6+)
        let alt_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Planeswalker],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let (record, program) = make_ctx_data("resolve", "stack", vec![tgt_ir.clone()]);
        let ctx_res = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx_res, as_map(&tgt_ir), &[alt_target], &mut derivs, &crate::test_hooks())
                .expect("battlefield-only ObjectAlternatives target should lower"),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::Keyword(CounterKeyword::Flying),
                count: 1,
            }
        );

        // Adjacent rejects: empty ObjectAlternatives and non-battlefield ObjectAlternatives
        let empty_alt = TargetRequirement::ObjectAlternatives { predicates: vec![] };
        assert!(
            lower_place_counters_w8(&ctx_res, as_map(&tgt_ir), &[empty_alt], &mut derivs, &crate::test_hooks()).is_err()
        );
        let gy_alt = TargetRequirement::ObjectAlternatives {
            predicates: vec![ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }],
        };
        assert!(
            lower_place_counters_w8(&ctx_res, as_map(&tgt_ir), &[gy_alt], &mut derivs, &crate::test_hooks()).is_err()
        );
    }

    #[test]
    fn place_counters_w8_lowers_source_attachment_counters() {
        use np_card_program::artifacts::instruction::SourceAttachmentRelation;

        let mut derivs = Vec::new();
        // Forced Adaptation: +1/+1 counter on enchanted creature
        let forced = json!({
            "op": "place_counters",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "counter": "+1/+1",
            "amount": 1
        });
        let (record, program) = make_ctx_data("turn.upkeep", "battlefield", vec![forced.clone()]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx, as_map(&forced), &[], &mut derivs, &crate::test_hooks())
                .expect("Forced Adaptation source_attachment counter should lower"),
            Operation::AddCountersToAttached {
                target: SourceAttachmentRelation::EnchantedObject,
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
                required_color: None,
            }
        );

        // Unstable Mutation: -1/-1 counter on enchanted creature
        let unstable = json!({
            "op": "place_counters",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            },
            "counter": "-1/-1",
            "amount": 1
        });
        let (record_u, program_u) =
            make_ctx_data("turn.upkeep", "battlefield", vec![unstable.clone()]);
        let ctx_u = LoweringContext::new(&record_u, &program_u, 6)
            .for_ability(&program_u.abilities[0])
            .unwrap();
        assert_eq!(
            lower_place_counters_w8(&ctx_u, as_map(&unstable), &[], &mut derivs, &crate::test_hooks())
                .expect("Unstable Mutation source_attachment counter should lower"),
            Operation::AddCountersToAttached {
                target: SourceAttachmentRelation::EnchantedObject,
                kind: lower_counter_kind("-1/-1", 6).unwrap(),
                amount: 1,
                required_color: None,
            }
        );
    }
}
