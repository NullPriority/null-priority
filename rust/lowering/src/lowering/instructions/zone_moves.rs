//! Destroy, bounce, return-from-graveyard, exile, reanimate, linked exile, and shuffle moves.

mod destruction_conditions;
mod return_conditions;
mod source_sacrifice;
mod graveyard_cohorts;

use self::destruction_conditions::{lower_destroy_same_name, lower_destroy_target_players_permanents, lower_kicked_entry_destruction};
pub(super) use self::return_conditions::{
    lower_battlefield_then_own_graveyard_return, lower_optional_target_owner_reanimation,
};
pub(in crate::lowering) use self::return_conditions::{
    uses_battlefield_then_own_graveyard_return, uses_graveyard_reanimation_target_group,
};
use self::return_conditions::{graveyard_life_return, lower_return_to_hand_draw, paid_graveyard_combat_return};
use self::source_sacrifice::{lower_source_sacrifice_reflexive_search, lower_source_sacrifice_spirit_group};
use self::graveyard_cohorts::{lower_opponent_creatures_by_island_count, lower_own_artifact_return_with_haste, lower_own_graveyard_creatures_by_power, lower_own_graveyard_return_by_paid_x};
pub(super) use self::graveyard_cohorts::lower_small_graveyard_creatures_then_counter;

pub(crate) mod bounce_bounce_multi;
pub(crate) mod bounce_exile_phase;
pub(crate) mod conditional;
pub(crate) mod context_return;
pub(crate) mod context_return_reanimate_ext;
pub(crate) mod destruction_destroy_regen;
pub(crate) mod destruction_removal_sac;
pub(crate) mod exile_exile_phase;

pub(crate) fn is_self_entry_spent_graveyard_return(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ability| {
        ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
            && ability.effects == [serde_json::json!({
                "op": "etb_mana_spent_graveyard_return", "etb_mana_spent_return_version": 1,
                "max_mana_value_source": "self_entry_mana_spent_total", "permanent_only": true,
                "types_none": ["creature", "land"], "controller": "$controller",
                "destination": "battlefield"
            })]
            && ["casting.payment.mana_unit_counts", "target.revalidate_resolution",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "zone.change.destination_replacement", "zone.return.etb_mana_spent_graveyard_battlefield"]
                .into_iter().all(|capability| ability.has_capability(capability))
    })
}

pub(crate) fn lower_self_entry_spent_graveyard_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || !is_self_entry_spent_graveyard_return(ctx)
        || !ctx.current_ability.is_some_and(|ability| ability.effects[0].as_object() == Some(map))
        || targets != [TargetRequirement::self_entry_spent_graveyard_card()]
    {
        return Err(err("graveyard return requires the exact self-entry mana payment and target"));
    }
    Ok(Operation::Reanimate { target: 0, entry_counter: None })
}
pub(crate) mod exile_gy_exact_ops;
pub(crate) mod graveyard_exile_results;
pub(crate) mod exile_reanimate_gy;
pub(crate) mod from_hand;
pub(crate) mod graveyard_return_graveyard_hand_ext;
pub(crate) mod announced_move;
pub(crate) mod graveyard_return_gy_exact_ops;
pub(crate) mod graveyard_return_reanimate_gy;
pub(crate) mod reanimation_reanimate_ext;
pub(crate) mod reanimation_reanimate_gy;
pub(crate) mod put_graveyard_targets_in_library;
pub(crate) mod reattachment;
pub(crate) mod sacrifice_mana;
pub(crate) mod sacrifice_removal_sac;
pub(crate) mod sacrifice_sacrifice_opt;

pub(crate) mod bounce;
pub(crate) mod destruction;
mod mixed_exile;
pub(super) mod graveyard_history;
pub(crate) mod exile;
mod airbend;
pub(crate) mod graveyard_return;
pub(crate) mod reanimation;
pub(in crate::lowering) mod reanimation_riders;
pub(crate) mod sacrifice;
pub(crate) mod tuck;
pub(crate) mod unearth;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    EntryCounterOperand,
    LinkedReturnDestination,
    Operation,
    PublicZoneSelection,
    RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::recipient::DestructionBatch;
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::{ExileLinkLifetime, LibraryPosition, Zone};
use super::super::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    as_u16,
    err,
    is_spell_source,
    str_field,
};
use super::super::predicates::{
    lower_mana_value_filter,
    lower_object_predicate,
    lower_object_predicate_ext,
    parse_card_type,
};
use super::lower_counter_kind;

use super::helpers::*;
use super::control_stack_turns::fail_missing_variant;
use super::permanent_state::parse_regeneration;

pub(super) fn lower_death_return_with_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::CounterKind;

    if ctx.schema_version < 6 {
        return Err(err("death_return_with_counter requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("death_return_with_counter does not accept targets"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "card",
            "departure_counters",
            "entry_counter",
            "expected_zone_change_counter",
            "player",
            "prohibited_counter",
            "rule_id",
            "source",
        ],
    )?;
    if str_field(map, "card") != Some("$source")
        || str_field(map, "departure_counters") != Some("$context.death_return_counter_snapshot")
        || str_field(map, "expected_zone_change_counter")
            != Some("$context.card_zone_change_counter")
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "source") != Some("$stack")
    {
        return Err(err(
            "death_return_with_counter requires exact source, snapshot, zone-change counter, player, and stack bindings",
        ));
    }
    let entry_counter_str = str_field(map, "entry_counter")
        .ok_or_else(|| err("death_return_with_counter `entry_counter` must be a string"))?;
    let prohibited_counter_str = str_field(map, "prohibited_counter")
        .ok_or_else(|| err("death_return_with_counter `prohibited_counter` must be a string"))?;
    if entry_counter_str != prohibited_counter_str {
        return Err(err(
            "death_return_with_counter requires `entry_counter` to match `prohibited_counter`",
        ));
    }
    let rule_id = str_field(map, "rule_id")
        .ok_or_else(|| err("death_return_with_counter `rule_id` must be a string"))?;
    let entry_counter = match (rule_id, entry_counter_str) {
        ("702.79a", "-1/-1") => CounterKind::MinusOneMinusOne,
        ("702.93a", "+1/+1") => CounterKind::PlusOnePlusOne,
        _ => {
            return Err(err(format!(
                "death_return_with_counter unsupported rule_id/counter pair `{rule_id}` / `{entry_counter_str}`"
            )));
        }
    };
    Ok(Operation::DeathReturnWithCounter { entry_counter })
}

pub(super) fn lower_exile_public_graveyard_targets_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match crate::lowering::instructions::zone_moves::exile_gy_exact_ops::lower_exile_public_graveyard_targets(
        ctx,
        map,
        targets,
        derivatives,
    ) {
        Ok(op) => Ok(op),
        Err(existing_err) => crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_public_graveyard_targets(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn is_extended_destroy_shape(map: &Map<String, Value>) -> bool {
    map.contains_key("followup")
        || map.contains_key("revolt_mana_value_destruction_version")
        || map.contains_key("conditional_destroy_target_state")
        || map.contains_key("target_condition")
        || map.get("card").is_some_and(Value::is_object)
        || map.get("card").and_then(Value::as_str).is_some_and(|raw| {
            raw == "$source.zone_object"
                || raw.starts_with("$event.")
                || raw.starts_with("$target_group.")
        })
}

pub(super) fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.get("followup").is_some_and(|followup|
        followup["kind"] == "destroyed_creature_toughness_life")
    {
        return destruction_destroy_regen::lower_destroyed_creature_toughness_life(ctx, map, targets);
    }
    if map.get("followup").and_then(|rider| rider.get("kind")).and_then(Value::as_str)
        == Some("nonbasic_land_source_untap")
    {
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        use _np_rules_native::game::state::Zone;
        let invalid = || err("nonbasic land and untap needs the exact paid land destruction activation");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let exact = serde_json::json!({
            "op":"destroy","card":"$target.0",
            "followup":{"kind":"nonbasic_land_source_untap","schema_version":1}
        });
        if ctx.schema_version != 6 || !ctx.is_current_face(ability)
            || ability.event != "activate" || ability.active_zone != "battlefield"
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
            || !matches!(ability.effects.as_slice(), [sole] if sole == &exact)
            || Some(map) != exact.as_object()
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield] && predicate.types_any == [CardType::Land])
            || !["permanent.destroy.effect", "permanent.destroy.nonbasic_target_source_untap",
                 "permanent.untap.effect", "target.revalidate_resolution"]
                .iter().all(|cap| ability.has_capability(cap))
            || crate::lowering::activations::printed_activation_line(ctx, ability)
                != Some("{B}{B}{B}, {T}: Destroy target land. If that land was nonbasic, untap this creature.")
        {
            return Err(invalid());
        }
        let mut base = map.clone();
        base.remove("followup");
        let destroy = lower_destroy_base(ctx, &base, targets, derivatives)?;
        return Ok(Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                    supertypes_none: vec!["basic".into()], ..ObjectPredicate::default()
                },
            }),
            then_body: vec![destroy.clone(), Operation::UntapSource],
            else_body: vec![destroy],
        });
    }
    if map.contains_key("resolution_target_color") {
        use _np_rules_native::game::artifacts::ObjectPredicate;
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::quantity::PublicCondition;
        use _np_rules_native::game::state::Zone;
        if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
            || targets.len() != 1 || !targets[0].is_battlefield_object()
        {
            return Err(err("resolution color destruction requires one permanent target"));
        }
        let color = super::control_stack_turns::counterspell::resolution_target_color(
            map, "destroy", "card",
        )?;
        let mut primitive = map.clone();
        primitive.remove("resolution_target_color");
        let destroy = lower_destroy_base(ctx, &primitive, targets, derivatives)?;
        return Ok(Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::TargetMatches {
                slot: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    colors_any: vec![color],
                    ..Default::default()
                },
            }),
            then_body: vec![destroy],
            else_body: Vec::new(),
        });
    }
    match lower_destroy_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            destruction::lower_destroy(ctx, map, targets, derivatives)
                .map_err(|w9_err| {
                    if ctx.schema_version >= 6 && is_extended_destroy_shape(map) {
                        w9_err
                    } else {
                        existing_err
                    }
                })
        }
    }
}

fn parse_target_group_slot_ref(
    raw: &str,
    ability: &super::super::input::AbilityIR,
    targets: &[TargetRequirement],
) -> Option<u8> {
    let rest = raw.strip_prefix("$target_group.")?;
    let (group_id, member_str) = rest.split_once('.')?;
    if group_id.is_empty() || member_str != "0" {
        return None;
    }
    let groups = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|schema| schema.get("groups"))
        .and_then(Value::as_array)?;
    if groups.len() != targets.len() {
        return None;
    }
    let (idx, group_val) = groups.iter().enumerate().find(|(_, group)| {
        group
            .as_object()
            .and_then(|g| g.get("id"))
            .and_then(Value::as_str)
            == Some(group_id)
    })?;
    let group_obj = group_val.as_object()?;
    let single_member = match (group_obj.get("count"), group_obj.get("max")) {
        (Some(count), None) => count.as_u64() == Some(1),
        (None, Some(max)) => max.as_u64() == Some(1),
        _ => false,
    };
    if !single_member {
        return None;
    }
    u8::try_from(idx).ok()
}

fn lower_destroy_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"])?;
        if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err("legacy destroy requires `$target.0` creature target"));
    }

    if ctx.schema_version >= 6 && crate::lowering::attachments::source_source_attachment::is_source_attachment_card(map)
    {
        return crate::lowering::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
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
        && is_permanent_or_alternatives_target_list(targets, ctx.schema_version);
    if !selected_source_sacrifice {
        require_resolving_source(ctx, true, ctx.schema_version >= 6)?;
    }

    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") {
        3
    } else {
        2
    };
    let card_ref = str_field(map, "card");
    let target_slot = if ctx.schema_version >= 6 {
        match card_ref.and_then(|raw| {
            parse_target_slot_ref(raw)
                .or_else(|| parse_target_group_slot_ref(raw, ability, targets))
        }) {
            Some(slot) => match targets.get(usize::from(slot)) {
                Some(req)
                    if is_permanent_or_alternatives_target_list(
                        std::slice::from_ref(req),
                        ctx.schema_version,
                    ) =>
                {
                    Some(slot)
                }
                _ => None,
            },
            None => None,
        }
    } else if card_ref == Some("$target.0")
        && is_permanent_or_alternatives_target_list(targets, ctx.schema_version)
    {
        Some(0)
    } else {
        None
    };
    let Some(slot) = target_slot.filter(|_| map.len() == expected_len) else {
        return Err(err(
            "targeted destruction requires the exact announced permanent",
        ));
    };
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot },
            regeneration,
        },
    })
}

pub(super) fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("kicked_entry_destruction") {
        return lower_kicked_entry_destruction(ctx, map, targets);
    }
    if let Some(set) = map.get("set").and_then(Value::as_object) {
        if str_field(set, "selection_kind") == Some("same_name_anchored_destruction") {
            return lower_destroy_same_name(ctx, map, set, targets);
        }
        if str_field(set, "controller_relation") == Some("target_player") {
            return lower_destroy_target_players_permanents(ctx, map, set, targets);
        }
    }
    if let Some(set) = map.get("set").and_then(Value::as_object)
        && str_field(set, "selection_kind") == Some("attached_permanent_destruction")
    {
        if str_field(set, "scope") == Some("curses_on_actor") {
            return destruction_removal_sac::lower_curses_attached_to_controller(ctx, map, targets);
        }
        use _np_rules_native::game::artifacts::instruction::AttachedDestructionScope as Scope;
        let fail = || err("attached_permanent_destruction requires its exact selector, target and source");
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || !has_all_caps(ctx, &["permanent.destroy.attached_set", "permanent.destroy.fixed_set"])
            || str_field(map, "op") != Some("destroy_all")
            || str_field(map, "source") != Some("$source")
            || !super::super::context::exact_keys(map, &["op", "set", "source"])
            || !super::super::context::exact_keys(set, &["schema_version", "scope", "target_ref", "selection_kind"])
            || as_u16(&set["schema_version"]) != Some(1)
        {
            return Err(fail());
        }
        let scope = match str_field(set, "scope") {
            Some("equipment_on_creature") => Scope::EquipmentOnCreature,
            Some("auras_on_land") => Scope::AurasOnLand,
            Some("auras_equipment_on_creature") => Scope::AurasEquipmentOnCreature,
            Some("flying_creature_and_equipment") => Scope::FlyingCreatureAndEquipment,
            Some("creatures_and_attached") => Scope::CreaturesAndAttached,
            _ => return Err(fail()),
        };
        let ab = require_ability(ctx)?;
        let exact_body = match scope {
            Scope::EquipmentOnCreature => is_spell_source(ctx)
                && ctx.current_instruction_index == Some(1)
                && matches!(ab.effects.as_slice(), [damage, _] if damage == &serde_json::json!({
                    "op":"damage","amount":5,"target":"$target.0","source":"$source"
                })),
            _ => ctx.current_instruction_index == Some(0)
                && ab.effects.len() == 1
                && if scope == Scope::AurasOnLand {
                    is_event_zone(ctx, "creature.attacks", "battlefield")
                        && ctx.has_capability("trigger.event.normalized_self_attack")
                } else {
                    is_spell_source(ctx)
                },
        };
        let exact_ref = if scope == Scope::CreaturesAndAttached {
            set["target_ref"].is_null()
        } else {
            str_field(set, "target_ref") == Some("$target.0")
                && ctx.has_capability("target.revalidate_resolution")
        };
        if !exact_body || !exact_ref || !scope.accepts_targets(targets) {
            return Err(fail());
        }
        return Ok(Operation::DestroyAttachedSet { scope });
    }
    if map.get("set").and_then(|set| set.get("mana_value_filter"))
        .and_then(|filter| filter.get("value")).is_some_and(Value::is_object)
    {
        return lower_dynamic_mana_value_sweep(ctx, map, targets);
    }
    match lower_destroy_all_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => match destruction::lower_destroy_all(ctx, map, targets, derivatives) {
            Ok(op) => Ok(op),
            Err(destruction_err) => {
                match crate::lowering::instructions::zone_moves::destruction_removal_sac::lower_destroy_all_source_incarnation(
                    ctx,
                    map,
                    targets,
                    derivatives,
                ) {
                    Ok(op) => Ok(op),
                    Err(sac_err) => {
                        if ctx.schema_version >= 6
                            && map.contains_key("followup")
                            && targets.is_empty()
                        {
                            Err(destruction_err)
                        } else if map
                            .get("set")
                            .and_then(Value::as_object)
                            .is_some_and(|s| s.contains_key("selection_kind"))
                            || !targets.is_empty()
                            || map.contains_key("followup")
                        {
                            Err(sac_err)
                        } else {
                            Err(destruction_err)
                        }
                    }
                }
            }
        },
    }
}

fn lower_dynamic_mana_value_sweep(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::SweepManaValue;
    use serde_json::json;
    let fail = || err("dynamic mana value sweep requires the exact source, count and battlefield set");
    let ab = require_ability(ctx)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0) || ab.effects.len() != 1
        || !has_all_caps(ctx, &["permanent.destroy.fixed_set", "state_query.permanent.mana_value_filter"])
        || str_field(map, "op") != Some("destroy_all") || str_field(map, "source") != Some("$source")
    {
        return Err(fail());
    }
    let counter_step = is_event_zone(ctx, "step.begin", "battlefield");
    if counter_step && map.contains_key("regeneration_prohibited") {
        require_exact_keys(map, &["op", "source", "set", "regeneration_prohibited"])?;
    } else {
        require_exact_keys(map, &["op", "source", "set"])?;
    }
    let set = map["set"].as_object().ok_or_else(fail)?;
    require_exact_keys(set, &["controller_relation", "target_controller", "query",
        "exclude_source", "mana_value_filter"])?;
    if str_field(set, "controller_relation") != Some("any") || !set["target_controller"].is_null()
        || set["exclude_source"].as_bool() != Some(false)
    {
        return Err(fail());
    }
    let filter = set["mana_value_filter"].as_object().ok_or_else(fail)?;
    require_exact_keys(filter, &["comparison", "schema_version", "value"])?;
    if as_u16(&filter["schema_version"]) != Some(1) {
        return Err(fail());
    }
    let comparison = str_field(filter, "comparison");
    let value = &filter["value"];
    let bound = if counter_step {
        use _np_rules_native::game::artifacts::CounterKind;
        let step_ok = ["draw", "end_step"].into_iter().any(|step| {
            let player = json!({"field":"player","op":"eq","value":"$source.controller"});
            let boundary = json!({"field":"step","op":"eq","value":step});
            ab.event_condition.as_ref() == Some(&json!({"all":[player,boundary]}))
                || ab.event_condition.as_ref() == Some(&json!({"all":[boundary,player]}))
        });
        let counter_name = value.get("counter_name").and_then(Value::as_str).ok_or_else(fail)?;
        if !step_ok || comparison != Some("equal")
            || !has_all_caps(ctx, &["quantity_expression.scalar_effect_amount",
                "trigger.effect.fixed_event", "trigger.placement.apnap"])
            || ![false, true].into_iter().any(|legacy_null_history_count| {
                let mut expected = json!({"kind":"scalar_effect_amount","schema_version":2,
                    "origin":"source_characteristic","characteristic":null,"counter_name":counter_name,
                    "coefficient":1,"binding_id":null,"history_fact":null});
                if legacy_null_history_count { expected["history_count"] = Value::Null; }
                *value == expected
            })
        {
            return Err(fail());
        }
        let counter = match counter_name {
            "age" => CounterKind::Age,
            "+1/+1" => CounterKind::PlusOnePlusOne,
            _ => return Err(fail()),
        };
        SweepManaValue::SourceCounter { counter, regeneration: parse_regeneration(map)? }
    } else if is_event_zone(ctx, "spell.cast", "battlefield")
        && has_all_caps(ctx, &["quantity_expression.cast_spell_mana_value",
            "quantity_expression.scalar_effect_amount", "state_query.permanent.cast_spell_mana_value_filter",
            "trigger.event.normalized_spell_cast"])
        && comparison == Some("equal")
        && value == &json!({"kind":"scalar_effect_amount","schema_version":8,
            "origin":"committed_cast_spell_mana_value","characteristic":"mana_value",
            "coefficient":1,"binding_id":null,"history_fact":null})
    {
        SweepManaValue::CastSpell
    } else if is_spell_source(ctx)
        && comparison == Some("equal")
        && ctx.has_capability("quantity_expression.declared_effect_amount")
        && value == &json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
    {
        require_announced_x(ctx)?;
        SweepManaValue::EqualPaidX
    } else if is_spell_source(ctx)
        && comparison == Some("at_most")
        && ctx.has_capability("quantity_expression.declared_effect_amount")
        && value == &json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
    {
        if has_all_caps(ctx, &["casting.additional_cost.announced_x_life",
            "casting.additional_cost.fixed_life_payment"])
        {
            if ab.cost_schema.as_ref() != Some(&json!({"additional_costs":[
                {"kind":"announced_x_life","parameter":"x","schema_version":1}
            ]})) {
                return Err(fail());
            }
        } else {
            require_announced_x(ctx)?;
        }
        SweepManaValue::AtMostPaidX
    } else if comparison == Some("at_most")
        && value == &json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
        && super::super::activations::verified_fixed_discard_x(
            ctx, 1, _np_rules_native::game::artifacts::ManaColor::Red,
        )?
    {
        if set["query"] != json!({
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
            "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
            "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
            "types_all":["artifact"],"types_any":[],"zones":["battlefield"]
        }) { return Err(fail()); }
        SweepManaValue::AtMostPaidX
    } else {
        let cost = ab.cost_schema.as_ref().ok_or_else(fail)?;
        if !is_event_zone(ctx, "activate", "battlefield")
            || !ctx.has_capability("activation.source_zone_change.fixed")
            || cost.get("sacrifice_source").and_then(Value::as_bool) != Some(true)
        {
            return Err(fail());
        }
        if value == &json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
            && has_all_caps(ctx, &["activation.mana_cost.announced_x",
                "activation.mana_cost.announced_x_source_sacrifice",
                "quantity_expression.declared_effect_amount"])
            && matches!(cost.get("announced_x_symbols").and_then(Value::as_u64), Some(1 | 2))
        {
            match comparison {
                Some("equal") => SweepManaValue::EqualPaidX,
                Some("at_most") => SweepManaValue::AtMostPaidX,
                _ => return Err(fail()),
            }
        } else {
            let counter = value.get("counter_name").and_then(Value::as_str).ok_or_else(fail)?;
            if !ctx.has_capability("quantity_expression.scalar_effect_amount")
                || comparison != Some("equal")
                || value != &json!({"kind":"scalar_effect_amount","schema_version":2,
                    "origin":"source_characteristic","characteristic":null,"counter_name":counter,
                    "coefficient":1,"binding_id":null,"history_fact":null})
            {
                return Err(fail());
            }
            match counter {
                "charge" => SweepManaValue::ChargeCounters,
                "fuse" => SweepManaValue::FuseCounters,
                _ => return Err(fail()),
            }
        }
    };
    let predicate = lower_object_predicate(
        &set["query"], &[Zone::Battlefield], parse_controller_relation("any")?,
        false, ctx.schema_version, false, false,
    )?;
    if predicate.mana_value.is_some() {
        return Err(fail());
    }
    Ok(Operation::DestroyByManaValue { predicate, bound })
}

fn lower_destroy_all_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() || str_field(map, "source") != Some("$source")
    {
        return Err(err("destroy_all requires V3+, no targets, and `$source`"));
    }
    let regeneration = parse_regeneration(map)?;
    let expected_len = if map.contains_key("regeneration_prohibited") {
        4
    } else {
        3
    };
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
            return Err(err(
                "mana_value_filter and counter_absence sweeps require schema version 6+",
            ));
        }
        if !is_spell_source(ctx) && !activated_counter_sweep {
            return Err(err(
                "mass destruction mode requires a resolving spell or sacrifice sweep",
            ));
        }
        if has_counter_absence && !ctx.has_capability("state_query.permanent.counter_absence") {
            return Err(err(
                "counter_absence mass destruction requires its capability dependency",
            ));
        }
        if has_mv && !ctx.has_capability("state_query.permanent.mana_value_filter") {
            return Err(err(
                "mana_value_filter mass destruction requires its capability dependency",
            ));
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
    require_resolving_source(ctx, true, ctx.schema_version >= 6)?;
    let recipient = lower_battlefield_group(&map["set"], true, ctx.schema_version)?;
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: recipient,
            regeneration,
        },
    })
}

pub(super) fn lower_self_combat_return_to_hand(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>,
    targets: &[TargetRequirement], _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() || !ctx.current_ability.is_some_and(|ability| {
        crate::lowering::triggers::combat::damage::is_self_combat_return(ctx.schema_version, ability)
            && ability.effects[0].as_object() == Some(map)
    }) {
        return Err(err("self combat return requires the same authenticated damage ability"));
    }
    Ok(Operation::ReturnSourceToHand)
}

#[cfg(test)]
#[test]
fn self_combat_return_checks_its_damage_event_before_consuming_the_source() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::{AbilityKind, DamageSourceRelation, TriggerEvent};
    let mut ability = AbilityIR {
        event: "combat_damage_dealt".into(), active_zone: "battlefield".into(), trust_level: "trusted".into(),
        effects: vec![serde_json::json!({"op":"leyline_phantom_combat_damage_return_to_hand",
            "player":"$controller","version":1})],
        capability_dependencies: vec!["trigger.combat_damage.return_self_to_owners_hand".into()],
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        lower_self_combat_return_to_hand(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![])
    };
    assert!(matches!(crate::lowering::triggers::combat::damage::lower_self_combat_return(6, &ability).unwrap(),
        Some(AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered { filter, batch: true, .. } })
            if filter.source_relation == DamageSourceRelation::Source && filter.combat_only == Some(true)));
    assert_eq!(lower(&ability).unwrap(), Operation::ReturnSourceToHand);
    ability.effects[0]["player"] = serde_json::json!("$opponent");
    assert!(lower(&ability).is_err());
}

pub(super) fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map,"card")==Some("$event.permanent_object")
        && ctx.current_ability.is_some_and(|ability| {
            crate::lowering::triggers::combat::player_hit_results::return_permanent_dealer(ctx,ability)
        })
    {
        if !targets.is_empty() || !crate::lowering::triggers::combat::player_hit_results::root(ctx,map) {
            return Err(err("damage dealer return requires its exact untargeted hit result"));
        }
        return Ok(Operation::MoveEventCardToOwnerZone {
            destination:Zone::Hand, position:None, require_zone_change_counter:true,
        });
    }
    if map.contains_key("return_draw_if_controlled_version") {
        use _np_rules_native::game::artifacts::instruction_path::ReturnToHandCheck;
        require_exact_keys(map, &["op", "card", "return_draw_if_controlled_version"])?;
        if as_u16(&map["return_draw_if_controlled_version"]) != Some(1)
            || str_field(map, "op") != Some("bounce")
            || !matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield] && predicate.types_none.contains(&CardType::Land))
            || !has_all_caps(ctx, &["permanent.return.owner_hand", "target.permanent.characteristic_predicate"])
        {
            return Err(err("return-and-draw requires the exact nonland permanent target"));
        }
        return lower_return_to_hand_draw(ctx, map, ReturnToHandCheck::ControlledByActor);
    }
    match lower_bounce_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            bounce::lower_bounce(ctx, map, targets, derivatives)
                .or_else(|_| {
                    crate::lowering::instructions::zone_moves::destruction_removal_sac::lower_bounce_extended(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_bounce_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if ctx.schema_version >= 6 && str_field(map, "card") == Some("$target_group.clause_1.0") {
        let ability = require_ability(ctx)?;
        let declaration = serde_json::json!({"groups":[
            {"categories":["spell"],"id":"clause_0","max":1,"min":1,
                "source_exclusion":true,"zones":["stack"]},
            {"categories":["permanent"],"id":"clause_1","max":1,"min":1,"zones":["battlefield"]}
        ]});
        if is_spell_source(ctx) && ctx.current_mode.is_none() && ctx.current_instruction_index == Some(1)
            && ctx.instruction_child_depth == 0 && ability.target_schema.as_ref() == Some(&declaration)
            && matches!(ability.effects.as_slice(), [prefix, bounce] if bounce.as_object() == Some(map)
                && prefix == &serde_json::json!({"op":"counter_stack_target","stack":"$target_group.clause_0.0"}))
            && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }, permanent]
                if permanent.is_battlefield_object())
        {
            return Ok(Operation::ReturnToHand { target: 1 });
        }
        return Err(err("counter and bounce require distinct spell and permanent target roles"));
    }
    if str_field(map, "card") != Some("$target.0") {
        return Err(err("bounce requires `$target.0`"));
    }
    if targets == [TargetRequirement::Creature]
        || (ctx.schema_version >= 4 && is_battlefield_object_target(targets))
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err(
        "bounce requires a creature or V4+ battlefield permanent target",
    ))
}

pub(super) fn lower_madness_paid_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let expected = serde_json::json!({"categories":["card"],"count":1,"owner_relation":"any",
        "types_any":["creature"],"zones":["graveyard"]});
    if ctx.schema_version < 6 || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || !ability.has_coverage("madness")
        || !ability.has_capability("casting.madness.fixed_mana")
        || ability.target_schema.as_ref() != Some(&expected)
        || ability.event_condition != Some(serde_json::json!({"field":"madness_cost_paid_entry","op":"eq","value":true}))
        || targets.len() != 1 || crate::lowering::targets::lower_targets(ctx, &expected)?.as_slice() != targets
        || serde_json::json!({"op":"etb_if_madness_paid_return_gy","etb_if_madness_paid_return_gy_version":1,
            "etb_if_madness_paid_return_gy":{"card_filter":"creature","optional":true,"owner_relation":"any"}
        }).as_object() != Some(map)
    {
        return Err(err("madness arrival requires an optional single creature return from any graveyard"));
    }
    Ok(Operation::OptionalControlled {
        optional: _np_rules_native::game::artifacts::recipient::OptionalControlled {
            actor: RecipientRef::Controller, body: vec![Operation::ReturnToHand { target: 0 }],
        },
    })
}

pub(super) fn lower_return_graveyard_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("subtype_gy_return_power_life") {
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || !is_event_zone(ctx, "permanent.enter", "battlefield")
            || ability.effects.len() != 1 || !matches!(targets,
                [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
                if predicate.subtypes_any == ["elf"])
            || !has_all_caps(ctx, &["card.return.own_graveyard_to_owner_hand", "life.change.effect",
                "target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "trigger.subscription.fixed_multi_event", "zone.change.destination_replacement"])
            || Some(map) != serde_json::json!({
                "op":"return_graveyard_card_to_owner_hand","card":"$target.0",
                "subtype_gy_return_power_life":{"schema_version":1,"subtype":"elf"},
            }).as_object()
        {
            return Err(err("Elf power life gain requires its exact paired graveyard return"));
        }
        return Ok(Operation::ReturnElfCardAndGainPowerLife { target: 0 });
    }
    if let Some(followup) = map.get("graveyard_return_subtype_draw") {
        use _np_rules_native::game::artifacts::instruction_path::ReturnToHandCheck;
        let fail = || err("subtype return-and-draw requires the exact own-graveyard creature target");
        require_exact_keys(map, &["op", "card", "graveyard_return_subtype_draw"])?;
        let followup = followup.as_object().ok_or_else(fail)?;
        require_exact_keys(followup, &["schema_version", "subtype"])?;
        let subtype = req_str(followup, "subtype")?;
        if str_field(map, "op") != Some("return_graveyard_card_to_owner_hand")
            || as_u16(&followup["schema_version"]) != Some(115) || subtype != "zombie"
            || !matches!(targets, [target @ TargetRequirement::OwnGraveyard { .. }]
                if target.is_graveyard_creature_card())
            || !has_all_caps(ctx, &["card.return.own_graveyard_to_owner_hand", "zone.change.destination_replacement"])
        {
            return Err(fail());
        }
        return lower_return_to_hand_draw(
            ctx, map, ReturnToHandCheck::GraveyardCardSubtype { subtype: subtype.into() },
        );
    }
    match lower_return_graveyard_to_hand_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            match crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::lower_return_graveyard_card_to_owner_hand(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => Ok(op),
                Err(w9_err) => {
                    graveyard_return::lower_return_graveyard_card_to_owner_hand_w8(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    )
                    .map_err(|w8_err| LoweringError {
                        message: format!(
                            "{}; W9 fallback: {}; W8 fallback: {}",
                            existing_err.message, w9_err.message, w8_err.message
                        ),
                        upstream: existing_err.upstream || w9_err.upstream || w8_err.upstream,
                    })
                }
            }
        }
    }
}

fn lower_return_graveyard_to_hand_base(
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
    Err(err(
        "return_graveyard_card_to_owner_hand requires V3+ own_graveyard target",
    ))
}

pub(super) fn lower_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("stack_spell_exile") {
        return stack_exile::lower_untargeted(ctx, map, targets);
    }
    if let Some(op) = crate::lowering::linked_exile::activation_pair::lower(ctx, map, targets)? {
        return Ok(op);
    }
    match lower_exile_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            exile::lower_exile(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

pub(crate) mod stack_exile;

fn lower_exile_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    if let Some(card) = str_field(map, "card") {
        if card == "$target.0" && targets == [TargetRequirement::Creature] {
            return Ok(Operation::Exile { target: 0 });
        }
        if ctx.schema_version >= 6
            && let Some(slot) = parse_target_slot_ref(card)
            && targets.get(usize::from(slot)) == Some(&TargetRequirement::Creature)
        {
            return Ok(Operation::Exile { target: slot });
        }
    }
    Err(err("exile requires `$target.0` creature target"))
}

pub(super) fn lower_exile_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("exile_unless_subtype_life") {
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !is_spell_source(ctx)
            || require_ability(ctx)?.effects.len() != 1
            || !crate::lowering::targets::is_creature_target_list(targets)
            || !has_all_caps(ctx, &["life.change.effect", "permanent.exile.effect",
                "target.revalidate_resolution", "zone.change.destination_replacement"])
            || Some(map) != serde_json::json!({
                "op":"exile_permanent","card":"$target.0",
                "exile_unless_subtype_life":{"schema_version":114,"subtype":"human"},
            }).as_object()
        {
            return Err(err("exile toughness life result requires its exact creature target and Human condition"));
        }
        return Ok(Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target: 0 });
    }
    match lower_exile_permanent_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_permanent_v6(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_exile_permanent_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    let card_ref = str_field(map, "card");
    if ctx.schema_version < 6 {
        if card_ref != Some("$target.0")
            || targets.len() != 1
            || ctx.current_instruction_index != Some(0)
        {
            return Err(err(
                "exile_permanent requires a resolving spell targeting `$target.0` at index 0",
            ));
        }
        if is_spell_source(ctx) {
            let ability = require_ability(ctx)?;
            return match ability.effects.len() {
                1 if ctx.has_capability("permanent.exile.effect") => {
                    Ok(Operation::Exile { target: 0 })
                }
                2 if is_permanent_or_alternatives_target_list(targets, ctx.schema_version) => {
                    Ok(Operation::Exile { target: 0 })
                }
                _ => Err(err(
                    "exile_permanent lacks its admitted spell body or capability",
                )),
            };
        }
        return Err(err(
            "exile_permanent requires a resolving spell targeting `$target.0` at index 0",
        ));
    }
    let Some(slot) = card_ref.and_then(parse_target_slot_ref) else {
        return Err(err(
            "exile_permanent requires a resolving spell targeting `$target.<slot>`",
        ));
    };
    let Some(target_req) = targets.get(usize::from(slot)) else {
        return Err(err(
            "exile_permanent target slot is outside declared targets",
        ));
    };
    let target_ok = is_permanent_or_alternatives_target_list(
        std::slice::from_ref(target_req),
        ctx.schema_version,
    );
    if is_spell_source(ctx) {
        let ability = require_ability(ctx)?;
        return match ability.effects.len() {
            1 if slot == 0
                && ctx.current_instruction_index == Some(0)
                && ctx.has_capability("permanent.exile.effect") =>
            {
                Ok(Operation::Exile { target: 0 })
            }
            2 if target_ok => Ok(Operation::Exile { target: slot }),
            _ if target_ok && ctx.has_capability("permanent.exile.effect") => {
                Ok(Operation::Exile { target: slot })
            }
            _ => Err(err(
                "exile_permanent lacks its admitted spell body or capability",
            )),
        };
    }
    if slot == 0 && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0 && ctx.current_mode.is_none()
        && ctx.current_ability.is_some_and(crate::lowering::triggers::self_kicked_cast_land_exile)
        && matches!(targets, [TargetRequirement::Object { predicate }]
            if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land], ..Default::default() }))
    {
        return Ok(Operation::Exile { target: 0 });
    }
    if target_ok
        && ctx.current_instruction_index == Some(0)
        && targets.len() == 1
        && ctx.has_capability("permanent.exile.effect")
    {
        require_resolving_source(ctx, true, true)?;
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err(
        "exile_permanent requires a resolving spell targeting `$target.0` at index 0",
    ))
}

pub(super) fn lower_exile_public_graveyard_card(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "card") == Some("$source.graveyard_object") {
        use _np_rules_native::game::events::{InterveningCondition, SourceRoster};
        use _np_rules_native::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};
        require_exact_keys(map, &["op", "card"])?;
        let ability = require_ability(ctx)?;
        let declaration = crate::lowering::triggers::entry_and_zone::death::lower_dies_observer_extended(ability)?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "creature.dies", "graveyard")
            || !targets.is_empty() || ctx.has_instruction_children()
            || ability.target_schema.is_some() || ability.effects.len() != 1
            || !ctx.has_capability("card.exile.public_graveyard")
            || !declaration.is_some_and(|spec| spec.source == SourceRoster::Graveyard
                && spec.intervening == Some(InterveningCondition::SourceInZone { zone: Zone::Graveyard })
                && spec.filter == (DiesObserverFilter { require_creature: true,
                    owner: DiesOwnerRelation::NotSourceOwner, ..Default::default() }))
        {
            return Err(err("graveyard source exile requires an exact opponent-owned creature death and a live source clause"));
        }
        return Ok(Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None });
    }
    match lower_exile_public_graveyard_card_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => crate::lowering::instructions::zone_moves::exile_gy_exact_ops::lower_exile_public_graveyard_card(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            crate::lowering::instructions::zone_moves::exile_exile_phase::lower_exile_public_graveyard_card_v6(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_exile_public_graveyard_card_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"])?;
    let opponent_graveyard = matches!(targets, [TargetRequirement::AnyGraveyard {
        predicate, maximum_mana_value: None,
    }] if predicate.zones == [Zone::Graveyard]
        && predicate.owner == Some(_np_rules_native::game::artifacts::object_predicate::SeatRelation::Opponent));
    if str_field(map, "op") != Some("exile_public_graveyard_card")
        || str_field(map, "card") != Some("$target.0")
        || !(is_graveyard_object_target(targets) || (ctx.schema_version >= 6 && opponent_graveyard))
    {
        return Err(err(
            "exile_public_graveyard_card requires one graveyard card target",
        ));
    }
    if ctx.schema_version >= 6
        && has_all_caps(ctx, &["card.exile.public_graveyard", "target.revalidate_resolution"])
    {
        let paid_graveyard_source = is_event_zone(ctx, "activate", "graveyard")
            && ctx.instruction_child_depth == 0
            && ctx.has_capability("activation.source_zone_change.fixed")
            && require_ability(ctx)?.cost_schema.as_ref().and_then(|cost|
                cost.get("exile_source").and_then(Value::as_bool)) == Some(true);
        let optional_trigger = (is_event_zone(ctx, "creature.dies.self", "battlefield")
            && ctx.has_capability("trigger.event.normalized_zone_change")
            || is_event_zone(ctx, "card.cycled.self", "hand")
                && ctx.has_capability("trigger.event.normalized_public_action"))
            && ctx.instruction_child_depth == 1
            && has_all_caps(ctx, &["effect.choice.optional_fixed", "trigger.placement.apnap"])
            && require_ability(ctx)?.effects.as_slice().first().is_some_and(|effect|
                effect.get("op").and_then(Value::as_str) == Some("offer_optional_effect"));
        let qualified_opponent_graveyard_entry = opponent_graveyard
            && is_event_zone(ctx, "permanent.enter", "battlefield")
            && ctx.instruction_child_depth == 0
            && require_ability(ctx)?.effects.len() == 1
            && has_all_caps(ctx, &[
                "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
                "trigger.event.qualified_zone_change", "trigger.placement.apnap",
            ]);
        if paid_graveyard_source || optional_trigger || qualified_opponent_graveyard_entry {
            return Ok(Operation::Exile { target: 0 });
        }
    }
    if ctx.schema_version >= 4 && is_spell_source(ctx) {
        return Ok(Operation::Exile { target: 0 });
    }
    if ctx.schema_version >= 6 && is_event_zone(ctx, "permanent.enter.self", "battlefield") {
        return Ok(Operation::Exile { target: 0 });
    }
    Err(err(
        "exile_public_graveyard_card lacks a supported spell or self-entry source",
    ))
}

pub(super) fn lower_exile_public_graveyard_card_result(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "battlefield")
        || !is_graveyard_object_target(targets)
    {
        return Err(err(
            "exile_public_graveyard_card_result requires an activated graveyard exile",
        ));
    }
    require_exact_keys(map, &["op", "card", "result"])?;
    if str_field(map, "card") != Some("$target.0") {
        return Err(err(
            "exile_public_graveyard_card_result requires `$target.0`",
        ));
    }
    let result = map["result"]
        .as_object()
        .ok_or_else(|| err("graveyard card result must be an object"))?;
    match as_u16(&result["schema_version"]) {
        Some(1) => {
            require_exact_keys(
                result,
                &["schema_version", "card_type", "source_counter", "life_gain"],
            )?;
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
                                kind: _np_rules_native::game::artifacts::instruction::CounterKind::PlusOnePlusOne,
                                count: 1,
                            },
                            Operation::GainLife { amount: 1 },
                        ],
                        else_body: Vec::new(),
                    },
                ],
            })
        }
        Some(2) => {
            if ctx.schema_version < 6
                || result != serde_json::json!({
                    "schema_version":2,"card_type":"permanent",
                    "source_counter":{"amount":1,"counter":"+1/+1"}
                }).as_object().unwrap()
                || !has_all_caps(ctx, &[
                    "card.exile.public_graveyard", "card.exile.public_graveyard_permanent_source_counter",
                    "counter.producer.fixed_effect", "target.revalidate_resolution"
                ])
            {
                return Err(err("permanent graveyard result requires one admitted source counter"));
            }
            Ok(Operation::Sequence { body: vec![
                Operation::Exile { target: 0 },
                Operation::Conditional {
                    condition: EffectCondition::PriorZonePermanentCard { slot: 0, origin: Zone::Graveyard },
                    then_body: vec![Operation::AddSourceCounters {
                        kind: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne,
                        count: 1,
                    }],
                    else_body: Vec::new(),
                },
            ]})
        }
        _ => Err(err(
            "unsupported exile_public_graveyard_card_result schema version",
        )),
    }
}

pub(super) fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_instruction_index == Some(0)
        && ctx.current_ability.is_some_and(crate::lowering::triggers::entry_and_zone::death::is_flying_death_mana_return)
        && targets == [TargetRequirement::below_death_mana_graveyard_creature()]
        && serde_json::json!({"op":"reanimate","card":"$target.0",
            "controller":"$controller","tapped":false}).as_object() == Some(map)
    {
        return Ok(Operation::Reanimate { target: 0, entry_counter: None });
    }
    if map.contains_key("keyword_counter_choice") {
        return reanimation_riders::lower_legendary_keyword_choice(ctx, map, targets);
    }
    if reanimation_riders::is_chosen_type_finality(ctx)
        && ctx.schema_version >= 6 && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_instruction_index == Some(0)
        && ctx.current_ability.is_some_and(|ability| ability.effects[0].as_object() == Some(map))
        && targets == [TargetRequirement::source_chosen_type_graveyard_creature()]
    {
        return Ok(Operation::ReanimateOwnCreatureWithRider {
            rider: _np_rules_native::game::artifacts::instruction::ReanimateCreatureRider::ChosenCreatureTypeFinality,
        });
    }
    if crate::lowering::instructions::zone_moves::reanimation_reanimate_gy::is_subtype_entry_counter(map) {
        return crate::lowering::instructions::zone_moves::reanimation_reanimate_gy::lower_subtype_entry_counter(ctx, map, targets);
    }
    if map.contains_key("death_equipment_return_version") {
        let ability = require_ability(ctx)?;
        require_exact_keys(map, &["op", "source", "death_equipment_arrivals", "death_equipment_return_version"])?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 1 || !targets.is_empty()
            || !is_event_zone(ctx, "creature.dies", "battlefield")
            || ability.effects.len() != 1
            || !matches!(ability.effects.first(), Some(parent) if parent == &serde_json::json!({
                "op":"offer_optional_mana_payment","player":"$controller",
                "cost":{"GENERIC":4,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0},
                "effects":[Value::Object(map.clone())],
            }))
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"owner","op":"eq","value":"$source.controller"},
                {"field":"token","op":"eq","value":false},
            ]}))
            || !has_all_caps(ctx, &[
                "attachment.action.fixed_source", "effect.choice.optional_fixed_mana_payment",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "zone.change.destination_replacement", "zone.composition.destination_result",
                "zone.return.fixed_paid_death_equipment",
            ])
            || str_field(map, "op") != Some("reanimate") || str_field(map, "source") != Some("$stack")
            || str_field(map, "death_equipment_arrivals") != Some("$context.death_equipment_arrivals")
            || as_u16(&map["death_equipment_return_version"]) != Some(1)
        {
            return Err(err("equipment reanimation requires the original paid return of a nontoken creature"));
        }
        return Ok(Operation::ReanimateDeathArrivalAndAttachEquipment);
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(37)
        && str_field(map, "phase") == Some("schedule")
    {
        return crate::lowering::delayed_trigger::lower_equipped_death_return_schedule(ctx, map, targets);
    }
    if map.contains_key("granted_self_death_return_version") {
        require_exact_keys(map, &["op", "source", "granted_self_death_return_version", "granted_self_death_arrivals"])?;
        let ability = require_ability(ctx)?;
        let authorized_tail = ability.effects.len() == 1 || (ability.effects.len() == 2
            && ability.effects[1].get("op").and_then(Value::as_str) == Some("create_token")
            && ctx.has_capability("zone.return.granted_death_and_independent_treasure"));
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(0)
            || !is_event_zone(ctx, "permanent.graveyard.self", "battlefield")
            || !targets.is_empty() || !authorized_tail
            || ability.event_condition.as_ref().is_some_and(|condition| !condition.is_null())
            || !has_all_caps(ctx, &[
                "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
                "trigger.placement.apnap", "zone.change.destination_replacement",
                "zone.return.granted_self_death_battlefield",
            ])
            || str_field(map, "op") != Some("reanimate")
            || str_field(map, "source") != Some("$stack")
            || as_u16(&map["granted_self_death_return_version"]) != Some(1)
            || str_field(map, "granted_self_death_arrivals") != Some("$context.death_battlefield_arrivals")
        {
            return Err(err("granted death return requires the exact source graveyard arrival"));
        }
        return Ok(Operation::ReturnDeathArrivalTappedToOwner);
    }
    if map.contains_key("returned_creature_toughness_life") {
        use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
        let ability = require_ability(ctx)?;
        let fail = || err("toughness life follow-up requires its Class level trigger and exact own creature target");
        if ctx.current_mode.is_some() || ctx.has_instruction_children()
            || !matches!(targets, [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
                if predicate.zones == [Zone::Graveyard]
                    && (predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature]))
            || ability.target_schema.as_ref() != Some(&serde_json::json!({
                "categories":["card"],"count":1,"owner_relation":"you",
                "types_any":["creature"],"zones":["graveyard"]
            }))
            || !matches!(crate::lowering::layouts_extra::lower_class_level_change_trigger(ctx, ability)?,
                Some(AbilityKind::Triggered { event: TriggerEvent::SelfClassLevelChanged { level: 3 } }))
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || map != serde_json::json!({"op":"reanimate","card":"$target.0",
                "controller":"$controller","tapped":false,"returned_creature_toughness_life":1}).as_object().unwrap()
            || !has_all_caps(ctx, &["life.change.effect", "zone.reanimate.fixed_target",
                "zone.reanimate.returned_creature_toughness_life","zone.change.destination_replacement"])
        {
            return Err(fail());
        }
        return Ok(Operation::ReanimateThenGainToughness);
    }
    if map.contains_key("sacrifice_return_version") {
        require_exact_keys(map, &["op", "source", "sacrifice_return_version", "sacrificed_public_arrivals"])?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || !is_event_zone(ctx, "permanent.sacrificed", "battlefield")
            || require_ability(ctx)?.effects.len() != 1 || !targets.is_empty()
            || !has_all_caps(ctx, &[
                "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
                "trigger.placement.apnap", "zone.change.destination_replacement",
                "zone.composition.destination_result", "zone.return.committed_opponent_sacrifice",
            ])
            || str_field(map, "op") != Some("reanimate")
            || str_field(map, "source") != Some("$stack")
            || as_u16(&map["sacrifice_return_version"]) != Some(1)
            || str_field(map, "sacrificed_public_arrivals") != Some("$context.sacrificed_public_arrivals")
        {
            return Err(err("sacrifice return requires the exact opponent sacrifice arrival binding"));
        }
        return Ok(Operation::ReanimateDepartedPermanent);
    }
    if str_field(map, "controller") == Some("$target.owner.0") {
        require_exact_keys(map, &["op", "card", "controller", "tapped"])?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || !is_event_zone(ctx, "activate", "battlefield")
            || require_ability(ctx)?.effects.len() != 1
            || !ctx.has_capability("zone.reanimate.fixed_target")
            || str_field(map, "op") != Some("reanimate")
            || str_field(map, "card") != Some("$target.0")
            || map["tapped"].as_bool() != Some(false)
            || !matches!(targets, [target] if target.is_graveyard_creature_card())
        {
            return Err(err("target-owner reanimation requires exactly one untapped graveyard creature target"));
        }
        return Ok(Operation::ReanimateTargetToOwner { target: 0 });
    }
    match lower_reanimate_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            match reanimation::lower_reanimate_w7(ctx, map, targets, derivatives)
            {
                Ok(op) => Ok(op),
                Err(_) => crate::lowering::instructions::zone_moves::reanimation_reanimate_gy::lower_reanimate(ctx, map, targets, derivatives)
                    .map_err(|w9_err| LoweringError {
                        message: format!(
                            "{}; W9 fallback: {}",
                            existing_err.message, w9_err.message
                        ),
                        upstream: existing_err.upstream || w9_err.upstream,
                    }),
            }
        }
    }
}

fn lower_reanimate_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }
    if map.contains_key("entry_counter") {
        if !is_spell_source(ctx) {
            return Err(err(
                "reanimate requires a V4+ resolving spell and one target",
            ));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller",
                "entry_counter",
                "schema_version",
                "source",
                "tapped",
            ],
        )?;
        if str_field(map, "card") != Some("$target.0")
            || str_field(map, "controller") != Some("$controller")
            || str_field(map, "source") != Some("$stack")
            || as_u16(&map["schema_version"]) != Some(6)
            || map["tapped"].as_bool() != Some(false)
            || !ctx.has_capability("zone.reanimate.conditional_entry_counters")
        {
            return Err(err(
                "reanimation entry counter lacks its exact selected result",
            ));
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

    if ctx.schema_version >= 6 {
        if dungeon_completion_source(ctx, "battlefield") {
            if !matches!(targets, [TargetRequirement::OwnGraveyard { predicate, .. }]
                if predicate.zones == [Zone::Graveyard]
                    && (predicate.types_all == [CardType::Creature]
                        || predicate.types_any == [CardType::Creature]))
            {
                return Err(err("dungeon completion requires an announced own-graveyard creature"));
            }
        } else {
            require_resolving_source(ctx, true, true)?;
        }
        if !is_graveyard_target_list(targets) {
            return Err(err(
                "reanimate requires a V4+ resolving spell and one target",
            ));
        }
    } else if !is_spell_source(ctx) {
        return Err(err(
            "reanimate requires a V4+ resolving spell and one target",
        ));
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"])?;
    let tapped = map["tapped"]
        .as_bool()
        .ok_or_else(|| err("reanimate lacks its exact bound target or capability"))?;
    if str_field(map, "card") != Some("$target.0")
        || str_field(map, "controller") != Some("$controller")
        || !ctx.has_capability("zone.reanimate.fixed_target")
    {
        return Err(err("reanimate lacks its exact bound target or capability"));
    }
    if tapped
        || !is_spell_source(ctx)
        || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
    {
        if ctx.schema_version < 6 {
            return Err(err("reanimate lacks its exact bound target or capability"));
        }
        return Ok(Operation::ReanimateTargets {
            targets: vec![0],
            tapped,
            entry_counter: None,
        });
    }
    Ok(Operation::Reanimate {
        target: 0,
        entry_counter: None,
    })
}

fn dungeon_completion_source(ctx: &LoweringContext<'_>, expected_zone: &str) -> bool {
    use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
    use _np_rules_native::game::events::{Subscription, Timing};
    ctx.current_ability.is_some_and(|ability| ability.event == "dungeon.completed"
        && ability.active_zone == expected_zone
        && matches!(crate::lowering::triggers::lower_trigger(ctx, ability),
            Ok(Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::DungeonCompleted, ..
            }) }))))
}

pub(super) fn lower_self_zone_move(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Aura self-bounce activation (V6+, battlefield -> hand, untapped aura form).
    if ctx.schema_version >= 6
        && is_event_zone(ctx, "activate", "battlefield")
        && targets.is_empty()
        && ctx.has_capability("zone.self_move.activated")
        && ctx.face.is_some_and(|face| {
            let (_, _, subtypes) = super::super::input::parse_type_line(&face.type_line);
            subtypes.iter().any(|st| st == "aura")
        })
    {
        require_exact_keys(
            map,
            &["op", "destination", "origin", "source_form", "tapped"],
        )?;
        if str_field(map, "destination") != Some("hand")
            || str_field(map, "origin") != Some("battlefield")
            || str_field(map, "source_form") != Some("aura")
            || map["tapped"].as_bool() != Some(false)
        {
            return Err(err(
                "self_zone_move on battlefield Aura requires battlefield->hand untapped aura form",
            ));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    if map.get("fixed_source_sacrifice_version").and_then(Value::as_u64) == Some(5) {
        use serde_json::json;
        let expected = json!({"op":"self_zone_move", "origin":"battlefield","destination":"graveyard",
            "source_form":"permanent","tapped":false,"fixed_source_sacrifice_version":5});
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ctx.current_instruction_index != Some(0) || !targets.is_empty()
            || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || expected.as_object() != Some(map) || ability.effects.as_slice() != [expected]
            || ability.event_condition.as_ref().is_some_and(|value| !value.is_null())
            || !has_all_caps(ctx,&["permanent.sacrifice.fixed_source", "trigger.event.normalized_zone_change",
                "trigger.result.source_entry_escape_sacrifice", "zone.self_move.activated"])
        {
            return Err(err("escape exception requires the exact source entry sacrifice"));
        }
        return Ok(Operation::SacrificeSourceUnlessEscaped);
    }
    if map.get("fixed_source_sacrifice_version").and_then(Value::as_u64) == Some(6) {
        use _np_rules_native::game::artifacts::ManaColor;
        require_exact_keys(map, &["op", "destination", "origin", "source_form", "tapped",
            "fixed_source_sacrifice_version", "unless_paid"])?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(0) || !targets.is_empty()
            || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
            || require_ability(ctx)?.effects.len() != 1
            || !has_all_caps(ctx, &["casting.payment.mana_unit_counts",
                "permanent.sacrifice.fixed_source", "trigger.condition.source_entry_cast",
                "trigger.event.normalized_zone_change", "zone.self_move.activated"])
            || str_field(map, "op") != Some("self_zone_move")
            || str_field(map, "origin") != Some("battlefield")
            || str_field(map, "destination") != Some("graveyard")
            || str_field(map, "source_form") != Some("permanent")
            || map["tapped"].as_bool() != Some(false)
        {
            return Err(err("entry sacrifice requires an exact untargeted source entry trigger"));
        }
        let color = match str_field(map, "unless_paid") {
            Some("W") => ManaColor::White,
            Some("U") => ManaColor::Blue,
            Some("B") => ManaColor::Black,
            Some("R") => ManaColor::Red,
            Some("G") => ManaColor::Green,
            _ => return Err(err("entry sacrifice requires one colored mana symbol")),
        };
        return Ok(Operation::SacrificeSourceUnlessCastWith { color });
    }
    if map.contains_key("source_sacrifice_reflexive_search") {
        return lower_source_sacrifice_reflexive_search(ctx, map, targets);
    }
    if as_u16(map.get("fixed_source_sacrifice_version").unwrap_or(&Value::Null)) == Some(7) {
        return lower_source_sacrifice_spirit_group(ctx, map, targets, derivatives);
    }
    // Battlefield fixed source sacrifice (V6+, top-level only, exact v1 form).
    if ctx.schema_version >= 6
        && ctx.instruction_child_depth == 0
        && ctx
            .current_ability
            .is_some_and(|ab| ab.active_zone == "battlefield")
        && ctx.has_capability("permanent.sacrifice.fixed_source")
        && map.contains_key("fixed_source_sacrifice_version")
    {
        require_resolving_source(ctx, true, true)?;
        require_exact_keys(
            map,
            &[
                "op",
                "destination",
                "origin",
                "source_form",
                "tapped",
                "fixed_source_sacrifice_version",
            ],
        )?;
        if as_u16(&map["fixed_source_sacrifice_version"]) != Some(1)
            || str_field(map, "destination") != Some("graveyard")
            || str_field(map, "origin") != Some("battlefield")
            || str_field(map, "source_form") != Some("permanent")
            || map["tapped"].as_bool() != Some(false)
        {
            return Err(err(
                "self_zone_move fixed source sacrifice requires v1 battlefield->graveyard permanent form",
            ));
        }
        return Ok(Operation::SacrificeSource);
    }
    // Nested triggered own-graveyard return to hand (V6+, exact v1 form).
    let opponent_second_draw_return = ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 1
        && ctx.instruction_children[0].is_some_and(|child| {
            child.branch == _np_rules_native::game::artifacts::instruction_path::InstructionBranch::Optional
                && child.slot == 0
        })
        && is_event_zone(ctx, "card.second_draw", "graveyard")
        && has_all_caps(ctx, &["effect.choice.optional_fixed", "trigger.event.normalized_card_draw"])
        && ctx.current_ability.is_some_and(|ability| {
            ability.event_condition.as_ref() == Some(&serde_json::json!({
                "field": "player", "op": "ne", "value": "$source.owner"
            }))
                && ability.effects.as_slice() == [serde_json::json!({
                    "op":"offer_optional_effect","player":"$controller","effects":[map]
                })]
        });
    let return_payment_child = ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 1
        && ctx.instruction_children[0].is_some_and(|child| {
            child.branch == _np_rules_native::game::artifacts::instruction_path::InstructionBranch::Then
                && child.slot == 0
        })
        && ctx.has_capability("effect.choice.optional_fixed_mana_payment")
        && ctx.current_ability.is_some_and(|ability| {
            matches!(ability.effects.as_slice(), [root]
                if root["op"].as_str() == Some("offer_optional_mana_payment")
                    && root["player"].as_str() == Some("$controller")
                    && root["effects"].as_array().is_some_and(|items|
                        matches!(items.as_slice(), [child] if child.as_object() == Some(map))))
                && ((is_event_zone(ctx, "life.gained", "graveyard")
                    && graveyard_life_return(ctx, false))
                    || (is_event_zone(ctx, "player.surveilled", "graveyard")
                        && crate::lowering::lower_library_action_trigger(ctx.schema_version, ability).is_ok()))
        });
    let dungeon_completion_return = ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 1
        && ctx.instruction_children[0].is_some_and(|child| {
            child.branch == _np_rules_native::game::artifacts::instruction_path::InstructionBranch::Optional
                && child.slot == 0
        })
        && ctx.has_capability("effect.choice.optional_fixed")
        && dungeon_completion_source(ctx, "graveyard")
        && ctx.current_ability.is_some_and(|ability| {
            ability.effects.as_slice() == [serde_json::json!({
                "op":"offer_optional_effect","player":"$controller","effects":[map]
            })]
        });
    if ctx.schema_version >= 6
        && ((ctx.instruction_child_depth > 0 && is_event_zone(ctx, "step.begin", "graveyard"))
            || opponent_second_draw_return || return_payment_child || dungeon_completion_return)
        && targets.is_empty()
        && ctx.has_capability("zone.return.triggered_self_graveyard_hand")
        && map.contains_key("triggered_graveyard_hand_version")
    {
        require_exact_keys(
            map,
            &[
                "op",
                "destination",
                "origin",
                "source_form",
                "tapped",
                "triggered_graveyard_hand_version",
            ],
        )?;
        if as_u16(&map["triggered_graveyard_hand_version"]) != Some(1)
            || str_field(map, "destination") != Some("hand")
            || str_field(map, "origin") != Some("graveyard")
            || str_field(map, "source_form") != Some("card")
            || map["tapped"].as_bool() != Some(false)
        {
            return Err(err(
                "triggered graveyard self_zone_move requires v1 graveyard->hand untapped card form",
            ));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    // Untargeted triggered own-graveyard self zone moves (V6+, exact v1 hand or battlefield form).
    if ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| {
            ab.active_zone == "graveyard"
                && ((ab.event == "card.drawn"
                    && ctx.instruction_child_depth == 0
                    && ab.has_capability("trigger.event.normalized_card_draw")
                    && map.contains_key("triggered_graveyard_battlefield_version")
                    && map.get("tapped").and_then(Value::as_bool) == Some(true))
                    || (ab.event == "life.first_gain"
                    && ctx.instruction_child_depth == 0 && graveyard_life_return(ctx, true))
                    || (ab.event == "step.begin"
                    && map.contains_key("triggered_graveyard_battlefield_version")
                    && ab.has_coverage("intervening_condition")
                    && (ctx.instruction_child_depth == 0
                        || (map.get("tapped").and_then(Value::as_bool) == Some(false)
                            && paid_graveyard_combat_return(ctx, map))))
                    || (crate::lowering::triggers::targeting::controller_crime_effect(ctx, "graveyard", true)
                        && ctx.has_capability("zone.return.triggered_self_graveyard_battlefield")
                        && map.contains_key("triggered_graveyard_battlefield_version")
                        && map.get("tapped").and_then(Value::as_bool) == Some(false))
                    || matches!(
                    ab.event.as_str(),
                    "permanent.enter"
                        | "land.enter"
                        | "artifact.enter"
                        | "creature.dies"
                        | "spell.cast"
                ) || (ab.event == "permanent.sacrificed"
                    && ctx.instruction_child_depth == 0
                    && ab.has_coverage("source-graveyard-hand-return")))
        })
        && targets.is_empty()
    {
        if ctx.has_capability("zone.return.triggered_self_graveyard_hand")
            && map.contains_key("triggered_graveyard_hand_version")
        {
            require_exact_keys(
                map,
                &[
                    "op",
                    "destination",
                    "origin",
                    "source_form",
                    "tapped",
                    "triggered_graveyard_hand_version",
                ],
            )?;
            if as_u16(&map["triggered_graveyard_hand_version"]) != Some(1)
                || str_field(map, "destination") != Some("hand")
                || str_field(map, "origin") != Some("graveyard")
                || str_field(map, "source_form") != Some("card")
                || map["tapped"].as_bool() != Some(false)
            {
                return Err(err(
                    "triggered graveyard self_zone_move requires v1 graveyard->hand untapped card form",
                ));
            }
            return Ok(Operation::ReturnSourceToHand);
        }
        if ctx.has_capability("zone.return.triggered_self_graveyard_battlefield")
            && map.contains_key("triggered_graveyard_battlefield_version")
        {
            require_exact_keys(
                map,
                &[
                    "op",
                    "destination",
                    "origin",
                    "source_form",
                    "tapped",
                    "triggered_graveyard_battlefield_version",
                ],
            )?;
            if as_u16(&map["triggered_graveyard_battlefield_version"]) != Some(1)
                || str_field(map, "destination") != Some("battlefield")
                || str_field(map, "origin") != Some("graveyard")
                || str_field(map, "source_form") != Some("card")
            {
                return Err(err(
                    "triggered graveyard self_zone_move requires v1 graveyard->battlefield card form",
                ));
            }
            return match map["tapped"].as_bool() {
                Some(true) => Ok(Operation::ReanimateSourceTapped),
                Some(false) => Ok(Operation::ReanimateSourceUntapped),
                _ => Err(err(
                    "triggered graveyard self_zone_move requires boolean `tapped`",
                )),
            };
        }
    }
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "activate", "graveyard")
        || !targets.is_empty()
        || !ctx.has_capability("zone.self_move.activated")
    {
        return Err(err(
            "self_zone_move requires an untargeted own-graveyard activation",
        ));
    }
    if ctx.schema_version >= 6 && map.contains_key("self_entry_followup") {
        let effect = Value::Object(map.clone());
        if crate::lowering::activations::zone_returns::graveyard_return_has_fixed_followup(
            require_ability(ctx)?, &effect,
        ) && ctx.current_instruction_index == Some(0) && !ctx.has_instruction_children() {
            return Ok(Operation::ReanimateSourceTapped);
        }
        return Err(err("self return requires its exact ordered controller follow-up"));
    }
    if ctx.schema_version >= 6 && map.contains_key("self_entry_counter") {
        let effect = Value::Object(map.clone());
        let (tapped, counter) = crate::lowering::activations::zone_returns::fixed_graveyard_entry_counter(
            require_ability(ctx)?, &effect,
        ).ok_or_else(|| err("self return requires its exact fixed entry counter authority"))?;
        return Ok(Operation::ReanimateSourceWithCounter { tapped, counter });
    }
    require_exact_keys(
        map,
        &["op", "destination", "origin", "source_form", "tapped"],
    )?;
    if ctx.schema_version >= 6
        && str_field(map, "destination") == Some("hand")
        && str_field(map, "origin") == Some("graveyard")
        && str_field(map, "source_form") == Some("card")
        && map["tapped"].as_bool() == Some(false)
    {
        return Ok(Operation::ReturnSourceToHand);
    }
    if str_field(map, "destination") != Some("battlefield")
        || str_field(map, "origin") != Some("graveyard")
        || str_field(map, "source_form") != Some("card")
    {
        return Err(err(
            "self_zone_move requires graveyard->battlefield card form",
        ));
    }
    match map["tapped"].as_bool() {
        Some(true) => Ok(Operation::ReanimateSourceTapped),
        Some(false) if ctx.schema_version >= 6 => Ok(Operation::ReanimateSourceUntapped),
        _ => Err(err(
            "self_zone_move requires boolean `tapped` (untapped requires schema-v6)",
        )),
    }
}

/// Both lowering sites require the same owner and the same exact two-step body.
pub(super) fn shuffle_then_owner_draw(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
) -> bool {
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || !is_spell_source(ctx)
        || !matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land])
        || !has_all_caps(ctx, &[
            "resolution.target_owner_information",
            "target.revalidate_resolution",
            "zone.single_owner_move.fixed_destination",
            "zone.draw.library_to_hand",
        ])
    {
        return false;
    }
    ctx.current_ability.is_some_and(|ab| {
        matches!(ab.effects.as_slice(), [shuffle, draw]
            if shuffle == &serde_json::json!({"op":"shuffle_into_library", "card":"$target.0"})
                && draw == &serde_json::json!({
                    "op":"draw", "private":true, "count":2,
                    "player":{"kind":"target_owner_information","index":0,"schema_version":1}
                }))
    })
}

pub(super) fn lower_shuffle_into_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("end_step_source_owner_shuffle") {
        require_exact_keys(map, &["op", "end_step_source_owner_shuffle"])?;
        let ability = require_ability(ctx)?;
        let end_step = serde_json::json!({"all":[{"field":"step","op":"eq","value":"end_step"}]});
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(0) || ability.effects.len() != 1
            || !targets.is_empty() || !is_event_zone(ctx, "step.begin", "battlefield")
            || ability.event_condition.as_ref() != Some(&end_step)
            || str_field(map, "op") != Some("shuffle_into_library")
            || str_field(map, "end_step_source_owner_shuffle") != Some("$context.end_step_source_owner_shuffle")
            || !has_all_caps(ctx, &[
                "library.shuffle.fixed_controller", "trigger.effect.fixed_event",
                "trigger.event.normalized_public_action", "trigger.placement.apnap",
                "zone.change.destination_replacement", "zone.move.end_step_source_owner_shuffle",
                "zone.single_owner_move.fixed_destination",
            ])
        {
            return Err(err("source owner shuffle requires the exact unconditional end-step trigger"));
        }
        return Ok(Operation::MoveSourceToOwnerZone {
            destination: Zone::Library, position: Some(LibraryPosition::Shuffle),
        });
    }
    require_exact_keys(map, &["op", "card"])?;
    if map["card"] == serde_json::json!({
        "kind": "source_attachment", "relation": "enchanted_object",
        "required_card_type": "creature", "schema_version": 1,
    }) {
        let ability = require_ability(ctx)?;
        let attachment_frame = ctx.schema_version >= 6
            && ctx.instruction_child_depth == 0 && ctx.current_instruction_index == Some(0)
            && str_field(map, "op") == Some("shuffle_into_library")
            && targets.is_empty() && ability.modes.is_empty()
            && is_event_zone(ctx, "activate", "battlefield")
            && has_all_caps(ctx, &[
                "attachment.reference.current_or_lki",
                "zone.single_owner_move.fixed_destination",
            ])
            && ctx.face.is_some_and(|face| {
                let (_, _, subtypes) = super::super::input::parse_type_line(&face.type_line);
                subtypes.iter().any(|subtype| subtype == "aura")
            });
        let valid_body = match ability.effects.as_slice() {
            [movement] => movement.as_object() == Some(map),
            [movement, manifest] => movement.as_object() == Some(map)
                && manifest == &serde_json::json!({
                    "op": "manifest_card", "player": "$controller", "mode": "dread"
                })
                && has_all_caps(ctx, &[
                    "keyword_action.manifest.card", "keyword_action.manifest_dread",
                    "resolution.effect_sequence.fixed_clauses",
                ]),
            _ => false,
        };
        if !attachment_frame || !valid_body {
            return Err(err("attached shuffle requires an untargeted Aura activation and its exact effect body"));
        }
        return Ok(Operation::MoveEnchantedCreature {
            destination: Zone::Library,
            position: Some(LibraryPosition::Shuffle),
        });
    }
    if ctx.schema_version >= 6
        && ctx.instruction_child_depth == 0
        && ctx.current_instruction_index == Some(0)
        && str_field(map, "op") == Some("shuffle_into_library")
        && str_field(map, "card") == Some("$target.0")
    {
        let activated = is_event_zone(ctx, "activate", "battlefield")
            && has_all_caps(ctx, &[
                "activation.source_zone_change.fixed",
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ])
            && matches!(targets, [target] if target.is_battlefield_object())
            && ctx.current_ability.is_some_and(|ab| {
                ab.effects.len() == 1
                    && ab.cost_schema.as_ref().is_some_and(|cost| {
                        matches!(
                            (cost.get("sacrifice_source").and_then(Value::as_bool),
                             cost.get("exile_source").and_then(Value::as_bool)),
                            (Some(true), Some(false) | None) | (Some(false) | None, Some(true))
                        )
                    })
            });
        let exiled_card_on_entry = is_event_zone(ctx, "permanent.enter.self", "battlefield")
            && targets == [TargetRequirement::face_up_exiled_card()]
            && ctx.current_ability.is_some_and(|ab| ab.effects.len() == 1)
            && has_all_caps(ctx, &[
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ]);
        if activated || exiled_card_on_entry || shuffle_then_owner_draw(ctx, targets) {
            return Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 });
        }
    }
    // Standalone v6+ `shuffle_into_library` on a battlefield permanent target (e.g., Deglamer).
    if ctx.schema_version >= 6
        && is_spell_source(ctx)
        && str_field(map, "card") == Some("$target.0")
        && is_battlefield_object_target(targets)
        && ctx.current_instruction_index == Some(0)
        && require_ability(ctx).is_ok_and(|ab| ab.effects.len() == 1)
        && has_all_caps(
            ctx,
            &[
                "target.revalidate_resolution",
                "zone.single_owner_move.fixed_destination",
            ],
        )
    {
        return Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 });
    }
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
        return Err(err(
            "shuffle_into_library lacks its exact preceding target-owner frame",
        ));
    }
    Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 })
}

pub(super) fn lower_target_permanent_shuffle_reveal(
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
        return Err(err(
            "library reveal lacks its exact preceding target-owner shuffle",
        ));
    }
    Ok(Operation::RevealLibraryTopFor {
        recipient: RecipientRef::TargetOwner { slot: 0 },
    })
}

pub(super) fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.get("set").and_then(|set|set.get("target_seats")).is_some() {
        return Err(err("announced player graveyards require a compiled player group"));
    }
    if map.contains_key("hand_size_power_exile") {
        return crate::lowering::choose_option::zone_set::lower_power_against_hand(ctx, map, targets);
    }
    if map.contains_key("island_toughness_return_version") {
        return lower_opponent_creatures_by_island_count(ctx, map, targets);
    }
    if map.get("set").and_then(|set| set.get("schema_version")).and_then(Value::as_u64) == Some(14) {
        return lower_own_artifact_return_with_haste(ctx, map, targets);
    }
    if map.get("set").and_then(|set| set.get("announced_mana_value_max")).is_some() {
        return lower_own_graveyard_return_by_paid_x(ctx, map, targets);
    }
    if map.get("set").and_then(|set| set.get("graveyard_power")).is_some() {
        return lower_own_graveyard_creatures_by_power(ctx, map, targets);
    }
    if let Some(set) = map.get("set").and_then(Value::as_object)
        && matches!(set.get("schema_version").and_then(Value::as_u64), Some(7 | 17))
    {
        use super::super::quantities::public_count::{
            BattlefieldControllerMode, PublicZoneDestination, SeatRelationMode,
            parse_public_zone_battlefield_set_v6,
        };
        use _np_rules_native::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
        require_exact_keys(map, &["op", "source", "set"])?;
        let spec = parse_public_zone_battlefield_set_v6(ctx.schema_version, set)?;
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
            || ctx.current_instruction_index != Some(0) || ability.effects.len() != 1
            || !targets.is_empty() || str_field(map, "op") != Some("move_public_zone_set")
            || str_field(map, "source") != Some("$source") || spec.battlefield_tapped
            || !has_all_caps(ctx, &["condition.history.fixed_public_query", "zone.move.fixed_public_set"])
            || (spec.schema_version == 17 && !ctx.has_capability("zone.move.current_turn_graveyard_arrivals"))
            || (spec.schema_version == 7 && !ctx.has_capability("attachment.aura.typed_restriction"))
        {
            return Err(err("current-turn graveyard return requires one untargeted move"));
        }
        let predicate = lower_object_predicate(&set["query"], &[Zone::Graveyard],
            parse_controller_relation("any")?, false, ctx.schema_version, false, false)?;
        let cards = ObjectPredicate {
            zones: vec![Zone::Graveyard], token: Some(false), ..ObjectPredicate::default()
        };
        let creatures = ObjectPredicate { types_any: vec![CardType::Creature], ..cards.clone() };
        let four_types = vec![CardType::Artifact, CardType::Creature, CardType::Enchantment, CardType::Land];
        let permanent_types = vec![CardType::Artifact, CardType::Battle, CardType::Creature,
            CardType::Enchantment, CardType::Land, CardType::Planeswalker];
        let scope = match (spec.schema_version, spec.destination, spec.seat_relation, spec.battlefield_controller) {
            (7, PublicZoneDestination::Battlefield, SeatRelationMode::Actor, Some(BattlefieldControllerMode::Owner))
                if is_spell_source(ctx) && predicate == (ObjectPredicate { types_any: permanent_types, ..cards.clone() })
                    => Return::OwnPermanentsToOwnerBattlefield,
            (7, PublicZoneDestination::Battlefield, SeatRelationMode::Any, Some(BattlefieldControllerMode::Owner))
                if is_spell_source(ctx) && predicate == (ObjectPredicate { types_any: four_types, ..cards.clone() })
                    => Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield,
            (17, PublicZoneDestination::Battlefield, SeatRelationMode::Any, Some(BattlefieldControllerMode::Actor))
                if is_spell_source(ctx) && predicate == creatures => Return::AllCreaturesToBattlefield,
            (17, PublicZoneDestination::Hand, SeatRelationMode::Actor, None)
                if predicate == creatures && (is_event_zone(ctx, "step.begin", "battlefield")
                    || (is_event_zone(ctx, "activate", "battlefield")
                        && ctx.has_capability("activation.source_zone_change.fixed")
                        && ability.cost_schema.as_ref().and_then(|cost| cost.get("sacrifice_source"))
                            .and_then(Value::as_bool) == Some(true))) => Return::OwnCreaturesToHand,
            (17, PublicZoneDestination::Hand, SeatRelationMode::Actor, None)
                if predicate == cards && is_event_zone(ctx, "permanent.enter.self", "battlefield")
                    => Return::OwnCardsToHand,
            _ => return Err(err("current-turn return has an unsupported recipient or card filter")),
        };
        return Ok(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::CurrentTurnGraveyard { scope },
        });
    }
    match lower_move_public_zone_set_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            let set_obj = map.get("set").and_then(Value::as_object);
            if set_obj.is_some_and(|set| set.contains_key("same_name_target")) {
                return super::super::move_ops::lower_move_public_zone_set_same_name(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            if set_obj
                .and_then(|set| set.get("schema_version"))
                .and_then(Value::as_u64)
                == Some(20)
            {
                return super::super::move_ops::lower_move_public_zone_set_command(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            match exile::lower_move_public_zone_set(ctx, map, targets, derivatives) {
                Ok(op) => Ok(op),
                Err(exile_err) => {
                    match super::super::move_ops::lower_move_public_zone_set_battlefield_reanimate(
                        ctx,
                        map,
                        targets,
                        derivatives,
                    ) {
                        Ok(op) => Ok(op),
                        Err(_) => {
                            if ctx.schema_version >= 6 {
                                Err(exile_err)
                            } else {
                                Err(existing_err)
                            }
                        }
                    }
                }
            }
        }
    }
}

pub(in crate::lowering) fn has_announced_player_graveyards(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.has_capability("resolution.effect.selected_player_graveyards_exile_draw")
        && matches!(ability.effects.as_slice(), [move_set, draw]
            if move_set["op"] == "move_public_zone_set" && move_set["set"]["target_seats"] == "$targets"
                && draw == &serde_json::json!({"op":"draw","count":1,"player":"$controller","private":true}))
}

pub(super) fn lower_announced_player_graveyards(
    ctx:&LoweringContext<'_>, map:&Map<String,Value>, targets:&[TargetRequirement],
    groups:&[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use serde_json::json;
    let fail = || err("announced graveyards require the exact player group and paid exile-then-draw body");
    let ability = require_ability(ctx)?;
    let expected = json!({
        "op":"move_public_zone_set","source":"$source","set":{
            "destination":"exile","origin":"graveyard","schema_version":1,
            "exclude_source":false,"relation_axis":"owner","seat_relation":"target_players",
            "target_seat":null,"target_seats":"$targets",
            "query":{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["graveyard"]
            }
        }
    });
    let player_group = TargetGroup::new(TargetGroupId(0), TargetRequirement::Player,
        TargetCount::AnyNumber { minimum: 0 });
    if ctx.schema_version != 6 || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some() || ctx.has_instruction_children() || !targets.is_empty()
        || groups != [player_group] || !has_announced_player_graveyards(ability)
        || expected.as_object() != Some(map)
        || ability.effects != [expected,json!({"op":"draw","count":1,"player":"$controller","private":true})]
        || ability.target_schema.as_ref() != Some(&json!({
            "categories":["player"],"zones":["player"],"player_relation":"any",
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        }))
        || !has_all_caps(ctx,&["activation.source_zone_change.fixed","target.cardinality.any_number",
            "resolution.effect.selected_player_graveyards_exile_draw","target.revalidate_resolution",
            "zone.change.destination_replacement","zone.draw.library_to_hand","zone.move.fixed_public_set"])
    {
        return Err(fail());
    }
    Ok(Operation::MovePublicZoneSet {selection:PublicZoneSelection::AnnouncedPlayerGraveyardsToExile})
}

fn lower_move_public_zone_set_base(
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

    Err(err(
        "move_public_zone_set uses an unrepresented zone, predicate or relation",
    ))
}

pub(super) fn lower_reanimate_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_reanimate_targets_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => reanimation::lower_reanimate_targets_w7(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_reanimate_targets_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !is_spell_source(ctx) {
        return Err(err("reanimate_targets requires a V6 resolving spell"));
    }
    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
                "entry_counter",
            ],
        )?;
    } else {
        require_exact_keys(
            map,
            &[
                "op",
                "cards",
                "maximum_targets",
                "schema_version",
                "battlefield_controller",
                "battlefield_tapped",
            ],
        )?;
    }
    let max_targets = as_u16(&map["maximum_targets"])
        .ok_or_else(|| err("reanimate_targets maximum_targets must be u16"))?;
    let tapped = req_bool(map, "battlefield_tapped")?;
    if str_field(map, "cards") != Some("$targets")
        || as_u16(&map["schema_version"]) != Some(1)
        || !(2..=6).contains(&max_targets)
        || !ctx.has_capability("zone.reanimate.fixed_target_set")
        || targets.is_empty()
        || targets.len() > usize::from(max_targets)
    {
        return Err(err(
            "reanimate_targets lacks its exact resolving spell, targets, or capability",
        ));
    }
    match str_field(map, "battlefield_controller") {
        Some("actor") => {}
        Some("owner") => {
            return Err(err(
                "reanimate_targets with `battlefield_controller: owner` requires a controller field on Operation::ReanimateTargets",
            ));
        }
        _ => {
            return Err(err(
                "reanimate_targets has invalid `battlefield_controller`",
            ));
        }
    }
    let entry_counter = match map.get("entry_counter") {
        None => None,
        Some(raw) => {
            let ec = raw
                .as_object()
                .ok_or_else(|| err("entry_counter must be an object"))?;
            require_exact_keys(ec, &["amount", "counter_name", "required_entry_type"])?;
            let kind = lower_counter_kind(req_str(ec, "counter_name")?, ctx.schema_version)?;
            let count = req_positive_u32(ec, "amount")?;
            let required_type = parse_card_type(req_str(ec, "required_entry_type")?)?;
            Some(EntryCounterOperand {
                kind,
                count,
                required_type,
            })
        }
    };
    let target_slots = (0..targets.len() as u8).collect();
    Ok(Operation::ReanimateTargets {
        targets: target_slots,
        tapped,
        entry_counter,
    })
}

pub(super) fn lower_linked_exile_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.get("spec").is_some_and(|spec| {
        spec["schema_version"].as_u64() == Some(21)
            || matches!(
                spec["batch_departure_scope"].as_str(),
                Some("all_lands" | "other_controlled_permanents")
            )
    }) {
        return lower_linked_exile_return_base(ctx, map, targets, derivatives);
    }
    match lower_linked_exile_return_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => crate::lowering::instructions::zone_moves::exile_exile_phase::lower_linked_exile_return_companion(
            ctx,
            map,
            targets,
            derivatives,
        )
        .map_err(|_| existing_err),
    }
}

fn lower_linked_exile_return_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("linked_exile_return");
    if ctx.schema_version < 6 {
        return Err(err(format!("{op} requires schema version 6+")));
    }
    let _ = require_ability(ctx)?;
    let has_binding = map
        .get("binding_id")
        .and_then(Value::as_str)
        .is_some_and(|s| !s.is_empty());
    let spec = map.get("spec").and_then(Value::as_object).ok_or_else(|| {
        err(format!(
            "{op} requires non-empty binding_id and spec object"
        ))
    })?;
    if !has_binding {
        return Err(err(format!(
            "{op} requires non-empty binding_id and spec object"
        )));
    }
    let transformed = match spec.get("transformed") {
        None => false,
        Some(raw) => raw.as_bool().ok_or_else(|| {
            err(format!("{op} field `spec.transformed` must be a boolean"))
        })?,
    };
    if op == "linked_exile_return" {
        match str_field(map, "phase") {
            Some("return") => {}
            Some("exile") => {
                return super::super::linked_exile::lower_linked_exile_setup(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            _ => {
                return fail_missing_variant("linked_exile_return", "Operation::LinkedExileReturn");
            }
        }
    }
    // Companion `phase: "return"` nodes in targeted blink abilities coexist
    // with the ability's targets; `Operation::ReturnLinkedExiled` has no
    // target slot of its own and ignores sibling target slots.
    if !targets.is_empty() && op != "linked_exile_return" {
        return Err(err(format!("{op} return does not accept targets")));
    }
    super::super::linked_exile::validate_extended_linked_return(ctx, map, spec, targets)?;
    let lifetime = match str_field(spec, "timing") {
        Some("source_departure") => ExileLinkLifetime::ReturnOnSourceDeparture,
        Some(
            "linked_ability" | "immediate" | "next_end_step" | "end_step" | "owner_next_end_step",
        ) => ExileLinkLifetime::LinkedSourceEffect,
        other => {
            return Err(err(format!("{op} has unsupported spec.timing {other:?}")));
        }
    };
    let tapped = match spec.get("tapped") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("linked exile return spec.tapped must be a boolean"))?,
    };
    let destination = match (
        str_field(spec, "destination"),
        str_field(spec, "controller"),
    ) {
        (Some("hand"), _) => LinkedReturnDestination::Hand,
        (None | Some("battlefield"), Some("actor" | "controller")) => {
            LinkedReturnDestination::BattlefieldController
        }
        (None | Some("battlefield"), None | Some("owner")) => {
            LinkedReturnDestination::BattlefieldOwner
        }
        (dest, ctrl) => {
            return Err(err(format!(
                "{op} has unsupported destination/controller ({dest:?}, {ctrl:?})"
            )));
        }
    };
    if tapped && destination == LinkedReturnDestination::Hand {
        return Err(err("linked exile returned to hand cannot enter tapped"));
    }
    let entry_counters = super::super::linked_exile::parse_linked_entry_counters(
        spec,
        ctx.schema_version,
        "linked_exile_return spec",
    )?;
    if !entry_counters.is_empty() && destination == LinkedReturnDestination::Hand {
        return Err(err(
            "linked exile returned to hand cannot enter with counters",
        ));
    }
    if !entry_counters.is_empty()
        && !matches!(
            str_field(spec, "timing"),
            Some("immediate" | "next_end_step")
        )
    {
        return Err(err(
            "linked_exile_return spec with non-empty `entry_counters` is only supported for immediate or next_end_step timing",
        ));
    }
    if transformed {
        let expected_version = match destination {
            LinkedReturnDestination::BattlefieldController => 4,
            LinkedReturnDestination::BattlefieldOwner => 16,
            LinkedReturnDestination::Hand => {
                return Err(err(
                    "linked_exile_return with `spec.transformed: true` cannot return to hand",
                ));
            }
        };
        if str_field(spec, "timing") != Some("immediate") {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` requires immediate timing",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot enter tapped",
            ));
        }
        if !entry_counters.is_empty() {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot carry entry counters",
            ));
        }
        if spec
            .get("keywords")
            .and_then(Value::as_array)
            .is_some_and(|kws| !kws.is_empty())
        {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot carry keywords",
            ));
        }
        if spec.get("schema_version").and_then(Value::as_u64) != Some(expected_version) {
            return Err(err(format!(
                "{op} with `spec.transformed: true` requires spec.schema_version {expected_version}"
            )));
        }
    }
    Ok(Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        delayed_next_end_step: false,
        entry_counters,
        transformed,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::instruction::SourceAttachmentRelation;
    use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;
    use serde_json::json;

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    #[test]
    fn equal_x_spell_sweep_requires_matching_printed_price_on_its_own_face() {
        use crate::lowering::input::FaceIR;
        use _np_rules_native::game::artifacts::instruction::SweepManaValue;

        let effect = json!({"op":"destroy_all","source":"$source","set":{
            "controller_relation":"any", "target_controller":null, "exclude_source":false,
            "query":{"zones":["battlefield"], "types_any":["artifact","creature","enchantment"]},
            "mana_value_filter":{"comparison":"equal", "schema_version":1,
                "value":{"kind":"cast_x_effect_amount", "schema_version":1,"coefficient":1}},
        }});
        let primary = FaceIR { face_id: "left".into(), name: "Front".into(),
            type_line: "Sorcery".into(), mana_cost: Some("{X}{U}".into()), ..FaceIR::default() };
        let secondary = FaceIR { face_id: "right".into(), name: "Back".into(),
            type_line: "Sorcery".into(), mana_cost: Some("{X}{B}{G}".into()), ..FaceIR::default() };
        let mut record = CardRecord { layout: "split".into(), mana_cost: Some("{X}{U}".into()),
            faces: vec![primary.clone(), secondary.clone()], ..CardRecord::default() };
        let program = CardProgram {
            faces: vec![primary, secondary],
            abilities: vec![AbilityIR {
                face_id: Some("right".into()), event: "resolve".into(), active_zone: "stack".into(),
                destination: Some("graveyard".into()), effects: vec![effect.clone()],
                capability_dependencies: vec!["permanent.destroy.fixed_set".into(),
                    "state_query.permanent.mana_value_filter".into(),
                    "quantity_expression.declared_effect_amount".into()],
                ..AbilityIR::default()
            }], ..CardProgram::default()
        };
        let lower = |record: &CardRecord| {
            let ctx = LoweringContext::new(record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_dynamic_mana_value_sweep(&ctx, effect.as_object().unwrap(), &[])
        };
        assert!(matches!(lower(&record), Ok(Operation::DestroyByManaValue {
            bound: SweepManaValue::EqualPaidX, ..
        })));
        record.faces[1].mana_cost = Some("{B}{G}".into());
        assert!(lower(&record).is_err());
        record.faces[1].face_id = "unrelated".into();
        assert!(lower(&record).is_err());
    }

    #[test]
    fn counter_then_bounce_keeps_the_second_declared_permanent_slot() {
        let (record, mut program) = make_record_and_program();
        let mut ability = make_ability("resolve", "stack");
        let bounce = json!({"op":"bounce","card":"$target_group.clause_1.0"});
        ability.effects = vec![json!({"op":"counter_stack_target","stack":"$target_group.clause_0.0"}), bounce.clone()];
        ability.target_schema = Some(json!({"groups":[
            {"categories":["spell"],"id":"clause_0","max":1,"min":1,"source_exclusion":true,"zones":["stack"]},
            {"categories":["permanent"],"id":"clause_1","max":1,"min":1,"zones":["battlefield"]}
        ]}));
        program.abilities = vec![ability];
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
        let spell = TargetRequirement::StackSpell { exclude_self: true, predicate: None };
        assert_eq!(lower_bounce_base(&ctx, bounce.as_object().unwrap(),
            &[spell.clone(), TargetRequirement::Creature], &mut Vec::new()).unwrap(),
            Operation::ReturnToHand { target: 1 });
        assert!(lower_bounce_base(&ctx, bounce.as_object().unwrap(),
            &[TargetRequirement::Creature, spell], &mut Vec::new()).is_err());
    }

    fn make_ability(event: &str, active_zone: &str) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": [],
            "capability_dependencies": [],
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Destroy Test",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Destroy Test",
                "type_line": "Enchantment — Aura"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn shuffle_activation_requires_one_battlefield_target_and_source_payment() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("activate", "battlefield");
        let op = json!({"op":"shuffle_into_library","card":"$target.0"});
        ability.effects = vec![op.clone()];
        ability.capability_dependencies = vec![
            "activation.source_zone_change.fixed".into(),
            "target.revalidate_resolution".into(),
            "zone.single_owner_move.fixed_destination".into(),
        ];
        let map = parse_obj(op);
        let lower = |ab: &AbilityIR, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ab);
            ctx.current_instruction_index = Some(0);
            lower_shuffle_into_library(&ctx, &map, targets, &mut Vec::new())
        };
        for sacrifice in [true, false] {
            ability.cost_schema = Some(json!({"sacrifice_source":sacrifice,"exile_source":!sacrifice}));
            assert_eq!(lower(&ability, &[TargetRequirement::Creature]).unwrap(),
                Operation::ShuffleTargetIntoOwnerLibrary { target: 0 });
            assert!(lower(&ability, &[TargetRequirement::Player]).is_err());
            assert!(lower(&ability, &[]).is_err());
        }
        ability.cost_schema = None;
        assert!(lower(&ability, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn graveyard_permanent_counter_recipe_preserves_the_committed_card_branch() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("activate", "battlefield");
        let node = json!({"op":"exile_public_graveyard_card_result","card":"$target.0",
            "result":{"schema_version":2,"card_type":"permanent","source_counter":{"amount":1,"counter":"+1/+1"}}
        });
        ability.effects = vec![node.clone()];
        ability.capability_dependencies = [
            "card.exile.public_graveyard", "card.exile.public_graveyard_permanent_source_counter",
            "counter.producer.fixed_effect", "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ability);
        let target = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], ..Default::default()
        }};
        let lower = |node: &Value| lower_exile_public_graveyard_card_result(
            &ctx, node.as_object().unwrap(), std::slice::from_ref(&target), &mut Vec::new(),
        );
        assert!(matches!(lower(&node).unwrap(), Operation::Sequence { body }
            if matches!(body.as_slice(), [
                Operation::Exile { target: 0 },
                Operation::Conditional { condition: EffectCondition::PriorZonePermanentCard {
                    slot: 0, origin: Zone::Graveyard,
                }, then_body, else_body },
            ] if else_body.is_empty() && matches!(then_body.as_slice(), [Operation::AddSourceCounters {
                kind: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne, count: 1
            }]))));
        let mut wrong = node;
        wrong["result"]["source_counter"]["amount"] = json!(2);
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn exile_shuffle_binds_only_the_entry_trigger_face_up_card() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("permanent.enter.self", "battlefield");
        let op = json!({"op":"shuffle_into_library","card":"$target.0"});
        ability.effects = vec![op.clone()];
        ability.capability_dependencies = vec![
            "target.revalidate_resolution".into(),
            "zone.single_owner_move.fixed_destination".into(),
        ];
        let map = parse_obj(op);
        let lower = |ability: &AbilityIR, target| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx.current_instruction_index = Some(0);
            lower_shuffle_into_library(&ctx, &map, &[target], &mut Vec::new())
        };
        assert_eq!(
            lower(&ability, TargetRequirement::face_up_exiled_card()).unwrap(),
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
        );
        assert!(lower(&ability, TargetRequirement::Creature).is_err());
        ability.event = "permanent.leave.self".into();
        assert!(lower(&ability, TargetRequirement::face_up_exiled_card()).is_err());
    }

    #[test]
    fn shuffle_owner_draw_rejects_changed_recipient_or_extra_effect() {
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        ab.capability_dependencies = vec![
            "resolution.target_owner_information".into(),
            "target.revalidate_resolution".into(),
            "zone.single_owner_move.fixed_destination".into(),
            "zone.draw.library_to_hand".into(),
        ];
        ab.effects = vec![
            json!({"op":"shuffle_into_library","card":"$target.0"}),
            json!({"op":"draw","count":2,"private":true,
                "player":{"kind":"target_owner_information","index":0,"schema_version":1}}),
        ];
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        }];
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            ctx.current_instruction_index = Some(0);
            lower_shuffle_into_library(&ctx, &parse_obj(ability.effects[0].clone()), &targets, &mut Vec::new())
        };
        assert_eq!(lower(&ab).unwrap(), Operation::ShuffleTargetIntoOwnerLibrary { target: 0 });
        ab.effects[1]["player"]["index"] = json!(1);
        assert!(lower(&ab).is_err());
        ab.effects[1]["player"]["index"] = json!(0);
        ab.effects.push(json!({"op":"draw"}));
        assert!(lower(&ab).is_err());
    }

    #[test]
    fn current_turn_graveyard_return_rejects_changed_owner_or_tapped_arrival() {
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        let mut node = json!({"op":"move_public_zone_set","source":"$source","set":{
            "schema_version":17, "origin":"graveyard", "destination":"battlefield",
            "relation_axis":"owner", "seat_relation":"any", "target_seat":null,
            "exclude_source":false, "battlefield_controller":"actor", "battlefield_tapped":false,
            "query":{"zones":["graveyard"],"token":false,"types_any":["creature"]}
        }});
        ab.effects = vec![node.clone()];
        ab.capability_dependencies = ["condition.history.fixed_public_query",
            "zone.move.current_turn_graveyard_arrivals","zone.move.fixed_public_set"]
            .into_iter().map(String::from).collect();
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        ctx.current_instruction_index = Some(0);
        let lower = |op: &Value| lower_move_public_zone_set(
            &ctx, op.as_object().unwrap(), &[], &mut Vec::new());
        assert!(matches!(lower(&node).unwrap(), Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::CurrentTurnGraveyard { .. }
        }));
        node["set"]["seat_relation"] = json!("actor");
        assert!(lower(&node).is_err());
        node["set"]["seat_relation"] = json!("any");
        node["set"]["battlefield_tapped"] = json!(true);
        assert!(lower(&node).is_err());
    }

    #[test]
    fn lower_destroy_reuses_destroy_source_attachment() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let map = parse_obj(json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        let op = lower_destroy(&ctx, &map, &[], &mut derivs).expect("should lower");
        assert_eq!(
            op,
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Creature),
            }
        );

        let perm_map = parse_obj(json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            }
        }));
        let perm_op = lower_destroy(&ctx, &perm_map, &[], &mut derivs).expect("should lower");
        assert_eq!(
            perm_op,
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: None,
            }
        );
    }

    #[test]
    fn resolution_color_destroy_uses_live_target_condition() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let map = parse_obj(json!({
            "op": "destroy", "card": "$target.0",
            "resolution_target_color": {"color": "U", "schema_version": 1}
        }));
        let op = lower_destroy(&ctx, &map, &[TargetRequirement::Creature], &mut vec![]).unwrap();
        assert!(matches!(op, Operation::Conditional {
            condition: _np_rules_native::game::artifacts::instruction_path::EffectCondition::PublicCondition(
                _np_rules_native::game::artifacts::quantity::PublicCondition::TargetMatches { slot: 0, predicate }
            ), then_body, else_body,
        } if predicate.colors_any == [_np_rules_native::game::artifacts::ManaColor::Blue]
            && matches!(then_body.as_slice(), [Operation::DestructionBatch { .. }])
            && else_body.is_empty()));
        assert!(lower_destroy(&ctx, &map, &[TargetRequirement::Player], &mut vec![]).is_err());
    }

    #[test]
    fn lower_destroy_announced_target_v6() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let map = parse_obj(json!({ "op": "destroy", "card": "$target.0" }));
        let op = lower_destroy(&ctx, &map, &[TargetRequirement::Creature], &mut derivs)
            .expect("should lower");
        assert_eq!(
            op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );
    }

    #[test]
    fn lower_destroy_preserves_w8_diagnostics_for_missing_variants() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        let lowered_cases = [
            json!({ "op": "destroy", "card": "$event.damaged_permanent" }),
            json!({ "op": "destroy", "card": "$event.permanent_object", "regeneration_prohibited": true }),
            json!({ "op": "destroy", "card": "$event.damage_dealer_permanent" }),
            json!({ "op": "destroy", "card": "$event.block_counterpart" }),
        ];

        for raw in lowered_cases {
            let map = parse_obj(raw);
            let op = lower_destroy(&ctx, &map, &[TargetRequirement::Creature], &mut derivs)
                .expect("event-bound destroy must lower to Operation::DestroyEventObject");
            assert!(
                matches!(op, Operation::DestroyEventObject { .. }),
                "expected DestroyEventObject for {map:?}, got {op:?}"
            );
        }

        let cases = [
            json!({ "op": "destroy", "card": "$source.zone_object" }),
            json!({ "op": "destroy", "card": "$target_group.clause_0.0" }),
            json!({ "op": "destroy", "card": "$target_group.target_0.0" }),
            json!({ "op": "destroy", "card": "$target.0", "followup": { "kind": "destroy_nonbasic_land_damage", "amount": 2, "schema_version": 1 } }),
            json!({ "op": "destroy", "card": "$target.0", "revolt_mana_value_destruction_version": 1 }),
            json!({ "op": "destroy", "card": "$target.0", "conditional_destroy_target_state": 1, "target_condition": {} }),
        ];

        for raw in cases {
            let map = parse_obj(raw);
            let err = lower_destroy(&ctx, &map, &[TargetRequirement::Creature], &mut derivs)
                .expect_err("must fail closed");
            assert_ne!(
                err.message,
                "targeted destruction requires the exact announced permanent",
                "generic base error must not swallow W8 diagnostic for {map:?}"
            );
        }
    }

    #[test]
    fn lower_destroy_maps_target_group_clause_slot_v6() {
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        ab.target_schema = Some(json!({
            "groups": [
                {
                    "id": "clause_0",
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "max": 1,
                    "min": 1
                },
                {
                    "id": "clause_1",
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "count": 1
                }
            ]
        }));
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];

        let map0 = parse_obj(json!({ "op": "destroy", "card": "$target_group.clause_0.0" }));
        assert_eq!(
            lower_destroy(&ctx, &map0, &targets, &mut derivs).expect("clause_0.0 lowers"),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        let map1 = parse_obj(json!({
            "op": "destroy",
            "card": "$target_group.clause_1.0",
            "regeneration_prohibited": true
        }));
        assert_eq!(
            lower_destroy(&ctx, &map1, &targets, &mut derivs).expect("clause_1.0 lowers"),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 1 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            }
        );
    }

    #[test]
    fn lower_destroy_rejects_ambiguous_target_group_refs() {
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        ab.target_schema = Some(json!({
            "groups": [
                {
                    "id": "clause_0",
                    "categories": ["card"],
                    "zones": ["graveyard"],
                    "count": 2
                },
                {
                    "id": "clause_1",
                    "categories": ["player"],
                    "zones": ["player"],
                    "max": 1,
                    "min": 1
                }
            ]
        }));
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();
        let targets = [TargetRequirement::Creature, TargetRequirement::Player];

        for raw in [
            json!({ "op": "destroy", "card": "$target_group.clause_0.0" }),
            json!({ "op": "destroy", "card": "$target_group.clause_0.1" }),
            json!({ "op": "destroy", "card": "$target_group.clause_1.0" }),
            json!({ "op": "destroy", "card": "$target_group.missing.0" }),
        ] {
            let map = parse_obj(raw);
            assert!(
                lower_destroy(&ctx, &map, &targets, &mut derivs).is_err(),
                "must fail closed for {map:?}"
            );
        }

        // Mismatched targets.len() must fail closed.
        let map_mismatch = parse_obj(json!({ "op": "destroy", "card": "$target_group.clause_0.0" }));
        assert!(
            lower_destroy(&ctx, &map_mismatch, &[TargetRequirement::Creature], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn entry_sacrifice_requires_the_cast_color_and_self_trigger() {
        use _np_rules_native::game::artifacts::ManaColor;
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("permanent.enter.self", "battlefield");
        let mut node = json!({"op":"self_zone_move", "origin":"battlefield",
            "destination":"graveyard","source_form":"permanent","tapped":false,
            "fixed_source_sacrifice_version":6, "unless_paid":"U"});
        ab.effects = vec![node.clone()];
        ab.capability_dependencies = ["casting.payment.mana_unit_counts",
            "permanent.sacrifice.fixed_source","trigger.condition.source_entry_cast",
            "trigger.event.normalized_zone_change","zone.self_move.activated"]
            .into_iter().map(String::from).collect();
        let lower = |ab: &AbilityIR, op: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ab);
            ctx.current_instruction_index = Some(0);
            lower_self_zone_move(&ctx, op.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert_eq!(lower(&ab, &node).unwrap(),
            Operation::SacrificeSourceUnlessCastWith { color: ManaColor::Blue });
        let mut wrong = ab.clone();
        wrong.event = "activate".into();
        assert!(lower(&wrong, &node).is_err());
        node["unless_paid"] = json!("C");
        assert!(lower(&ab, &node).is_err());
    }

    #[test]
    fn second_draw_graveyard_return_requires_the_optional_owner_binding() {
        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("card.second_draw", "graveyard");
        ability.capability_dependencies = [
            "zone.return.triggered_self_graveyard_hand",
            "effect.choice.optional_fixed",
            "trigger.event.normalized_card_draw",
        ].into_iter().map(str::to_owned).collect();
        ability.event_condition = Some(json!({
            "field":"player","op":"ne","value":"$source.owner"
        }));
        let leaf = json!({
            "op":"self_zone_move","origin":"graveyard","destination":"hand",
            "source_form":"card","tapped":false,"triggered_graveyard_hand_version":1
        });
        ability.effects = vec![json!({
            "op":"offer_optional_effect","player":"$controller","effects":[leaf]
        })];
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(&ability);
        let map = leaf.as_object().unwrap();
        assert_eq!(lower_self_zone_move(&ctx.with_instruction_child(InstructionBranch::Optional, 0),
            map, &[], &mut vec![]).unwrap(), Operation::ReturnSourceToHand);
        assert!(lower_self_zone_move(&ctx.with_instruction_child(InstructionBranch::Then, 0),
            map, &[], &mut vec![]).is_err());
        assert!(lower_self_zone_move(&ctx, map, &[], &mut vec![]).is_err());
    }

    #[test]
    fn lower_self_zone_move_triggered_graveyard_events_v6() {
        let (record, program) = make_record_and_program();
        let mut derivs = Vec::new();

        // Triggered graveyard->hand (Blood Speaker / Sosuke's Summons / Veilborn Ghoul shape).
        let mut hand_ab = make_ability("permanent.enter", "graveyard");
        hand_ab.capability_dependencies =
            vec!["zone.return.triggered_self_graveyard_hand".to_string()];
        let mut hand_ctx = LoweringContext::new(&record, &program, 6);
        hand_ctx.current_ability = Some(&hand_ab);
        let hand_map = parse_obj(json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "hand",
            "source_form": "card",
            "tapped": false,
            "triggered_graveyard_hand_version": 1
        }));
        assert_eq!(
            lower_self_zone_move(&hand_ctx, &hand_map, &[], &mut derivs).expect("hand lowers"),
            Operation::ReturnSourceToHand
        );
        // Unknown key must fail closed.
        let hand_extra = parse_obj(json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "hand",
            "source_form": "card",
            "tapped": false,
            "triggered_graveyard_hand_version": 1,
            "extra": true
        }));
        assert!(lower_self_zone_move(&hand_ctx, &hand_extra, &[], &mut derivs).is_err());

        // Triggered graveyard->battlefield untapped (Bloodghast / Akoum Firebird shape).
        let mut bf_ab = make_ability("land.enter", "graveyard");
        bf_ab.capability_dependencies =
            vec!["zone.return.triggered_self_graveyard_battlefield".to_string()];
        let mut bf_ctx = LoweringContext::new(&record, &program, 6);
        bf_ctx.current_ability = Some(&bf_ab);
        let bf_untapped = parse_obj(json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": false,
            "triggered_graveyard_battlefield_version": 1
        }));
        assert_eq!(
            lower_self_zone_move(&bf_ctx, &bf_untapped, &[], &mut derivs)
                .expect("untapped lowers"),
            Operation::ReanimateSourceUntapped
        );

        let mut draw_ab = make_ability("card.drawn", "graveyard");
        draw_ab.capability_dependencies = bf_ab.capability_dependencies.clone();
        draw_ab.capability_dependencies.push("trigger.event.normalized_card_draw".into());
        let mut draw_ctx = LoweringContext::new(&record, &program, 6);
        draw_ctx.current_ability = Some(&draw_ab);
        assert!(lower_self_zone_move(&draw_ctx, &bf_untapped, &[], &mut derivs).is_err());
        let mut draw_map = bf_untapped.clone();
        draw_map.insert("tapped".into(), json!(true));
        assert_eq!(lower_self_zone_move(&draw_ctx, &draw_map, &[], &mut derivs).unwrap(),
            Operation::ReanimateSourceTapped);

        let mut step_ab = make_ability("step.begin", "graveyard");
        step_ab.capability_dependencies = bf_ab.capability_dependencies.clone();
        let mut step_ctx = LoweringContext::new(&record, &program, 6);
        step_ctx.current_ability = Some(&step_ab);
        assert!(lower_self_zone_move(&step_ctx, &bf_untapped, &[], &mut derivs).is_err());
        step_ab.coverage.push("intervening_condition".into());
        let mut step_ctx = LoweringContext::new(&record, &program, 6);
        step_ctx.current_ability = Some(&step_ab);
        assert_eq!(
            lower_self_zone_move(&step_ctx, &bf_untapped, &[], &mut derivs).unwrap(),
            Operation::ReanimateSourceUntapped
        );

        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
        let mut crime = make_ability("player.committed_crime", "graveyard");
        crime.capability_dependencies = ["player.action.crime", "trigger.event.normalized_public_action",
            "zone.return.triggered_self_graveyard_battlefield", "effect.choice.optional_fixed_mana_payment"]
            .into_iter().map(String::from).collect();
        crime.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.owner"}));
        crime.effects = vec![json!({"op":"offer_optional_mana_payment","player":"$controller",
            "cost":{"GENERIC":0,"W":0,"B":1,"U":0,"G":0,"R":0,"C":0},"effects":[bf_untapped]})];
        let mut crime_ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        crime_ctx.current_ability = Some(&crime);
        assert!(lower_self_zone_move(&crime_ctx, &bf_untapped, &[], &mut derivs).is_err());
        let paid = crime_ctx.with_instruction_child(InstructionBranch::Then, 0);
        assert_eq!(lower_self_zone_move(&paid, &bf_untapped, &[], &mut derivs).unwrap(),
            Operation::ReanimateSourceUntapped);
        assert!(lower_self_zone_move(&paid, &hand_map, &[], &mut derivs).is_err());

        // Triggered graveyard->battlefield tapped (creature.dies shape).
        let mut dies_ab = make_ability("creature.dies", "graveyard");
        dies_ab.capability_dependencies =
            vec!["zone.return.triggered_self_graveyard_battlefield".to_string()];
        let mut dies_ctx = LoweringContext::new(&record, &program, 6);
        dies_ctx.current_ability = Some(&dies_ab);
        let bf_tapped = parse_obj(json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": true,
            "triggered_graveyard_battlefield_version": 1
        }));
        assert_eq!(
            lower_self_zone_move(&dies_ctx, &bf_tapped, &[], &mut derivs).expect("tapped lowers"),
            Operation::ReanimateSourceTapped
        );

        // Aura-attach rider must remain rejected (no silent drop).
        let attach_rider = parse_obj(json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": false,
            "graveyard_aura_entry": {
                "logical_object_id": "$context.card_object_identity",
                "ref": "$context.card"
            }
        }));
        assert!(lower_self_zone_move(&bf_ctx, &attach_rider, &[], &mut derivs).is_err());

        // Targeted call must remain rejected.
        assert!(
            lower_self_zone_move(&hand_ctx, &hand_map, &[TargetRequirement::Creature], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn source_sacrifice_version_seven_supplies_its_fixed_spirit_group() {
        let (record, program) = make_record_and_program();
        let op = serde_json::json!({
            "op":"self_zone_move","destination":"graveyard","origin":"battlefield",
            "source_form":"permanent","tapped":false,"fixed_source_sacrifice_version":7
        });
        let mut ability = make_ability("permanent.graveyard", "battlefield");
        ability.effects = vec![op.clone()];
        ability.capability_dependencies = [
            "permanent.sacrifice.fixed_source", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "token.creation.fixed_definition",
        ].into_iter().map(str::to_owned).collect();
        ability.event_condition = Some(serde_json::json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["creature"]},
        ]}));
        let lower = |ability: &AbilityIR, tokens: &mut Vec<TokenDefinition>| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_self_zone_move(&ctx, op.as_object().unwrap(), &[], tokens)
        };
        let mut tokens = Vec::new();
        assert!(matches!(lower(&ability, &mut tokens).unwrap(), Operation::SacrificeSourceForTokens {
            count: 4, ..
        }));
        assert_eq!(tokens.len(), 1);
        ability.event_condition = None;
        assert!(lower(&ability, &mut tokens).is_err());
        assert_eq!(tokens.len(), 1);
    }

    #[test]
    fn owner_same_turn_return_preserves_seat_and_card_scope() {
        use _np_rules_native::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("resolve", "stack");
        ability.capability_dependencies = [
            "condition.history.fixed_public_query", "zone.move.fixed_public_set",
            "attachment.aura.typed_restriction",
        ].into_iter().map(str::to_owned).collect();
        let mut op = serde_json::json!({
            "op": "move_public_zone_set", "source": "$source",
            "set": {
                "battlefield_controller": "owner", "battlefield_tapped": false,
                "destination": "battlefield", "exclude_source": false, "origin": "graveyard",
                "query": { "zones": ["graveyard"], "token": false,
                    "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"] },
                "relation_axis": "owner", "schema_version": 7, "seat_relation": "actor", "target_seat": null
            }
        });
        ability.effects = vec![op.clone()];
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(&ability);
        let lower = |op: &Value| lower_move_public_zone_set(
            &ctx, op.as_object().unwrap(), &[], &mut vec![],
        );
        assert_eq!(lower(&op).unwrap(), Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::CurrentTurnGraveyard {
                scope: Return::OwnPermanentsToOwnerBattlefield
            },
        });
        op["set"]["seat_relation"] = serde_json::json!("any");
        assert!(lower(&op).is_err());
        op["set"]["query"]["types_any"] = serde_json::json!(["artifact", "creature", "enchantment", "land"]);
        assert_eq!(lower(&op).unwrap(), Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::CurrentTurnGraveyard {
                scope: Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield
            },
        });
    }

    #[test]
    fn entry_destruction_keeps_the_exact_kicker_branch_operand() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("permanent.enter.self", "battlefield");
        ability.capability_dependencies = [
            "permanent.destroy.fixed_set", "trigger.effect.fixed_event",
            "trigger.entry.fixed_kicked_result", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let mut op = serde_json::json!({
            "op": "destroy_all", "source": "$source.zone_object", "kicked_entry_destruction": 1,
            "set": {
                "controller_relation": "actor", "target_controller": null, "exclude_source": true,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] }
            }
        });
        ability.effects = vec![op.clone()];
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(&ability);
        assert!(matches!(lower_destroy_all(&ctx, op.as_object().unwrap(),
            &[], &mut vec![]).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldExpandIfKicked { predicate }, ..
                }
            } if predicate.exclude_source
        ));
        op["set"]["controller_relation"] = serde_json::json!("opponents");
        assert!(lower_destroy_all(&ctx, op.as_object().unwrap(), &[], &mut vec![]).is_err());
    }

    #[test]
    fn paid_graveyard_source_exile_preserves_the_single_graveyard_target() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("activate", "graveyard");
        ability.capability_dependencies = [
            "card.exile.public_graveyard", "target.revalidate_resolution",
            "activation.source_zone_change.fixed",
        ].into_iter().map(str::to_owned).collect();
        let op = serde_json::json!({ "op": "exile_public_graveyard_card", "card": "$target.0" });
        ability.effects = vec![op.clone()];
        let targets = [TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
        }];
        ability.cost_schema = Some(serde_json::json!({ "exile_source": true }));
        let lower = |ability| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_exile_public_graveyard_card_base(
                &ctx, op.as_object().unwrap(), &targets, &mut vec![],
            )
        };
        assert_eq!(lower(&ability).unwrap(), Operation::Exile { target: 0 });
        let mut malformed = ability.clone();
        malformed.cost_schema = Some(serde_json::json!({ "exile_source": false }));
        assert!(lower(&malformed).is_err());
    }

    #[test]
    fn same_name_destruction_lowers_only_the_pinned_anchor_and_type() {
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};

        let (record, program) = make_record_and_program();
        let mut ability = make_ability("resolve", "stack");
        ability.capability_dependencies = [
            "permanent.destroy.fixed_set",
            "permanent.destroy.same_name_anchored_set",
            "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let mut op = serde_json::json!({
            "op": "destroy_all", "source": "$source",
            "set": {
                "schema_version": 2, "selection_kind": "same_name_anchored_destruction",
                "stack_ref": "$stack", "target_ref": "$target.0", "permanent_type": "artifact"
            }
        });
        ability.effects = vec![op.clone()];
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(&ability);
        let target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..Default::default()
            },
        };
        assert!(matches!(lower_destroy_all(&ctx, op.as_object().unwrap(),
            std::slice::from_ref(&target), &mut vec![]).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldSameName {
                        slot: 0, permanent_type: Some(CardType::Artifact)
                    },
                    ..
                }
            }
        ));
        assert!(lower_destroy_all(&ctx, op.as_object().unwrap(),
            &[TargetRequirement::Creature], &mut vec![]).is_err());
        op["set"]["target_ref"] = serde_json::json!("$target.1");
        assert!(lower_destroy_all(&ctx, op.as_object().unwrap(), &[target], &mut vec![]).is_err());
    }

    #[test]
    fn paid_x_graveyard_return_requires_owner_control_and_terminal_exile() {
        let (mut record, program) = make_record_and_program();
        record.mana_cost = Some("{X}{W}{W}{W}".into());
        let mut ability = make_ability("resolve", "stack");
        ability.destination = Some("exile".into());
        ability.capability_dependencies = [
            "attachment.aura.typed_restriction", "quantity_expression.declared_effect_amount",
            "zone.exile.resolving_spell", "zone.move.announced_owned_graveyard_return",
            "zone.move.fixed_public_set",
        ].into_iter().map(str::to_owned).collect();
        let mut op = serde_json::json!({
            "op":"move_public_zone_set","source":"$source",
            "set": {
                "announced_mana_value_max":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1},
                "battlefield_controller":"owner","battlefield_tapped":false,
                "destination":"battlefield","exclude_source":false,"origin":"graveyard",
                "query":{"zones":["graveyard"],"types_any":["creature","planeswalker"],"token":false},
                "relation_axis":"owner","schema_version":5,"seat_relation":"actor","target_seat":null
            }
        });
        ability.effects = vec![op.clone()];
        let lower = |ability: &AbilityIR, op: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_move_public_zone_set(&ctx, op.as_object().unwrap(), &[], &mut vec![])
        };
        assert_eq!(lower(&ability, &op).unwrap(), Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX,
        });
        op["set"]["battlefield_tapped"] = serde_json::json!(true);
        assert!(lower(&ability, &op).is_err());
        op["set"]["battlefield_tapped"] = serde_json::json!(false);
        ability.destination = Some("graveyard".into());
        assert!(lower(&ability, &op).is_err());
    }

    #[test]
    fn spell_sweep_requires_printed_x_or_exact_variable_life_cost() {
        use _np_rules_native::game::artifacts::instruction::SweepManaValue;
        let (mut record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        let mut op = json!({"op":"destroy_all","source":"$source","set":{
            "controller_relation":"any","exclude_source":false,"target_controller":null,
            "query":{"zones":["battlefield"],"types_all":["artifact"]},
            "mana_value_filter":{"comparison":"at_most","schema_version":1,
                "value":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}}
        }});
        ab.effects = vec![op.clone()];
        ab.capability_dependencies = ["permanent.destroy.fixed_set",
            "state_query.permanent.mana_value_filter","quantity_expression.declared_effect_amount"]
            .into_iter().map(String::from).collect();
        let lower = |record: &CardRecord, ab: &AbilityIR, op: &Value| {
            let mut ctx = LoweringContext::new(record, &program, 6);
            ctx.current_ability = Some(ab);
            ctx.current_instruction_index = Some(0);
            lower_destroy_all(&ctx, op.as_object().unwrap(), &[], &mut Vec::new())
        };
        record.mana_cost = Some("{X}{R}".into());
        assert!(matches!(lower(&record, &ab, &op).unwrap(), Operation::DestroyByManaValue {
            bound: SweepManaValue::AtMostPaidX, ..
        }));
        record.mana_cost = Some("{R}".into());
        assert!(lower(&record, &ab, &op).is_err());
        ab.capability_dependencies.extend(["casting.additional_cost.announced_x_life".into(),
            "casting.additional_cost.fixed_life_payment".into()]);
        assert!(lower(&record, &ab, &op).is_err());
        ab.cost_schema = Some(json!({"additional_costs":[
            {"kind":"announced_x_life","parameter":"x","schema_version":1}
        ]}));
        assert!(lower(&record, &ab, &op).is_ok());
        op["set"]["mana_value_filter"]["comparison"] = json!("equal");
        assert!(lower(&record, &ab, &op).is_err());
    }

    #[test]
    fn mana_value_sweep_requires_sacrifice_and_exact_dynamic_amount() {
        use _np_rules_native::game::artifacts::instruction::SweepManaValue;
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("activate", "battlefield");
        let mut op = json!({"op":"destroy_all","source":"$source","set":{
            "controller_relation":"any","exclude_source":false,"target_controller":null,
            "query":{"zones":["battlefield"],"types_any":["artifact","creature","enchantment"]},
            "mana_value_filter":{"comparison":"at_most","schema_version":1,
                "value":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}}
        }});
        ab.effects = vec![op.clone()];
        ab.cost_schema = Some(json!({"sacrifice_source":true,"announced_x_symbols":1}));
        ab.capability_dependencies = ["permanent.destroy.fixed_set",
            "state_query.permanent.mana_value_filter","activation.source_zone_change.fixed",
            "activation.mana_cost.announced_x","activation.mana_cost.announced_x_source_sacrifice",
            "quantity_expression.declared_effect_amount"].into_iter().map(String::from).collect();
        let lower = |ab: &AbilityIR, operation: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ab);
            ctx.current_instruction_index = Some(0);
            lower_destroy_all(&ctx, operation.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert!(matches!(lower(&ab, &op).unwrap(), Operation::DestroyByManaValue {
            bound: SweepManaValue::AtMostPaidX, ..
        }));
        let mut missing = ab.clone();
        missing.cost_schema = None;
        assert!(lower(&missing, &op).is_err());
        op["set"]["mana_value_filter"]["value"]["coefficient"] = json!(2);
        assert!(lower(&ab, &op).is_err());
    }

    #[test]
    fn attached_destruction_binds_only_the_declared_host() {
        use _np_rules_native::game::artifacts::instruction::AttachedDestructionScope;
        let (record, program) = make_record_and_program();
        let mut ab = make_ability("resolve", "stack");
        let node = json!({"op":"destroy_all", "source":"$source", "set":{
            "schema_version":1, "scope":"auras_equipment_on_creature",
            "target_ref":"$target.0", "selection_kind":"attached_permanent_destruction"}});
        ab.effects = vec![node.clone()];
        ab.capability_dependencies = vec!["permanent.destroy.attached_set".into(),
            "permanent.destroy.fixed_set".into(), "target.revalidate_resolution".into()];
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        ctx.current_instruction_index = Some(0);
        let mut map = parse_obj(node);
        let lower = |m: &Map<String, Value>, targets: &[TargetRequirement]| {
            lower_destroy_all(&ctx, m, targets, &mut Vec::new())
        };
        assert_eq!(lower(&map, &[TargetRequirement::Creature]).unwrap(),
            Operation::DestroyAttachedSet { scope: AttachedDestructionScope::AurasEquipmentOnCreature });
        assert!(lower(&map, &[]).is_err());
        assert!(lower(&map, &[TargetRequirement::Player]).is_err());
        map.get_mut("set").unwrap()["target_ref"] = json!("$target.1");
        assert!(lower(&map, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn lower_destroy_all_surfaces_fallback_diagnostics() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Targeted destroy_all without selection_kind surfaces destruction_removal_sac's diagnostic.
        let targeted = parse_obj(json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "query": {},
                "exclude_source": false
            }
        }));
        let err = lower_destroy_all(&ctx, &targeted, &[TargetRequirement::Player], &mut derivs)
            .expect_err("must fail closed");
        assert_ne!(
            err.message,
            "destroy_all requires V3+, no targets, and `$source`"
        );
        assert!(
            err.message.contains("target_relative_power_destruction"),
            "unexpected diagnostic: {}",
            err.message
        );

        // Unsupported selection_kind surfaces its specific diagnostic.
        let bad_kind = parse_obj(json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "selection_kind": "attached_permanent_destruction"
            }
        }));
        let err = lower_destroy_all(&ctx, &bad_kind, &[TargetRequirement::Creature], &mut derivs)
            .expect_err("must fail closed");
        assert!(
            err.message.contains("attached_permanent_destruction"),
            "unexpected diagnostic: {}",
            err.message
        );

        // Untargeted v6 followup error surfaces from destruction::lower_destroy_all.
        let bad_followup = parse_obj(json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "query": {},
                "exclude_source": false
            },
            "followup": {
                "schema_version": 1,
                "scope": { "target_controller": "$target.0" },
                "effect": { "kind": "life_delta", "delta": 1, "player": "$controller" }
            }
        }));
        let err = lower_destroy_all(&ctx, &bad_followup, &[], &mut derivs)
            .expect_err("must fail closed");
        assert_ne!(
            err.message,
            "destroy_all requires V3+, no targets, and `$source`"
        );
        assert!(
            !err.message.contains("no per-destroyed-permanent result binding"),
            "expected destruction::lower_destroy_all diagnostic, got: {}",
            err.message
        );

        // Non-null source / unknown key surfaces destruction::lower_destroy_all's diagnostic.
        let bad_source = parse_obj(json!({
            "op": "destroy_all",
            "source": "$other",
            "set": {}
        }));
        let err = lower_destroy_all(&ctx, &bad_source, &[], &mut derivs)
            .expect_err("must fail closed");
        assert!(
            err.message.contains("$source.zone_object"),
            "unexpected diagnostic: {}",
            err.message
        );
    }
}
