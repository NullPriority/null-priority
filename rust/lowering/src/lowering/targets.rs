//! Target-grammar compatibility paths and source-specific compilation.
//!
//! Canonical domains, cardinality and grouped-role parsing live in
//! `np-lower-targets`. This facade retains only the modal, spell-price and
//! source-clause checks that compose other compiler owners.

pub use np_lower_targets::targets::*;

use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u32, reject_unknown_keys,
};
use np_card_program::artifacts::action_targets::{
    ActivationOpponentComparison, SharedPermanentTypeLink, SharedPermanentTypeScope,
    StackAbilityKind, TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal,
    TargetGroup, TargetGroupId, TargetRequirement,
};
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ControllerSeatBinding, CounterMinimumFilter,
    DamageHistoryFilter, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate,
    ObjectStatePredicate, SeatRelation, StackItemFilter, TargetPredicateFilter,
};
use np_card_program::artifacts::cost::{CastModeLimitCondition, CastModeLimitSpec};
use np_card_program::artifacts::{CardType, Keyword, ManaColor};
use np_game_types::object::Zone;


const MAX_MODES_LIMIT: u32 = 16;

/// Keep the same-owner contract on the group. Slots index the announced prefix.
#[cfg(test)]
#[test]
fn single_graveyard_paid_x_group_keeps_its_owner_choice() {
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut schema = json!({"categories":["card"],"zones":["graveyard"],
        "count_parameter":{"schema_version":1,"parameter":"x","selection":"exact"},
        "owner_relation":"any","same_owner":true,
    });
    let group = lower_target_group(&ctx, &schema).unwrap();
    assert!(group.is_exact_x_single_graveyard());
    schema["same_owner"] = json!(false);
    assert!(lower_target_group(&ctx, &schema).is_err());
    schema.as_object_mut().unwrap().remove("same_owner");
    let unrestricted = lower_target_group(&ctx, &schema).unwrap();
    assert!(matches!(unrestricted.count, TargetCount::AnnouncedX { up_to: false, .. }));
    assert!(!unrestricted.same_owner);
    assert!(!unrestricted.is_exact_x_single_graveyard());
}

pub(super) fn same_owner_graveyard_exile_slots(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Vec<u8>> {
    if targets.is_empty()
        && groups == [TargetGroup::opposing_graveyard_pair()]
        && ctx.current_instruction_index == Some(0)
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            opponent_graveyard_exile_then_explore(ctx, ability) && &ability.effects[0] == effect
        })
    {
        return Ok(vec![0, 1]);
    }
    if ctx.schema_version >= 6 && targets.is_empty()
        && groups == [TargetGroup::discard_source_graveyard_exile()]
        && ctx.current_instruction_index == Some(0) && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            super::activations::channel::has_discard_source_graveyard_exile(ability)
                && ability.effects.as_slice() == std::slice::from_ref(effect)
        })
    {
        return Ok(vec![0,1]);
    }
    let maximum = match effect.get("maximum_targets").and_then(Value::as_u64) {
        Some(2) => 2u8,
        Some(3) => 3u8,
        Some(4) => 4u8,
        _ => return Err(LoweringError::native("unsupported grouped graveyard exile maximum")),
    };
    let source_ok = ctx.current_ability.is_some_and(|ab| {
        matches!(
            (ab.event.as_str(), ab.active_zone.as_str(), maximum),
            ("resolve", "stack", 3 | 4) | ("activate", "battlefield", 2 | 3)
                | ("permanent.enter.self", "battlefield", 2)
        )
    });
    if ctx.schema_version < 6
        || !source_ok
        || !targets.is_empty()
        || groups != [TargetGroup::same_owner_graveyard_cards(u16::from(maximum))]
        || effect != &serde_json::json!({
            "op": "exile_public_graveyard_targets", "cards": "$targets", "maximum_targets": maximum
        })
    {
        return Err(LoweringError::native(
            "grouped graveyard exile requires one same-owner group with matching bounds",
        ));
    }
    Ok((0..maximum).collect())
}

/// Lower grouped roles, retaining the source-specific linked-exile composition.
pub fn lower_target_groups(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    if map.contains_key("opponent_graveyard_target_groups") {
        return super::linked_exile::cohorts::opponent_graveyard_group(ctx, schema).map(|group| vec![group]);
    }
    np_lower_targets::targets::lower_target_groups(ctx, schema)
}

/// Lower a single `multikicker_target_cost` target schema into a distinct
/// `TargetGroup` backed by `TargetCount::PaidAddon { slot, base: 1 }`.
pub(crate) fn lower_multikicker_target_group(
    ctx: &LoweringContext<'_>,
    ability: &super::input::AbilityIR,
    schema: &Value,
) -> LoweringResult<Vec<TargetGroup>> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "multikicker_target_cost requires schema version 6+",
        ));
    }
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("multikicker target schema must be a mapping")
    })?;
    let raw_cost = map.get("multikicker_target_cost").ok_or_else(|| {
        LoweringError::native("multikicker target schema missing `multikicker_target_cost`")
    })?;
    let cost_spec =
        super::costs::multikicker::parse_multikicker_target_cost(ctx.schema_version, raw_cost)?;
    if cost_spec.requirements.generic != 1 || cost_spec.requirements.colored != [0; 6] {
        return Err(LoweringError::native(
            "multikicker_target_cost must be {GENERIC: 1}",
        ));
    }
    let slot = super::costs::multikicker::resolve_multikicker_addon_slot(
        ctx,
        ability,
        &cost_spec.instance_id,
    )?;
    let mut base_schema = map.clone();
    base_schema.remove("multikicker_target_cost");
    base_schema.insert("count".to_string(), Value::from(1u64));
    let requirements = lower_targets(ctx, &Value::Object(base_schema))?;
    let [requirement] = requirements.as_slice() else {
        return Err(LoweringError::native(
            "multikicker target schema must lower to exactly one target requirement",
        ));
    };
    let group = TargetGroup {
        globally_distinct: true,
        ..TargetGroup::new(
            TargetGroupId(0),
            requirement.clone(),
            TargetCount::PaidAddon {
                slot: np_card_program::artifacts::cost::CostSlotId(slot),
                base: 1,
            },
        )
    };
    group.validate().map_err(LoweringError::native)?;
    Ok(vec![group])
}

/// Earlier finite-redirection captures used the mixed player/creature/planeswalker
/// envelope for the printed words "any target". Recover the full target domain
/// only when the activation catalog and pinned Oracle line prove this exact clause.
fn source_attested_paid_damage_redirection_any_target(ctx: &LoweringContext<'_>, schema: &Value) -> bool {
    let Some(ability) = ctx.current_ability else { return false; };
    if ctx.schema_version < 6 || ability.event != "activate" || ability.active_zone != "battlefield"
        || ability.target_schema.as_ref() != Some(schema)
        || !ability.has_capability("damage.redirection.next_point_paid")
        || *schema != serde_json::json!({
            "zones":["player","battlefield"],"categories":["player","permanent"],
            "predicate":"player_or_creature_or_planeswalker","count":1
        })
    {
        return false;
    }
    let [effect] = ability.effects.as_slice() else { return false; };
    let Some(subject) = effect.get("subject").and_then(Value::as_str) else { return false; };
    let phrase = match subject {
        "$source" => "this creature",
        "$attached" => "enchanted creature",
        _ => return false,
    };
    if *effect != serde_json::json!({
        "op":"create_damage_redirection","source":"$source","subject":subject,
        "destination":"$target.0","maximum_damage":1
    }) {
        return false;
    }
    let expected = format!("The next 1 damage that would be dealt to {phrase} this turn is dealt to any target instead.");
    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let mut catalogs = ability.handlers.iter().filter(|handler|
        handler.get("handler_id").and_then(Value::as_str) == Some("activation.catalog.pinned.v1"));
    let Some(handler) = catalogs.next() else { return false; };
    if catalogs.next().is_some()
        || handler.get("event").and_then(Value::as_str) != Some("activate")
        || handler.get("schema_version").and_then(Value::as_u64) != Some(1)
        || handler.pointer("/ability/target_schema") != Some(schema)
        || handler.pointer("/ability/effect_text").and_then(Value::as_str) != Some(expected.as_str())
    {
        return false;
    }
    let line = handler.pointer("/ability/line_index").and_then(Value::as_u64)
        .and_then(|index| usize::try_from(index).ok()).and_then(|index| oracle.lines().nth(index))
        .map(str::trim);
    let Some(line) = line else { return false; };
    let Some((cost, clause)) = line.split_once(": ") else { return false; };
    clause == expected
        && handler.pointer("/ability/oracle_line").and_then(Value::as_str) == Some(line)
        && handler.pointer("/ability/cost_text").and_then(Value::as_str) == Some(cost)
}

pub fn lower_targets(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<TargetRequirement>> {
    if ctx.schema_version >= 6 && ctx.has_capability("stack.target.change.source_directed")
        && *schema == serde_json::json!({
            "categories":["spell"],"count":1,"predicate":"single_announced_stack_target",
            "types_any":["instant","sorcery"],"zones":["stack"]
        })
    {
        return Ok(vec![TargetRequirement::single_target_instant_or_sorcery()]);
    }
    if schema.get("graveyard_from_battlefield_this_turn").is_some() && schema.get("up_to").is_some() {
        return Err(LoweringError::native("optional graveyard arrivals require a declared group"));
    }
    if schema.get("attack_limit").is_some() {
        return Err(LoweringError::native("attack history needs one retained target group"));
    }
    if schema.get("excluded_player_seat").is_some() {
        let attested_cast_trigger = ctx.current_ability.is_some_and(|ability| {
            ability.event == "spell.cast" && ability.active_zone == "battlefield"
                && ability.has_capability("target.player.other_than_original_spell_caster")
                && ability.has_capability("target.revalidate_resolution")
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field": "caster_spell_number", "op": "eq", "value": 1
                }))
        });
        if ctx.schema_version >= 6 && attested_cast_trigger && schema == &serde_json::json!({
            "categories":["player"], "count":1,
            "excluded_player_seat":"$context.original_spell_caster", "zones":["player"]
        }) {
            return Ok(vec![TargetRequirement::PlayerOtherThanCastActor]);
        }
        return Err(LoweringError::native("excluded cast actor requires its exact first-spell trigger"));
    }
    if schema.get("shared_creature_type").is_some() {
        if ctx.schema_version < 6 || schema != &serde_json::json!({
            "categories":["card"],"count":2,"owner_relation":"you","shared_creature_type":true,
            "types_any":["creature"],"zones":["graveyard"]
        }) {
            return Err(LoweringError::native("shared creature type requires two own graveyard creature cards"));
        }
        return Ok(vec![TargetRequirement::shared_creature_return(); 2]);
    }
    if let Some(map) = schema.as_object()
        && map.get("kind").and_then(Value::as_str) == Some("object")
        && map.contains_key("max_targets")
    {
        return np_lower_targets::targets::lower_attacking_object_target(ctx.schema_version, map);
    }
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("targeted action requires one exact declared occurrence")
    })?;
    let version = ctx.schema_version;
    if version >= 6 && super::context::is_spell_source(ctx)
        && ctx.has_capability("zone.single_owner_move.exiled_flashback_to_hand")
        && schema == &serde_json::json!({
            "categories": ["card"], "count": 1, "face_down": false,
            "keywords_all": ["flashback"], "owner_relation": "you", "zones": ["exile"]
        })
    {
        return Ok(vec![TargetRequirement::owned_exiled_flashback_card()]);
    }
    if version >= 6 && ctx.current_ability.is_some_and(
        super::triggers::entry_and_zone::death::is_flying_death_mana_return,
    ) && ctx.current_ability.and_then(|ability| ability.target_schema.as_ref()) == Some(schema)
    {
        return Ok(vec![TargetRequirement::below_death_mana_graveyard_creature()]);
    }
    if version >= 6 && super::instructions::zone_moves::reanimation_riders::is_chosen_type_finality(ctx)
        && schema == &serde_json::json!({
            "categories":["card"],"count":1,"owner_relation":"you",
            "predicate":"source_chosen_creature_type","types_any":["creature"],"zones":["graveyard"]
        })
    {
        return Ok(vec![TargetRequirement::source_chosen_type_graveyard_creature()]);
    }
    if version >= 6 && super::instructions::zone_moves::is_self_entry_spent_graveyard_return(ctx)
        && schema == &serde_json::json!({
            "categories": ["card"], "controller_relation": "you", "count": 1,
            "mana_value_max_source": "self_entry_mana_spent_total", "permanent_only": true,
            "types_none": ["creature", "land"], "zones": ["graveyard"]
        })
    {
        return Ok(vec![TargetRequirement::self_entry_spent_graveyard_card()]);
    }
    if source_attested_paid_damage_redirection_any_target(ctx, schema) {
        return Ok(vec![TargetRequirement::AnyTarget]);
    }
    if version >= 6 && exact_stack_x_target(schema) {
        return Ok(vec![TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX),
                ..ObjectPredicate::default()
            }),
        }]);
    }

    if map.contains_key("groups") && version >= 4 {
        if let Some(roles) = match_grouped_creature_damage_roles(version, map) {
            return Ok(roles);
        }
        let groups = lower_target_groups(ctx, schema)?;
        let mut expanded = Vec::new();
        for group in groups {
            if group.division_spec.is_none()
                && let TargetCount::Fixed(count) = group.count
                && count > 1
            {
                expanded.extend(std::iter::repeat_n(group.requirement, usize::from(count)));
            } else {
                expanded.push(group.requirement);
            }
        }
        return Ok(expanded);
    }

    np_lower_targets::targets::lower_flat_targets(ctx, schema)
}

fn commander_relic_sweep(node: &Value) -> bool {
    *node == serde_json::json!({
        "op":"damage_fixed_set", "source":"$source",
        "amount":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1},
        "groups":[{"kind":"permanents","controller_relation":"any","target_controller":null,
            "query":{"colorless":null,"colors_all":[],"colors_any":[],"controller":null,
                "exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"keywords_none":["flying"],"known_to_actor":null,
                "minimum_color_count":null,"owner":null,"state_predicate":null,"subtypes_all":[],"subtypes_any":[],
                "supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],
                "zones":["battlefield"]}}]
    })
}

fn lower_mode_entry(
    ctx: &LoweringContext<'_>,
    ordinal: u32,
    mode_value: &Value,
) -> LoweringResult<ModeBranch> {
    let mode_map = mode_value.as_object().ok_or_else(|| {
        LoweringError::native("mode result is outside the exact ordered authoring shape")
    })?;
    let effects = mode_map
        .get("effects")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("mode result is outside the exact ordered authoring shape")
        })?;
    let mechanics = mode_map
        .get("mechanics")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native("mode result is outside the exact ordered authoring shape")
        })?;
    if effects.is_empty()
        || mechanics.is_empty()
        || mechanics
            .iter()
            .any(|entry| entry.as_str().is_none_or(str::is_empty))
    {
        return Err(LoweringError::native(
            "mode result is outside the exact ordered authoring shape",
        ));
    }

    let mut target_map = Map::new();
    for (field, value) in mode_map {
        if field != "effects" && field != "mechanics" {
            target_map.insert(field.clone(), value.clone());
        }
    }
    if ctx.schema_version >= 6
        && target_map.get("group_scope").and_then(Value::as_str) == Some("mode")
    {
        target_map.remove("group_scope");
    }
    let target_is_empty_groups = ctx.schema_version >= 5
        && target_map.len() == 1
        && target_map
            .get("groups")
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty);
    // A ranged clause must remain a declaration domain, not one mandatory slot.
    let raw = Value::Object(target_map);
    let (targets, target_groups) = if raw.as_object().is_some_and(Map::is_empty) || target_is_empty_groups {
        (vec![], vec![])
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [effect]
        if effect.get("fixed_target_role_damage").is_some())
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::instructions::modifiers_keywords::stat_changes_modify_multi::requires_modal_creature_modifier_group(&raw, effects)
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::instructions::zone_moves::bounce_bounce_multi::requires_ranged_bounce_group(&raw, effects)
    {
        (Vec::new(), lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if super::instructions::zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(node))
    {
        (vec![], lower_target_groups(ctx, &raw)?)
    } else if ctx.schema_version >= 6
        && super::exact_x_destruction_clause(&raw, effects)
    {
        let groups = lower_target_groups(ctx, &raw)?;
        if !matches!(groups.as_slice(), [g] if g.requirement.is_battlefield_object()
            && matches!(g.count, TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false })
            && g.division.is_none() && g.division_spec.is_none())
        {
            return Err(LoweringError::native("modal destruction requires exactly X permanents"));
        }
        (Vec::new(), groups)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if super::instructions::zone_moves::announced_move::is_modal_twice_x_graveyard_exile(node))
    {
        if raw != serde_json::json!({"categories":["card"], "zones":["graveyard"],"owner_relation":"any",
            "count_parameter":{"coefficient":2,"parameter":"x","schema_version":4,"selection":"up_to"}})
        {
            return Err(LoweringError::native("twice-X exile needs an unrestricted graveyard declaration"));
        }
        let groups = lower_target_groups(ctx, &raw)?;
        let [group] = groups.as_slice() else {
            return Err(LoweringError::native("twice-X exile needs one graveyard declaration"));
        };
        let TargetRequirement::Object { predicate } = &group.requirement else {
            return Err(LoweringError::native("twice-X exile needs the public graveyard object domain"));
        };
        let mut group = group.clone();
        group.requirement = TargetRequirement::AnyGraveyard {
            predicate: predicate.clone(), maximum_mana_value: None,
        };
        (vec![], vec![group])
    } else if ctx.schema_version >= 6
        && raw.get("same_owner").and_then(Value::as_bool) == Some(true)
        && matches!(effects.as_slice(), [node]
            if node.get("op").and_then(Value::as_str) == Some("exile_public_graveyard_targets"))
    {
        let groups = lower_target_groups(ctx, &raw)?;
        same_owner_graveyard_exile_slots(ctx, &effects[0], &[], &groups)?;
        (vec![], groups)
    } else if ctx.schema_version >= 6 && matches!(effects.as_slice(), [node]
        if node.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
            && node.get("cards").and_then(Value::as_str) == Some("$targets")
            && node.get("maximum_targets").and_then(Value::as_u64) == Some(2)
            && node.get("counter").and_then(Value::as_str) == Some("+1/+1"))
    {
        let groups = lower_target_groups(ctx, &raw)?;
        match groups.as_slice() {
            [group] if matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range {
                    minimum: 0, maximum: 2,
                })
                && effects[0].get("amount").and_then(Value::as_u64) == Some(1) => (vec![], groups),
            [group] if group.count == (TargetCount::Range { minimum: 1, maximum: 2 })
                && effects[0].get("amount") == Some(&serde_json::json!({
                    "kind": "split_two_counter_target_amount", "schema_version": 1
                })) => (vec![], groups),
            [group] if matches!(group.count, TargetCount::Fixed(_)) => {
                (lower_targets(ctx, &raw)?, vec![])
            }
            _ => return Err(LoweringError::native("unsupported modal counter distribution")),
        }
    } else {
        (lower_targets(ctx, &raw)?, vec![])
    };

    Ok(ModeBranch {
        mode_id: (ordinal - 1) as u16,
        targets,
        target_groups,
        effects: effects.clone(),
    })
}

/// Lower a bounded modal schema supporting `min_modes`/`max_modes`/`mode_count >= 1`
/// and optional `allow_repeat_modes` (schema v6+).
pub fn lower_mode_schema(ctx: &LoweringContext<'_>, schema: &Value) -> LoweringResult<ModeSchema> {
    let map = schema.as_object().ok_or_else(|| {
        LoweringError::native("native mode entry requires one declared mode from a bounded domain")
    })?;
    if ctx.schema_version < 4 || !map.contains_key("mode_count") || !map.contains_key("modes") {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }
    reject_unknown_keys(
        map,
        &[
            "mode_count",
            "modes",
            "min_modes",
            "max_modes",
            "allow_repeat_modes",
            "cast_mode_limit",
            "distinct_trigger_modes_this_turn_version",
            "optional_saga_death_modes_version",
        ],
        "native mode entry requires one declared mode from a bounded domain",
    )?;

    let distinct_trigger_modes_this_turn =
        match map.get("distinct_trigger_modes_this_turn_version") {
            None => false,
            Some(value) => {
                if ctx.schema_version < 6 {
                    return Err(LoweringError::native(
                        "distinct_trigger_modes_this_turn_version requires schema version 6+",
                    ));
                }
                let version = exact_u32(
                    value,
                    "modes.distinct_trigger_modes_this_turn_version",
                )?;
                if !(1..=4).contains(&version) {
                    return Err(LoweringError::native(
                        "unsupported distinct_trigger_modes_this_turn_version",
                    ));
                }
                true
            }
        };

    let optional_saga_death_modes = match map.get("optional_saga_death_modes_version") {
        None => false,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "optional_saga_death_modes_version requires schema version 6+",
                ));
            }
            let version = exact_u32(value, "modes.optional_saga_death_modes_version")?;
            if version != 1 {
                return Err(LoweringError::native(
                    "unsupported optional_saga_death_modes_version",
                ));
            }
            true
        }
    };

    let cast_mode_limit = match map.get("cast_mode_limit") {
        None => None,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "cast_mode_limit requires schema version 6+",
                ));
            }
            let limit_map = value
                .as_object()
                .ok_or_else(|| LoweringError::native("cast_mode_limit must be an object"))?;
            reject_unknown_keys(
                limit_map,
                &["condition", "schema_version"],
                "cast_mode_limit contains unknown fields",
            )?;
            let condition_raw = limit_map
                .get("condition")
                .ok_or_else(|| LoweringError::native("cast_mode_limit requires condition"))?;
            let condition_str = exact_str(condition_raw, "modes.cast_mode_limit.condition")?;
            let version_raw = limit_map.get("schema_version").ok_or_else(|| {
                LoweringError::native("cast_mode_limit requires schema_version")
            })?;
            let version = exact_u32(version_raw, "modes.cast_mode_limit.schema_version")?;
            let condition = match (condition_str, version) {
                ("controls_commander", 1) => CastModeLimitCondition::ControlsCommander,
                ("controls_wizard", 2) => CastModeLimitCondition::ControlsWizard,
                _ => {
                    return Err(LoweringError::native(
                        "unsupported cast_mode_limit condition or schema_version",
                    ));
                }
            };
            Some(CastModeLimitSpec { condition })
        }
    };

    let legacy_repeatable_three = ctx.schema_version >= 6
        && map.get("allow_repeat_modes").is_none()
        && map.get("mode_count").and_then(Value::as_u64) == Some(1)
        && map.get("min_modes").and_then(Value::as_u64) == Some(1)
        && map.get("max_modes").and_then(Value::as_u64) == Some(3)
        && ctx.current_ability.is_some_and(|ability|
            ability.has_capability("casting.modal.fixed_repeatable_choices"));
    if legacy_repeatable_three && !ctx.current_ability.is_some_and(|ability| {
        ability.event == "resolve" && ability.active_zone == "stack"
            && !ctx.record.is_multiface()
            && ability.source_line().and_then(|line| line.checked_sub(1))
                .and_then(|line| ctx.record.oracle_text.lines().nth(line as usize))
                == Some("Choose three. You may choose the same mode more than once.")
    }) {
        return Err(LoweringError::native("repeatable-three modes lack the exact printed choice clause"));
    }
    let printed_repeatable_three = legacy_repeatable_three;
    let allow_repeat_modes = match map.get("allow_repeat_modes") {
        None => false,
        Some(value) => {
            if ctx.schema_version < 6 {
                return Err(LoweringError::native(
                    "allow_repeat_modes requires schema version 6+",
                ));
            }
            exact_bool(value, "modes.allow_repeat_modes")?
        }
    };

    let allow_repeat_modes = allow_repeat_modes || printed_repeatable_three;
    let count = if printed_repeatable_three {
        3
    } else {
        exact_u32(&map["mode_count"], "modes.mode_count")?
    };
    let min_modes = if printed_repeatable_three { 3 } else {
        match map.get("min_modes") {
            Some(value) => exact_u32(value, "modes.min_modes")?,
            None => count,
        }
    };
    let max_modes = match map.get("max_modes") {
        Some(value) => exact_u32(value, "modes.max_modes")?,
        None => count,
    };

    let modes = map["modes"]
        .as_object()
        .ok_or_else(|| LoweringError::native("native mode entry requires a modes mapping"))?;
    let total = modes.len() as u32;
    let upper_limit = if allow_repeat_modes {
        MAX_MODES_LIMIT
    } else {
        total
    };
    let optional_zero_min_allowed = ctx.schema_version >= 6 && !allow_repeat_modes;
    if !(2..=MAX_MODES_LIMIT).contains(&total)
        || (min_modes == 0 && !optional_zero_min_allowed)
        || max_modes < 1
        || max_modes > upper_limit
        || min_modes > max_modes
        || count < min_modes
        || count > max_modes
        || ((count != 1 || min_modes != max_modes) && ctx.schema_version < 6)
    {
        return Err(LoweringError::native(
            "native mode entry requires one declared mode from a bounded domain",
        ));
    }
    if distinct_trigger_modes_this_turn
        && (allow_repeat_modes
            || optional_saga_death_modes
            || cast_mode_limit.is_some()
            || count != 1
            || min_modes != 1
            || max_modes != 1)
    {
        return Err(LoweringError::native(
            "distinct_trigger_modes_this_turn_version requires non-repeating bounds mode_count=1, min_modes=1, max_modes=1",
        ));
    }
    if optional_saga_death_modes
        && (allow_repeat_modes
            || cast_mode_limit.is_some()
            || count != 0
            || min_modes != 0
            || max_modes != 1)
    {
        return Err(LoweringError::native(
            "optional_saga_death_modes_version requires non-repeating bounds mode_count=0, min_modes=0, max_modes=1",
        ));
    }
    if cast_mode_limit.is_some()
        && (allow_repeat_modes || count != 1 || min_modes != 1 || max_modes != 2)
    {
        return Err(LoweringError::native(
            "cast_mode_limit requires non-repeating bounds mode_count=1, min_modes=1, max_modes=2",
        ));
    }

    for ordinal in 1..=total {
        let key = format!("mode_{ordinal}");
        if !modes.contains_key(&key) {
            return Err(LoweringError::native(
                "native mode declaration lost its exact source order",
            ));
        }
    }

    let mut branches = Vec::with_capacity(modes.len());
    for ordinal in 1..=total {
        let key = format!("mode_{ordinal}");
        branches.push(lower_mode_entry(ctx, ordinal, &modes[&key])?);
    }

    let entwine_with_one_targeted_mode = ctx.schema_version >= 6
        && count == 1 && min_modes == 1 && max_modes == 2 && !allow_repeat_modes
        && branches.len() == 2
        && branches.iter().all(|branch| branch.targets.is_empty())
        && branches.iter().filter(|branch| !branch.target_groups.is_empty()).count() == 1
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.has_capability("casting.additional_cost.entwine_fixed_modes")
                && ability.cost_schema.as_ref().and_then(|cost| cost.pointer("/entwine/mode_ids"))
                    == Some(&serde_json::json!(["mode_1","mode_2"]))
        });
    let commander_relic_mode = ctx.schema_version >= 6
        && cast_mode_limit.as_ref().is_some_and(|limit| limit.condition == CastModeLimitCondition::ControlsCommander)
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack"
                && ability.has_capability("choice.modal.commander_cast_both")
                && ability.has_capability("target.cardinality.mana_announced_x")
        })
        && matches!(branches.as_slice(), [sweep, relics]
            if sweep.targets.is_empty() && sweep.target_groups.is_empty()
                && matches!(sweep.effects.as_slice(), [node] if commander_relic_sweep(node))
                && relics.targets.is_empty() && matches!(relics.target_groups.as_slice(), [group]
                    if *group == TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Artifact, CardType::Enchantment], ..Default::default() },
                    }, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:true }))
                && matches!(relics.effects.as_slice(), [node] if
                    super::instructions::zone_moves::destruction_removal_sac::is_paid_modal_relic_destruction(node)));
    if branches.iter().any(|branch| !branch.target_groups.is_empty())
        && !entwine_with_one_targeted_mode && !commander_relic_mode
        && (min_modes != 1 || max_modes != 1 || allow_repeat_modes)
    {
        return Err(LoweringError::native("ranged counter modes require exactly one selected mode"));
    }
    Ok(ModeSchema {
        mode_count: count as u16,
        min_modes: min_modes as u16,
        // The producer's upper bound includes the paid Entwine alternative.
        // The runtime derives that bound from the paid cost receipt.
        max_modes: if entwine_with_one_targeted_mode { 1 } else { max_modes as u16 },
        allow_repeat_modes,
        distinct_trigger_modes_this_turn,
        cast_mode_limit,
        branches,
    })
}

/// Lower a bounded modal schema into ordered `ModeBranch` entries.
pub fn lower_mode_branches(
    ctx: &LoweringContext<'_>,
    schema: &Value,
) -> LoweringResult<Vec<ModeBranch>> {
    Ok(lower_mode_schema(ctx, schema)?.branches)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_ctx() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "00000000-0000-4000-8000-000000000001".into(),
            name: "Test Card".into(),
            layout: "normal".into(),
            type_line: "Sorcery".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "00000000-0000-4000-8000-000000000001".into(),
            ..CardProgram::default()
        };
        (record, program)
    }

    fn with_ctx<T>(version: u16, f: impl FnOnce(&LoweringContext<'_>) -> T) -> T {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, version);
        f(&ctx)
    }

    #[test]
    fn legacy_modal_schema_requires_printed_three_and_repeated_modes() {
        use crate::lowering::input::AbilityIR;
        let (mut record, program) = test_ctx();
        record.oracle_text = "Choose three. You may choose the same mode more than once.
• Draw a card.
• Gain 1 life.
• Scry 1.".into();
        let mode = |effect| json!({"effects":[effect],"groups":[],"mechanics":["fixed"]});
        let schema = json!({"mode_count":1,"min_modes":1,"max_modes":3,"modes":{
            "mode_1":mode(json!({"op":"draw","count":1,"player":"$controller","private":true})),
            "mode_2":mode(json!({"op":"life","delta":1,"player":"$controller"})),
            "mode_3":mode(json!({"op":"scry","count":1,"player":"$controller"}))
        }});
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            provenance: json!({"source_span":{"line":1}}),
            capability_dependencies: vec!["casting.modal.fixed_repeatable_choices".into()],
            ..Default::default()
        };
        let check = |ability| {
            let mut context = LoweringContext::new(&record, &program, 6);
            context.current_ability = Some(ability);
            lower_mode_schema(&context, &schema)
        };
        let result = check(&ability).unwrap();
        assert!(result.allow_repeat_modes);
        assert_eq!((result.mode_count, result.min_modes, result.max_modes), (3,3,3));
        let mut wrong_line = ability.clone();
        wrong_line.provenance["source_span"]["line"] = json!(2);
        assert!(check(&wrong_line).is_err());
    }

    #[test]
    fn legacy_paid_redirection_uses_any_target_only_when_proven_by_the_printed_clause() {
        use crate::lowering::input::AbilityIR;
        let schema = json!({
            "zones":["player","battlefield"],"categories":["player","permanent"],
            "predicate":"player_or_creature_or_planeswalker","count":1
        });
        let clause = "The next 1 damage that would be dealt to this creature this turn is dealt to any target instead.";
        let oracle = format!("{{1}}{{W}}: {clause}");
        let (mut record, program) = test_ctx();
        record.oracle_text = oracle.clone();
        let mut ability = AbilityIR {
            event: "activate".into(), active_zone: "battlefield".into(),
            target_schema: Some(schema.clone()),
            capability_dependencies: vec!["damage.redirection.next_point_paid".into()],
            effects: vec![json!({"op":"create_damage_redirection","source":"$source","subject":"$source",
                "destination":"$target.0","maximum_damage":1})],
            handlers: vec![json!({"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,
                "ability":{"line_index":0,"oracle_line":oracle,"effect_text":clause,
                "cost_text":"{1}{W}","target_schema":schema}})],
            ..Default::default()
        };
        let check = |record: &CardRecord, ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_targets(&ctx, &schema).unwrap()
        };
        assert_eq!(check(&record, &ability), [TargetRequirement::AnyTarget]);
        record.oracle_text = record.oracle_text.replace("any target", "target creature or player");
        assert!(matches!(check(&record, &ability).as_slice(), [TargetRequirement::DamageableOrPlayer { predicate }]
            if !predicate.types_any.contains(&CardType::Battle)));
        record.oracle_text = oracle;
        ability.handlers[0]["ability"]["line_index"] = json!(1);
        assert_ne!(check(&record, &ability), [TargetRequirement::AnyTarget]);
    }

    #[test]
    fn lowers_all_player_relations_and_hand_inspection_schema() {
        with_ctx(6, |ctx| {
            let cases = [
                ("any", TargetRequirement::Player),
                ("opponent", TargetRequirement::OpponentPlayer),
                ("opponents", TargetRequirement::OpponentPlayer),
                ("target_opponent", TargetRequirement::OpponentPlayer),
                ("each_opponent", TargetRequirement::OpponentPlayer),
            ];
            for (relation, expected) in cases {
                let schema = json!({
                    "zones": ["player"],
                    "categories": ["player"],
                    "player_relation": relation,
                    "count": 1,
                });
                let lowered = lower_targets(ctx, &schema).expect("player relation should lower");
                assert_eq!(lowered, vec![expected]);
            }
            // `you` must fail closed until a runtime variant restricts targets to `actor`.
            let you_schema = json!({
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "you",
                "count": 1,
            });
            assert!(lower_targets(ctx, &you_schema).is_err());
        });
    }

    #[test]
    fn lowers_announced_damage_allocation_v1_and_v2() {
        with_ctx(6, |ctx| {
            let v1 = json!({
                "groups": [{
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "predicate": "damageable",
                    "min": 1,
                    "max": 2
                }],
                "damage_allocation": {
                    "schema_version": 1,
                    "total": 3
                }
            });
            let groups = lower_target_groups(ctx, &v1).expect("allocation v1");
            assert_eq!(groups.len(), 1);
            assert_eq!(groups[0].requirement, TargetRequirement::AnyTarget);
            assert_eq!(
                groups[0].count,
                TargetCount::Range {
                    minimum: 1,
                    maximum: 2,
                }
            );
            assert_eq!(
                groups[0].division_spec,
                Some(TargetDivision::fixed_damage(3))
            );

            let v2 = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 0,
                    "max": 0
                }],
                "damage_allocation": {
                    "quantity": null,
                    "increment": 0,
                    "double_from": 6
                }
            });
            let groups = lower_target_groups(ctx, &v2).expect("allocation v2");
            assert_eq!(groups[0].count, TargetCount::AnyNumber { minimum: 0 });
            assert_eq!(
                groups[0].division_spec,
                Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::AnnouncedX {
                        increment: 0,
                        double_from: Some(6),
                    },
                    min_per_target: 1,
                })
            );

            let v2_envelope = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 0,
                    "max": 0
                }],
                "damage_allocation": {
                    "schema_version": 2,
                    "amount": {
                        "kind": "x",
                        "increment": 1,
                        "double_from": null
                    }
                }
            });
            let env_groups =
                lower_target_groups(ctx, &v2_envelope).expect("allocation v2 envelope");
            assert_eq!(
                env_groups[0].division_spec,
                Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::AnnouncedX {
                        increment: 1,
                        double_from: None,
                    },
                    min_per_target: 1,
                })
            );

            let bad_qty = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 2
                }],
                "damage_allocation": {
                    "quantity": { "kind": "unsupported" },
                    "increment": 0,
                    "double_from": null
                }
            });
            assert!(lower_target_groups(ctx, &bad_qty).is_err());
        });
    }

    #[test]
    fn lowers_fixed_target_role_damage_with_distinct_group_ids() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "groups": [
                    {
                        "id": "damage_role_0",
                        "zones": ["player", "battlefield"],
                        "categories": ["player", "permanent"],
                        "predicate": "damageable",
                        "count": 1
                    },
                    {
                        "id": "damage_role_1",
                        "zones": ["player", "battlefield"],
                        "categories": ["player", "permanent"],
                        "predicate": "damageable",
                        "min": 0,
                        "max": 1,
                        "different_from_groups": ["damage_role_0"]
                    }
                ]
            });
            let groups = lower_target_groups(ctx, &schema).expect("fixed role damage");
            assert_eq!(groups.len(), 2);
            assert_eq!(groups[0].id, TargetGroupId(0));
            assert_eq!(groups[1].id, TargetGroupId(1));
            assert_eq!(groups[1].different_from_groups, vec![TargetGroupId(0)]);
            assert_eq!(
                groups[1].count,
                TargetCount::Range {
                    minimum: 0,
                    maximum: 1,
                }
            );
        });
    }

    #[test]
    fn lowers_multi_target_up_to_count_parameter_and_spell_roles() {
        with_ctx(6, |ctx| {
            let up_to_two = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "you",
                "up_to": 2
            });
            assert_eq!(
                lower_targets(ctx, &up_to_two).expect("shared target set"),
                vec![TargetRequirement::Object {
                    predicate: battlefield_predicate(
                        ControllerRelation::ContextController,
                        Vec::new(),
                        vec![CardType::Creature],
                        Vec::new(),
                    ),
                }]
            );
            let group = lower_target_group(ctx, &up_to_two).expect("up_to group");
            assert_eq!(group.count, TargetCount::up_to(2));

            let x_targets = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "count_parameter": {
                    "schema_version": 1,
                    "parameter": "x",
                    "selection": "up_to"
                }
            });
            let x_group = lower_target_group(ctx, &x_targets).expect("count_parameter x");
            assert_eq!(
                x_group.count,
                TargetCount::AnnouncedX {
                    minimum: 0,
                    coefficient: 1,
                    up_to: true,
                }
            );

            let stack_any = json!({
                "zones": ["stack"],
                "categories": ["spell", "ability"],
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &stack_any).expect("spell or ability"),
                vec![TargetRequirement::StackSpellOrAbility {
                    exclude_self: true,
                    predicate: None,
                }]
            );

            let planeswalker = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["planeswalker"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &planeswalker).expect("planeswalker"),
                vec![TargetRequirement::Planeswalker]
            );
            assert!(is_permanent_target_list(&[TargetRequirement::Battle]));
        });
    }

    #[test]
    fn modal_counters_preserve_the_announced_creature_range() {
        with_ctx(6, |ctx| {
            // Counter branches captured from Unbounded Potential and Abzan Charm.
            let mut schema = json!({
                "mode_count": 1,
                "modes": {
                    "mode_1": {
                        "effects": [
                            {
                                "amount": 1,
                                "cards": "$targets",
                                "counter": "+1/+1",
                                "maximum_targets": 2,
                                "op": "place_counters_on_targets",
                                "source": "$source"
                            }
                        ],
                        "groups": [
                            {
                                "categories": [
                                    "permanent"
                                ],
                                "id": "mode_1_target_1",
                                "types_any": [
                                    "creature"
                                ],
                                "up_to": 2,
                                "zones": [
                                    "battlefield"
                                ]
                            }
                        ],
                        "mechanics": [
                            "cr-122-counters",
                            "cr-115-targets"
                        ]
                    },
                    "mode_2": {
                        "categories": [
                            "permanent"
                        ],
                        "effects": [
                            {
                                "amount": {
                                    "kind": "split_two_counter_target_amount",
                                    "schema_version": 1
                                },
                                "cards": "$targets",
                                "counter": "+1/+1",
                                "maximum_targets": 2,
                                "op": "place_counters_on_targets",
                                "schema_version": 2,
                                "source": "$source"
                            }
                        ],
                        "max": 2,
                        "mechanics": [
                            "cr-122-counters",
                            "cr-115-targets",
                            "quantified-counter-target-set"
                        ],
                        "min": 1,
                        "types_any": [
                            "creature"
                        ],
                        "zones": [
                            "battlefield"
                        ]
                    }
                }
            });
            let modes = lower_mode_schema(ctx, &schema).unwrap();
            assert!(modes.branches.iter().all(|branch| branch.targets.is_empty()));
            assert_eq!(
                modes.branches[0].target_groups,
                vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2))]
            );
            assert_eq!(
                modes.branches[1].target_groups,
                vec![TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
                    TargetCount::Range { minimum: 1, maximum: 2 })]
            );
            let mut wrong_fixed_amount = schema.clone();
            wrong_fixed_amount["modes"]["mode_1"]["effects"][0]["amount"] = json!(2);
            assert!(lower_mode_schema(ctx, &wrong_fixed_amount).is_err());
            schema["modes"]["mode_2"]["min"] = json!(0);
            assert!(lower_mode_schema(ctx, &schema).is_err());
        });
    }

    #[test]
    fn modal_creature_modifier_keeps_zero_and_one_target_minima() {
        with_ctx(6, |ctx| {
            for (fields, minimum) in [
                (json!({"up_to":2}),0),
                (json!({"min":1,"max":2}),1),
            ] {
                let mut second=json!({
                    "categories":["permanent"],"types_any":["creature"],"zones":["battlefield"],
                    "mechanics":["cr-115-targets","cr-611-continuous-effects"],
                    "effects":[{"op":"apply_source_characteristics_until_end_of_turn","cards":"$targets",
                        "maximum_targets":2,"power":2,"toughness":0,"keywords":[],"schema_version":6}],
                });
                second.as_object_mut().unwrap().extend(fields.as_object().unwrap().clone());
                let schema=json!({"mode_count":1,"modes":{
                    "mode_1":{"groups":[],"effects":[{"op":"draw","count":1,"player":"$controller","private":true}],
                        "mechanics":["draw"]},
                    "mode_2":second,
                }});
                let modes=lower_mode_schema(ctx,&schema).unwrap();
                let branch=&modes.branches[1];
                assert!(branch.targets.is_empty());
                assert!(matches!(branch.target_groups.as_slice(),[group]
                    if group.count==(TargetCount::Range { minimum,maximum:2 })));
            }
        });
    }

    #[test]
    fn lowers_repeat_modes_and_rejects_exceeding_total_without_flag() {
        with_ctx(6, |ctx| {
            let mode_body = json!({
                "effects": [{"op": "draw", "count": 1}],
                "mechanics": ["cr-121-drawing"]
            });
            let repeat_schema = json!({
                "mode_count": 3,
                "min_modes": 3,
                "max_modes": 3,
                "allow_repeat_modes": true,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            let lowered = lower_mode_schema(ctx, &repeat_schema).expect("repeat modes");
            assert!(lowered.allow_repeat_modes);
            assert_eq!(lowered.mode_count, 3);
            assert_eq!(lowered.branches.len(), 2);

            let invalid_no_repeat = json!({
                "mode_count": 3,
                "min_modes": 1,
                "max_modes": 3,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            assert!(lower_mode_schema(ctx, &invalid_no_repeat).is_err());

            // Black Market Connections (1..=3 of 3) and Flash Thompson (1..=2 of 2).
            let bmc_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 3,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body,
                    "mode_3": mode_body
                }
            });
            let bmc = lower_mode_schema(ctx, &bmc_schema).expect("bmc schema");
            assert_eq!((bmc.min_modes, bmc.max_modes, bmc.allow_repeat_modes), (1, 3, false));

            let flash_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            let flash = lower_mode_schema(ctx, &flash_schema).expect("flash schema");
            assert_eq!((flash.min_modes, flash.max_modes, flash.allow_repeat_modes), (1, 2, false));
        });
        with_ctx(5, |ctx| {
            let mode_body = json!({
                "effects": [{"op": "draw", "count": 1}],
                "mechanics": ["cr-121-drawing"]
            });
            let var_schema = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "modes": {
                    "mode_1": mode_body,
                    "mode_2": mode_body
                }
            });
            assert!(lower_mode_schema(ctx, &var_schema).is_err());
        });
    }

    #[test]
    fn historical_player_targets_and_active_opponents_keep_their_qualifiers() {
        let mut raw = json!({"categories":["player"],"count":1,"player_relation":"any",
            "zones":["player"],"player_history":{"kind":"lost_life_this_turn"}});
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_targets(ctx,&raw).unwrap(), vec![TargetRequirement::PlayerLostLifeThisTurn]);
            raw["player_history"]["kind"] = json!("damaged_by_source_this_turn");
            assert_eq!(lower_targets(ctx,&raw).unwrap(), vec![TargetRequirement::PlayerDamagedBySourceThisTurn]);
            raw["player_history"]["extra"] = json!(false);
            assert!(lower_targets(ctx, &raw).is_err());
            let opponent = json!({"categories":["player"],"count":1,"player_relation":"opponent",
                "controller_relation":"active_player","zones":["player"]});
            assert_eq!(lower_targets(ctx, &opponent).unwrap(), vec![TargetRequirement::ActiveOpponent]);
            let mut attacking = json!({"attacking":true,"card_types":["creature"],"controller":"self",
                "exclude_source":true,"kind":"object","max_targets":1,"min_targets":1,"zone":"battlefield"});
            assert!(matches!(lower_targets(ctx,&attacking).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}] if predicate.exclude_source
                    && predicate.combat_state == Some(CombatStateFilter::Attacking)));
            attacking["max_targets"] = json!(2);
            assert!(lower_targets(ctx,&attacking).is_err());
        });
    }

    #[test]
    fn noncreature_stack_predicates_preserve_the_subject_of_the_filter() {
        let mut domain = json!({
            "categories":["ability"], "count":1, "predicate":"noncreature_ability_source",
            "source_exclusion":true, "zones":["stack"]
        });
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &domain).is_err()));
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackAbility { source_predicate:Some(p), .. }]
                    if p.exclude_source && p.types_none == [CardType::Creature]));
            domain["categories"] = json!(["spell","ability"]);
            assert!(lower_targets(ctx, &domain).is_err());
            domain["predicate"] = json!("ability_or_noncreature_spell");
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { exclude_self:true, predicate:Some(p) }]
                    if p.types_none == [CardType::Creature] && !p.exclude_source));
            domain["predicate"] = json!("stack_item_targets_only_one_permanent_or_player");
            assert!(matches!(lower_targets(ctx, &domain).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { predicate:Some(p), .. }]
                    if p.target_predicate == Some(TargetPredicateFilter::SinglePermanentOrPlayerSubject)));
            domain["other"] = json!(true);
            assert!(lower_targets(ctx, &domain).is_err());
            let mut artifact = json!({"categories":["artifact"],"controller_relation":"you","count":1,
                "owner_relation":"you","source_exclusion":false,"zones":["graveyard"]});
            assert!(matches!(lower_targets(ctx, &artifact).unwrap().as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.target_predicate == Some(TargetPredicateFilter::PhysicalGraveyardArtifact)));
            artifact["owner_relation"] = json!("opponent");
            assert!(lower_targets(ctx, &artifact).is_err());
        });
    }

    #[test]
    fn lowers_object_alternatives_any_graveyard_exile_and_v4_player_any() {
        with_ctx(4, |ctx| {
            let player_any = json!({
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "any",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &player_any).expect("v4 player_relation any"),
                vec![TargetRequirement::Player]
            );
        });

        with_ctx(6, |ctx| {
            let alternatives = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "characteristic_forms_any": [
                    { "types_all": ["artifact"] },
                    { "types_all": ["enchantment"], "subtypes_none": ["aura"] }
                ],
                "count": 1
            });
            let lowered = lower_targets(ctx, &alternatives).expect("object alternatives");
            assert!(matches!(
                lowered.as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }] if predicates.len() == 2
            ));

            let any_gy_opp = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "mana_value_max": 3,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &any_gy_opp)
                    .expect("any graveyard opponent")
                    .as_slice(),
                [TargetRequirement::AnyGraveyard {
                    maximum_mana_value: Some(3),
                    ..
                }]
            ));

            let exile_opp = json!({
                "zones": ["exile"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &exile_opp)
                    .expect("exile opponent")
                    .as_slice(),
                [TargetRequirement::Exile { .. }]
            ));

            let mixed_case_groups = json!({
                "groups": [
                    {
                        "id": "roleA",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1
                    },
                    {
                        "id": "roleB",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1,
                        "different_from_groups": ["roleA"]
                    }
                ]
            });
            let groups = lower_target_groups(ctx, &mixed_case_groups).expect("mixed-case ids");
            assert_eq!(groups[1].different_from_groups, vec![TargetGroupId(0)]);
        });
    }

    #[test]
    fn exact_stack_x_requires_excluded_source_and_stack_spell() {
        let mut schema = json!({
            "announced_mana_value_limit":{"comparison":"equal","parameter":"x","schema_version":8,
                "scope":"stack_spell"},
            "categories":["spell"],"count":1,"source_exclusion":true,"zones":["stack"]
        });
        with_ctx(6, |ctx| {
            let domain = lower_targets(ctx, &schema).unwrap();
            assert!(matches!(domain.as_slice(), [TargetRequirement::StackSpell {
                exclude_self: true, predicate: Some(p)
            }] if p.target_predicate == Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX)));
            schema["source_exclusion"] = json!(false);
            assert!(lower_targets(ctx, &schema).is_err());
        });
    }

    #[test]
    fn lowers_stack_spell_controller_relation_and_rejects_invalid_or_combat_state() {
        with_ctx(6, |ctx| {
            let opp_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opponent",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp_spell).expect("opponent stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        ..ObjectPredicate::default()
                    }),
                }]
            );

            let opp_noncreature_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opponent",
                "source_exclusion": true,
                "types_none": ["creature"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp_noncreature_spell)
                    .expect("opponent noncreature stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        types_none: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }),
                }]
            );

            let any_spell = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "any",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &any_spell).expect("any stack spell"),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: None,
                }]
            );

            let invalid_relation = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "teammate",
                "source_exclusion": true,
                "count": 1
            });
            assert!(lower_targets(ctx, &invalid_relation).is_err());

            let combat_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "attacking",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &combat_state).expect("attacking combat_state").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.combat_state == Some(CombatStateFilter::Attacking)
            ));

            let invalid_combat_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "defending",
                "count": 1
            });
            assert!(lower_targets(ctx, &invalid_combat_state).is_err());
        });
    }

    #[test]
    fn lowers_colors_any_power_bound_stack_filters_and_graveyard_qualifiers() {
        with_ctx(6, |ctx| {
            // colors_any on battlefield, graveyard, and stack
            let bf_colors = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colors_any": ["R", "B"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bf_colors).expect("bf colors_any"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        colors_any: vec![ManaColor::Black, ManaColor::Red],
                        ..ObjectPredicate::default()
                    }
                }]
            );

            let gy_colors = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "colors_any": ["B"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_colors).expect("gy colors_any").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.colors_any == vec![ManaColor::Black]
            ));

            // numeric_characteristic power bound on battlefield and graveyard
            let bf_power = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_most",
                    "value": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_power).expect("bf power bound").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.power == Some(np_card_program::artifacts::object_predicate::PowerBound::AtMost(2))
            ));

            let gy_power = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_most",
                    "value": 2
                },
                "up_to": 2
            });
            let gy_power_group = lower_target_group(ctx, &gy_power).expect("gy power bound");
            assert_eq!(gy_power_group.count, TargetCount::up_to(2));
            assert!(matches!(
                gy_power_group.requirement,
                TargetRequirement::OwnGraveyard { predicate, .. }
                    if predicate.power == Some(np_card_program::artifacts::object_predicate::PowerBound::AtMost(2))
            ));

            // stack spell filters: types_any, types_none, mana_value_max, colors_any, subtypes_any, characteristic_forms_any, up_to
            let stack_types = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_any": ["instant", "sorcery"],
                "controller_relation": "you",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_types).expect("stack types_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.controller == ControllerRelation::ContextController
                        && pred.types_any == vec![CardType::Instant, CardType::Sorcery]
            ));

            let stack_nonartifact = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_none": ["artifact"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_nonartifact).expect("stack types_none artifact").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_none == vec![CardType::Artifact]
            ));

            let stack_color_mv = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colors_any": ["R", "G"],
                "mana_value_max": 6,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_color_mv).expect("stack colors_any + mv").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colors_any == vec![ManaColor::Red, ManaColor::Green]
                        && pred.mana_value == Some(ManaValueFilter::AtMost(6))
            ));

            let stack_subtype = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "subtypes_any": ["spirit", "arcane"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_subtype).expect("stack subtypes_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.subtypes_any == vec!["arcane".to_string(), "spirit".to_string()]
            ));

            let stack_cf = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": [], "subtypes_any": ["aura"], "supertypes_any": [] }
                ],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_cf).expect("stack characteristic_forms_any").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.any_of.len() == 2
            ));

            let stack_up_to = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "types_any": ["creature", "planeswalker"],
                "source_exclusion": true,
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_up_to).expect("stack up_to").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_any == vec![CardType::Creature, CardType::Planeswalker]
            ));

            // graveyard qualifiers: subtypes_any, supertypes_any legendary, source_exclusion, characteristic_forms_any
            let gy_subtype = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "subtypes_any": ["zombie"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_subtype).expect("gy subtype + source_excl").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.subtypes_any == vec!["zombie".to_string()]
                        && predicate.exclude_source
            ));

            let gy_legendary = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "supertypes_any": ["legendary"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_legendary).expect("gy legendary").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.legendary == Some(true)
            ));

            let gy_cf = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["artifact", "creature"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": [], "subtypes_any": ["spacecraft"], "supertypes_any": [] }
                ],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_cf).expect("gy characteristic_forms_any").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.any_of.len() == 2
                        && predicate.types_any == vec![CardType::Creature, CardType::Artifact]
            ));

            let stack_or_bf = json!({
                "zones": ["stack", "battlefield"],
                "categories": ["spell", "permanent"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_or_bf).expect("stack or battlefield").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Stack, Zone::Battlefield]
            ));

            // Rejected adjacent cases (must fail closed)
            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "supertypes_any": ["legendary", "snow"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colors_any": ["C"],
                    "count": 1
                }),
                json!({
                    "zones": ["stack"],
                    "categories": ["spell", "ability"],
                    "types_any": ["instant"],
                    "source_exclusion": true,
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack ability targeting with source_exclusion is admitted on schema v6.
            let stack_ability_excl = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_ability_excl).expect("stack ability source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::Any
                    && predicate.exclude_source
            ));
        });
    }

    #[test]
    fn lowers_v6_colors_none_subtypes_none_supertypes_none_and_token() {
        with_ctx(6, |ctx| {
            let bf_colors_none = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colors_none": ["B", "W"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_colors_none).expect("bf colors_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.colors_none == vec![ManaColor::White, ManaColor::Black]
            ));

            let stack_colors_none = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colors_none": ["U"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_colors_none).expect("stack colors_none").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: false, predicate: Some(pred) }]
                    if pred.colors_none == vec![ManaColor::Blue]
            ));

            let bf_subtypes_none = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "subtypes_none": ["human"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_subtypes_none).expect("bf subtypes_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.subtypes_none == vec!["human".to_string()]
            ));

            let stack_subtypes_none = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "subtypes_none": ["arcane"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_subtypes_none).expect("stack subtypes_none").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: false, predicate: Some(pred) }]
                    if pred.subtypes_none == vec!["arcane".to_string()]
            ));

            let bf_nonlegendary = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "supertypes_none": ["legendary", "snow"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_nonlegendary).expect("bf supertypes_none").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.legendary == Some(false)
                        && predicate.supertypes_none == vec!["snow".to_string()]
            ));

            let bf_nontoken = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "token": false,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_nontoken).expect("bf nontoken").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.token == Some(false)
            ));

            let bf_token = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "token": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_token).expect("bf token").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.token == Some(true)
            ));

            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["land"],
                    "supertypes_any": ["basic"],
                    "supertypes_none": ["basic"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "supertypes_any": ["legendary"],
                    "supertypes_none": ["legendary"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "token": false,
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_all_14_combat_state_filters_and_rejects_invalid() {
        let all_cases = [
            ("attacking", CombatStateFilter::Attacking),
            ("blocking", CombatStateFilter::Blocking),
            (
                "attacking_or_blocking",
                CombatStateFilter::AttackingOrBlocking,
            ),
            ("nonattacking", CombatStateFilter::Nonattacking),
            ("attacking_alone", CombatStateFilter::AttackingAlone),
            ("unblocked_attacking", CombatStateFilter::UnblockedAttacking),
            ("blocked_attacking", CombatStateFilter::BlockedAttacking),
            ("blocking_source", CombatStateFilter::BlockingSource),
            ("blocked_by_source", CombatStateFilter::BlockedBySource),
            (
                "blocking_or_blocked_by_source",
                CombatStateFilter::BlockingOrBlockedBySource,
            ),
            ("attacking_actor", CombatStateFilter::AttackingActor),
            (
                "attacking_actor_or_planeswalker",
                CombatStateFilter::AttackingActorOrPlaneswalker,
            ),
            ("blocking_or_tapped", CombatStateFilter::BlockingOrTapped),
            ("attacking_or_tapped", CombatStateFilter::AttackingOrTapped),
        ];
        with_ctx(6, |ctx| {
            for (wire, expected) in all_cases {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "combat_state": wire,
                    "count": 1
                });
                assert!(
                    matches!(
                        lower_targets(ctx, &schema).expect(wire).as_slice(),
                        [TargetRequirement::Object { predicate }]
                            if predicate.combat_state == Some(expected)
                    ),
                    "mismatch for combat_state `{wire}`"
                );
            }

            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "combat_state": "defending",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "combat_state": "attacking",
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "combat_state": "attacking",
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn lowers_player_or_planeswalker_and_opponent_variant_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            let bare = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bare).expect("player_or_planeswalker"),
                vec![TargetRequirement::PlayerOrPlaneswalker]
            );

            let any_rel = json!({
                "zones": ["battlefield", "player"],
                "categories": ["permanent", "player"],
                "predicate": "player_or_planeswalker",
                "player_relation": "any",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &any_rel).expect("player_or_planeswalker any"),
                vec![TargetRequirement::PlayerOrPlaneswalker]
            );

            let opp = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "player_relation": "opponent",
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &opp).expect("opponent player_or_planeswalker"),
                vec![TargetRequirement::OpponentPlayerOrPlaneswalker]
            );

            let up_to = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "up_to": 2
            });
            let group = lower_target_group(ctx, &up_to).expect("up_to player_or_planeswalker");
            assert_eq!(group.count, TargetCount::up_to(2));
            assert_eq!(group.requirement, TargetRequirement::PlayerOrPlaneswalker);

            let rejected = [
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "player_relation": "you",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "player_relation": "each_opponent",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
                json!({
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "controller_relation": "opponent",
                    "predicate": "player_or_planeswalker",
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn lowers_battlefield_state_predicate_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            let tapped_only = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "tapped": true },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &tapped_only).expect("tapped only").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(true) && predicate.state_predicate.is_none()
            ));

            let combined = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "tapped": false,
                    "entered_this_turn": true,
                    "has_any_counter": true,
                    "equipped": true,
                    "enchanted": false,
                    "attacking": null,
                    "blocking": null,
                    "attacking_or_blocking": null,
                    "modified": null,
                    "monstrous": null,
                    "face_down": null,
                    "goaded": null,
                    "counter_absence": null
                },
                "count": 1
            });
            let expected_combined = ObjectStatePredicate {
                equipped: Some(true),
                enchanted: Some(false),
                other_aura: false,
                goaded: None,
                modified: None,
                monstrous: None,
                face_down: None,
                suspended: None,
                entered_this_turn: Some(true),
                has_any_counter: Some(true),
                counter_absence: None,
                counter_minimum: None,
            };
            assert!(matches!(
                lower_targets(ctx, &combined).expect("combined state_predicate").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(false)
                        && predicate.state_predicate.as_ref() == Some(&expected_combined)
            ));

            let min_total = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "entered_this_turn": false,
                    "minimum_total_counter_count": 1
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &min_total).expect("min total counter count 1").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.has_any_counter) == Some(true)
            ));

            let named_counter = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": {
                    "counter_name": "  +1/+1 ",
                    "minimum_counter_count": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &named_counter).expect("named counter minimum").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.counter_minimum.as_ref())
                        == Some(&CounterMinimumFilter {
                            counter_name: "+1/+1".to_string(),
                            minimum: 2,
                        })
            ));

            let wire_counter_min = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["planeswalker"],
                "state_predicate": {
                    "counter_minimum": {
                        "counter_name": "Loyalty",
                        "minimum": 3
                    }
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &wire_counter_min).expect("wire counter_minimum").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.counter_minimum.as_ref())
                        == Some(&CounterMinimumFilter {
                            counter_name: "loyalty".to_string(),
                            minimum: 3,
                        })
            ));

            let rejected = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "state_predicate": { "tapped": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {},
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "entered_this_turn": false },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "goaded": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "minimum_total_counter_count": 2 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "counter_name": "charge" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "minimum_counter_count": 1 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "counter_name": "charge", "minimum_counter_count": 0 },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {
                        "has_any_counter": false,
                        "counter_name": "charge",
                        "minimum_counter_count": 1
                    },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": {
                        "counter_minimum": { "counter_name": "charge", "minimum": 1 },
                        "counter_name": "charge",
                        "minimum_counter_count": 1
                    },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "future_flag": null },
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }
            // state_predicate.attacking: true now lowers to CombatStateFilter::Attacking
            let attacking_state = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "attacking": true },
                "count": 1
            });
            let lowered_attacking = lower_targets(ctx, &attacking_state).unwrap();
            assert!(matches!(
                lowered_attacking.as_slice(),
                [TargetRequirement::Object { predicate: pred }] if pred.combat_state == Some(CombatStateFilter::Attacking)
            ));
        });
        with_ctx(5, |ctx| {
            let v5 = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "state_predicate": { "tapped": true },
                "count": 1
            });
            assert!(lower_targets(ctx, &v5).is_err());
        });
    }

    #[test]
    fn exact_color_and_aura_targets_reject_changed_scope_and_extra_keys() {
        let mut aura = json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
            "types_any":["enchantment"],"subtypes_any":["aura"],
            "aura_attachment":{"attached_type":"creature","attached_controller":"you","schema_version":1}});
        let mut mono = json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
                              "types_any":["creature"],"color_count_equal":1});
        with_ctx(5, |ctx| {
            assert!(lower_targets(ctx, &mono).is_err());
            assert!(lower_targets(ctx, &aura).is_err());
        });
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &aura).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}]
                if predicate.target_predicate == Some(TargetPredicateFilter::AuraOnControlledCreature)));
            aura["aura_attachment"]["other"] = json!(false);
            assert!(lower_targets(ctx, &aura).is_err());
            assert!(matches!(lower_targets(ctx, &mono).unwrap().as_slice(),
                [TargetRequirement::Object {predicate}]
                if predicate.target_predicate == Some(TargetPredicateFilter::Monocolored)));
            mono["color_count_equal"] = json!(2);
            assert!(lower_targets(ctx, &mono).is_err());
            let gy = json!({"categories":["card"],"count":1,"zones":["graveyard"],"owner_relation":"you",
                "types_any":["instant","sorcery"],"color_count_equal":1});
            assert!(matches!(lower_targets(ctx, &gy).unwrap().as_slice(),
                [TargetRequirement::OwnGraveyard {predicate, ..}]
                if predicate.target_predicate == Some(TargetPredicateFilter::Monocolored)));
        });
    }

    #[test]
    fn lowers_w5_v6_target_predicate_fields_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            // keywords_none (flying, horsemanship)
            let no_flying = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "you",
                "types_all": ["creature"],
                "keywords_none": ["flying"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &no_flying).expect("keywords_none flying").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.keywords_none == vec![Keyword::Flying]
            ));

            let no_horsemanship = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "keywords_none": ["horsemanship"],
                "min": 1,
                "max": 2
            });
            assert!(matches!(
                lower_target_group(ctx, &no_horsemanship)
                    .expect("keywords_none horsemanship")
                    .requirement,
                TargetRequirement::Object { predicate }
                    if predicate.keywords_none == vec![Keyword::Horsemanship]
            ));

            // mana_value_min and mana_value on battlefield, graveyard, and stack
            let bf_mv_min = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "mana_value_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_mv_min).expect("bf mana_value_min").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.mana_value == Some(ManaValueFilter::AtLeast(2))
            ));

            let stack_mv_min = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "mana_value_min": 4,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_mv_min).expect("stack mana_value_min").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.mana_value == Some(ManaValueFilter::AtLeast(4))
            ));

            let stack_mv_eq = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "mana_value": 1,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_mv_eq).expect("stack mana_value eq").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.mana_value == Some(ManaValueFilter::Equal(1))
            ));

            let bf_mv_eq = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "mana_value": 1,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_mv_eq).expect("bf mana_value eq").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.mana_value == Some(ManaValueFilter::Equal(1))
            ));

            let gy_mv_min = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "mana_value_min": 3,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_mv_min).expect("gy mana_value_min").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
                    if predicate.mana_value == Some(ManaValueFilter::AtLeast(3))
            ));

            // color_count_min and colorless on battlefield, graveyard, and stack
            let bf_multicolored = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "color_count_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_multicolored).expect("bf color_count_min").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.minimum_color_count == Some(2)
            ));

            let gy_multicolored = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "color_count_min": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_multicolored).expect("gy color_count_min").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.minimum_color_count == Some(2)
            ));

            let bf_colorless = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "colorless": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_colorless).expect("bf colorless").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.colorless == Some(true)
            ));

            let stack_colorless = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "colorless": true,
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_colorless).expect("stack colorless").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colorless == Some(true)
            ));

            // commander and owner="you" on battlefield
            let commander = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "commander": true,
                "owner_relation": "you",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &commander).expect("bf commander owner you").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.commander == Some(true)
                        && predicate.owner == Some(SeatRelation::ContextController)
            ));

            // creature/artifact boolean shorthands and owner alias
            let gy_artifact = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "artifact": true,
                "owner": "you",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_artifact).expect("gy artifact owner you").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_all == vec![CardType::Artifact]
            ));

            let bf_creature_owner = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "creature": true,
                "owner": "you",
                "min": 0,
                "max": 1
            });
            assert!(matches!(
                lower_target_group(ctx, &bf_creature_owner)
                    .expect("bf creature owner you")
                    .requirement,
                TargetRequirement::Object { predicate }
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.owner == Some(SeatRelation::ContextController)
            ));

            // another and exclude_source_incarnation
            let another = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "another": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &another).expect("another").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.exclude_source
            ));

            let excl_inc = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "exclude_source_incarnation": true,
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &excl_inc).expect("exclude_source_incarnation").as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.exclude_source
            ));

            // support_source_context ("permanent" / "spell")
            let support = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "source_exclusion": true,
                "support_source_context": "permanent",
                "up_to": 2
            });
            let support_group = lower_target_group(ctx, &support).expect("support permanent");
            assert_eq!(support_group.count, TargetCount::up_to(2));
            assert!(matches!(
                support_group.requirement,
                TargetRequirement::Object { predicate } if predicate.exclude_source
            ));

            // exact V6 predicate presets
            let nonblue = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "nonblue_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &nonblue).expect("nonblue_spell").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.colors_none == vec![ManaColor::Blue]
            ));

            let blue_instant = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "blue_instant_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &blue_instant).expect("blue_instant_spell").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.types_all == vec![CardType::Instant]
                        && pred.colors_all == vec![ManaColor::Blue]
            ));

            let not_attached = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "creature": true,
                "predicate": "not_source_attachment",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &not_attached).expect("not_source_attachment").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.exclude_attached_object
            ));

            let yojimbo = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "opponent",
                "predicate": "opponent_artifact_enchantment_or_tapped_creature",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &yojimbo).expect("yojimbo").as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if predicates.len() == 3
                        && predicates[0].types_all == vec![CardType::Artifact]
                        && predicates[1].types_all == vec![CardType::Enchantment]
                        && predicates[2].types_all == vec![CardType::Creature]
                        && predicates[2].tapped == Some(true)
            ));

            // redundant count == up_to
            let redundant = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "count": 2,
                "up_to": 2
            });
            assert_eq!(
                lower_target_group(ctx, &redundant)
                    .expect("count == up_to")
                    .count,
                TargetCount::up_to(2)
            );

            // distinct: true on target group
            let distinct_players = json!({
                "groups": [{
                    "id": "target_0",
                    "zones": ["player"],
                    "categories": ["player"],
                    "count": 2,
                    "distinct": true
                }]
            });
            let dp_groups = lower_target_groups(ctx, &distinct_players).expect("distinct players");
            assert_eq!(dp_groups[0].count, TargetCount::Fixed(2));
            assert!(dp_groups[0].globally_distinct);

            // target_counter_allocation envelope
            let counter_alloc = json!({
                "groups": [{
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 3
                }],
                "target_counter_allocation": {
                    "schema_version": 1,
                    "total": 3
                }
            });
            let ca_groups =
                lower_target_groups(ctx, &counter_alloc).expect("target_counter_allocation");
            assert_eq!(
                ca_groups[0].division_spec,
                Some(TargetDivision::fixed_counters(3))
            );

            // group_scope: "mode" inside modal branches
            let modal_group_scope = json!({
                "mode_count": 2,
                "min_modes": 2,
                "max_modes": 2,
                "modes": {
                    "mode_1": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "mode",
                        "groups": [{
                            "id": "target_0",
                            "zones": ["player"],
                            "categories": ["player"],
                            "count": 1
                        }]
                    },
                    "mode_2": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "mode",
                        "groups": []
                    }
                }
            });
            let ms = lower_mode_schema(ctx, &modal_group_scope).expect("group_scope mode");
            assert_eq!(ms.branches.len(), 2);
            assert_eq!(ms.branches[0].targets, vec![TargetRequirement::Player]);
            assert!(ms.branches[1].targets.is_empty());

            // The selection is a spell with an announced creature target, excluding itself.
            let mut targets_creature = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "predicate": "spell_targets_creature_v1",
                "source_exclusion": true,
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &targets_creature).unwrap(),
                vec![TargetRequirement::StackSpell {
                    exclude_self: true,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Stack],
                        target_predicate: Some(TargetPredicateFilter::StackItem(
                            np_card_program::artifacts::object_predicate::StackItemFilter::TargetsCreature,
                        )),
                        ..ObjectPredicate::default()
                    }),
                }]
            );
            targets_creature["categories"] = json!(["spell", "ability"]);

            // Rejections (fail closed)
            let rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_all": ["creature"],
                    "keywords_all": ["flying"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_all": ["creature"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value_min": 2,
                    "mana_value_max": 4,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value": 1,
                    "mana_value_min": 1,
                    "count": 1
                }),
                json!({
                    "zones": ["stack"],
                    "categories": ["spell"],
                    "mana_value": 1,
                    "mana_value_max": 2,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "color_count_min": 0,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "color_count_min": 6,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colorless": true,
                    "color_count_min": 1,
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "commander": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "owner": "you",
                    "owner_relation": "you",
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "creature": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "artifact": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "another": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "exclude_source_incarnation": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "support_source_context": "emblem",
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 1,
                    "up_to": 2
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 0,
                    "up_to": 0
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "predicate": "opponent_artifact_enchantment_or_tapped_creature",
                    "count": 1
                }),
                targets_creature,
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 2,
                    "distinct": false
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            let bad_group_scope = json!({
                "mode_count": 2,
                "min_modes": 2,
                "max_modes": 2,
                "modes": {
                    "mode_1": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "group_scope": "global",
                        "groups": []
                    },
                    "mode_2": {
                        "effects": [{"op": "draw", "count": 1}],
                        "mechanics": ["cr-121-drawing"],
                        "groups": []
                    }
                }
            });
            assert!(lower_mode_schema(ctx, &bad_group_scope).is_err());

            // retain_controller + distinct_controllers in lower_targets reports distinct_controllers error
            let retain_ctrl = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "distinct_controllers": true,
                "retain_controller": true,
                "count_parameter": {
                    "schema_version": 2,
                    "parameter": "any_number",
                    "selection": "up_to"
                }
            });
            let err = lower_targets(ctx, &retain_ctrl)
                .expect_err("distinct_controllers in lower_targets");
            assert!(
                err.to_string().contains("distinct_controllers"),
                "unexpected error: {err}"
            );
        });

        // Schema v5 rejects all new v6 fields
        with_ctx(5, |ctx| {
            let v5_rejected = [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_all": ["creature"],
                    "keywords_none": ["flying"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "mana_value_min": 2,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "colorless": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "commander": true,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 2,
                    "up_to": 2
                }),
            ];
            for bad in v5_rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7_basic_graveyard_types_none_opposing_same_owner_creature_cat_and_bf_gy() {
        with_ctx(6, |ctx| {
            // `basic` supertype in battlefield, graveyard, and characteristic_forms_any
            let nonbasic_land = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["land"],
                "supertypes_none": ["basic"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &nonbasic_land).expect("nonbasic land").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_any == vec![CardType::Land]
                        && predicate.supertypes_none == vec!["basic".to_string()]
            ));

            let basic_gy_land = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["land"],
                "supertypes_any": ["basic"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &basic_gy_land).expect("basic graveyard land").as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_any == vec![CardType::Land]
                        && predicate.supertypes_all == vec!["basic".to_string()]
            ));

            let ray_of_ruin = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "characteristic_forms_any": [
                    { "types_all": ["creature"], "subtypes_any": [], "supertypes_any": [] },
                    { "types_all": ["land"], "subtypes_any": [], "supertypes_any": [], "supertypes_none": ["basic"] },
                    { "types_all": [], "subtypes_any": ["vehicle"], "supertypes_any": [] }
                ],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &ray_of_ruin).expect("ray of ruin").as_slice(),
                [TargetRequirement::ObjectAlternatives { predicates }]
                    if predicates.len() == 3
                        && predicates[1].supertypes_none == vec!["basic".to_string()]
            ));

            // `types_none` in graveyard (v6+)
            let gy_noncreature_nonland = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_none": ["creature", "land"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_noncreature_nonland)
                    .expect("gy noncreature nonland")
                    .as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, .. }]
                    if predicate.types_none == vec![CardType::Land, CardType::Creature]
            ));

            let gy_nonland_perm_mv2 = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
                "types_none": ["land"],
                "mana_value_max": 2,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &gy_nonland_perm_mv2)
                    .expect("gy nonland permanent mv<=2")
                    .as_slice(),
                [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(2) }]
                    if predicate.types_none == vec![CardType::Land]
            ));

            // `opposing_controller` maps to Opponent on battlefield and stack (v6+)
            let opp_ctrl_bf = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "opposing_controller",
                "types_any": ["creature"],
                "types_none": ["artifact"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl_bf).expect("opposing_controller bf").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
                        && predicate.types_none == vec![CardType::Artifact]
            ));

            let opp_ctrl_stack = json!({
                "zones": ["stack"],
                "categories": ["spell"],
                "controller_relation": "opposing_controller",
                "types_any": ["instant", "sorcery"],
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl_stack).expect("opposing_controller stack").as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(pred) }]
                    if pred.controller == ControllerRelation::Opponent
            ));

            // `same_owner: true` when at most 1 graveyard card is targeted (vacuous)
            let advocate = json!({
                "groups": [
                    {
                        "id": "clause_0",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "owner_relation": "opponent",
                        "same_owner": true,
                        "count": 1
                    },
                    {
                        "id": "clause_1",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1
                    }
                ]
            });
            let adv_groups = lower_target_groups(ctx, &advocate).expect("single-card same_owner");
            assert_eq!(adv_groups.len(), 2);
            assert!(matches!(
                &adv_groups[0].requirement,
                TargetRequirement::AnyGraveyard { predicate, .. }
                    if predicate.owner == Some(SeatRelation::Opponent)
            ));

            let single_up_to_same_owner = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "same_owner": true,
                "up_to": 1
            });
            assert!(lower_target_group(ctx, &single_up_to_same_owner).is_ok());

            // `categories: ["creature"]` alias on battlefield (v6+)
            let bf_cat_creature = json!({
                "zones": ["battlefield"],
                "categories": ["creature"],
                "controller_relation": "you",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &bf_cat_creature).expect("battlefield creature category").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.types_all == vec![CardType::Creature]
                        && predicate.exclude_source
            ));

            // Multi-zone `[Battlefield, Graveyard]` object target (v6+)
            let daretti = json!({
                "zones": ["graveyard", "battlefield"],
                "categories": ["card", "permanent"],
                "types_any": ["artifact"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &daretti).expect("graveyard or battlefield artifact").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield, Zone::Graveyard]
                        && predicate.types_any == vec![CardType::Artifact]
            ));

            let taskmaster = json!({
                "zones": ["battlefield", "graveyard"],
                "categories": ["permanent", "card"],
                "types_any": ["creature"],
                "up_to": 1
            });
            let tm_group = lower_target_group(ctx, &taskmaster).expect("bf or gy creature up_to 1");
            assert_eq!(tm_group.count, TargetCount::up_to(1));
            assert!(matches!(
                tm_group.requirement,
                TargetRequirement::Object { predicate }
                    if predicate.zones == vec![Zone::Battlefield, Zone::Graveyard]
                        && predicate.types_any == vec![CardType::Creature]
            ));

            // Fail-closed rejections
            let rejected = [
                // multi-card same_owner must stay rejected
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "up_to": 2
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": true,
                    "count": 1
                }),
                // multi-zone rejects controller/owner/battlefield-only filters and mismatched pairs
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "controller_relation": "you",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "owner_relation": "you",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "combat_state": "attacking",
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["card", "permanent"],
                    "types_any": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "state_predicate": { "tapped": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "token": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "keywords_all": ["flying"],
                    "count": 1
                }),
            ];
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack + battlefield spell/permanent is admitted on v6+.
            let stack_or_bf = json!({
                "zones": ["stack", "battlefield"],
                "categories": ["spell", "permanent"],
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &stack_or_bf).expect("stack or battlefield").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Stack, Zone::Battlefield]
            ));
        });

        // Schema v3 rejects v4+ `supertypes_none: ["basic"]`.
        with_ctx(3, |ctx| {
            let v3_bad = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["land"],
                "supertypes_none": ["basic"],
                "count": 1
            });
            assert!(
                lower_targets(ctx, &v3_bad).is_err(),
                "expected v3 rejection for {v3_bad}"
            );
        });
        // Schema v5 rejects all Wave 7 v6 additions
        with_ctx(5, |ctx| {
            let v5_rejected = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "you",
                    "types_none": ["land"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["creature"],
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "types_any": ["artifact"],
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "count": 1
                }),
            ];
            for bad in v5_rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7o_face_down_attacking_player_targets_and_rejects_unrepresented() {
        with_ctx(6, |ctx| {
            // Kaust, Eyes of the Glade (ability:ab2): battlefield attacking face-down creature you control.
            let kaust = json!({
                "attacking": true,
                "categories": ["permanent"],
                "controller_relation": "you",
                "count": 1,
                "face_down": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &kaust).expect("kaust").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.types_any == vec![CardType::Creature]
                        && predicate.combat_state == Some(CombatStateFilter::Attacking)
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // state_predicate.face_down (true / false) on battlefield.
            for flag in [true, false] {
                let sp_fd = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "state_predicate": { "face_down": flag },
                    "count": 1
                });
                assert!(matches!(
                    lower_targets(ctx, &sp_fd).expect("state_predicate.face_down").as_slice(),
                    [TargetRequirement::Object { predicate }]
                        if predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(flag)
                ));
            }

            // Matching top-level face_down + state_predicate.face_down merges cleanly.
            let merged_fd = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "face_down": true,
                "state_predicate": { "face_down": true, "tapped": true },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &merged_fd).expect("merged face_down").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.tapped == Some(true)
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // Item 3 player target verifications (draw_each_player / place_player_counters callers).
            let gleaming_splendor = json!({
                "groups": [{
                    "categories": ["player"],
                    "count": 2,
                    "distinct": true,
                    "id": "target_0",
                    "zones": ["player"]
                }]
            });
            let gs_groups =
                lower_target_groups(ctx, &gleaming_splendor).expect("gleaming splendor");
            assert_eq!(gs_groups.len(), 1);
            assert_eq!(gs_groups[0].requirement, TargetRequirement::Player);
            assert_eq!(gs_groups[0].count, TargetCount::Fixed(2));
            assert!(gs_groups[0].globally_distinct);

            let jace_any_players = json!({
                "categories": ["player"],
                "count_parameter": {
                    "parameter": "any_number",
                    "schema_version": 2,
                    "selection": "up_to"
                },
                "player_relation": "any",
                "zones": ["player"]
            });
            let jace_group = lower_target_group(ctx, &jace_any_players).expect("jace players");
            assert_eq!(jace_group.requirement, TargetRequirement::Player);
            assert_eq!(jace_group.count, TargetCount::AnyNumber { minimum: 0 });

            let bloodroot_ab2 = json!({
                "categories": ["player"],
                "count": 1,
                "player_relation": "opponent",
                "zones": ["player"]
            });
            assert_eq!(
                lower_targets(ctx, &bloodroot_ab2).expect("bloodroot ab2"),
                vec![TargetRequirement::OpponentPlayer]
            );

            let pistus_strike = json!({
                "categories": ["permanent"],
                "count": 1,
                "keywords_all": ["flying"],
                "types_all": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &pistus_strike).expect("pistus strike").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.keywords_all == vec![Keyword::Flying]
            ));

            // Item 2: distinct_controllers lowers cleanly via lower_target_groups, stays rejected in lower_targets.
            let grasp_of_fate = json!({
                "categories": ["permanent"],
                "controller_relation": "opponent",
                "count_parameter": {
                    "parameter": "any_number",
                    "schema_version": 2,
                    "selection": "up_to"
                },
                "distinct_controllers": true,
                "retain_controller": true,
                "types_none": ["land"],
                "zones": ["battlefield"]
            });
            let gof_group = lower_target_group(ctx, &grasp_of_fate).expect("grasp of fate group");
            assert!(gof_group.distinct_controllers);
            assert_eq!(gof_group.count, TargetCount::AnyNumber { minimum: 0 });
            assert!(lower_targets(ctx, &grasp_of_fate).is_err());

            let run_away_together = json!({
                "categories": ["permanent"],
                "count": 2,
                "distinct_controllers": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            let rat_group = lower_target_group(ctx, &run_away_together).expect("run away together");
            assert!(rat_group.distinct_controllers);
            assert_eq!(rat_group.count, TargetCount::Fixed(2));
            assert!(lower_targets(ctx, &run_away_together).is_err());

            // Ultimate Price's monocolored creature target has an exact native domain.
            let mut monocolored_creature = json!({
                "categories": ["permanent"], "color_count_equal": 1, "count": 1,
                "types_any": ["creature"], "zones": ["battlefield"]
            });
            assert_eq!(
                lower_targets(ctx, &monocolored_creature).unwrap(),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        target_predicate: Some(TargetPredicateFilter::Monocolored),
                        ..ObjectPredicate::default()
                    },
                }]
            );
            monocolored_creature["color_count_equal"] = json!(2);

            let exiled_card = json!({
                "categories": ["card"],
                "count": 1,
                "face_down": false,
                "zones": ["exile"]
            });
            assert_eq!(
                lower_targets(ctx, &exiled_card).unwrap(),
                vec![TargetRequirement::face_up_exiled_card()],
            );
            let mut face_down_exile = exiled_card;
            face_down_exile["face_down"] = json!(true);

            let rejected = [
                face_down_exile,
                // contradictory face_down
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "face_down": true,
                    "state_predicate": { "face_down": false },
                    "count": 1
                }),
                // invalid attacking forms
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "attacking": false,
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "attacking": true,
                    "combat_state": "blocking",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "attacking": true,
                    "count": 1
                }),
                // Malformed target_player_graveyard_cards_v1 without same_owner still fails closed.
                json!({
                    "groups": [
                        { "categories": ["player"], "count": 1, "id": "player", "zones": ["player"] },
                        { "categories": ["card"], "id": "cards", "max": 4, "min": 0, "predicate": "target_player_graveyard_cards_v1", "zones": ["graveyard"] }
                    ],
                    "same_player_groups": [["player", "cards"]]
                }),
                // Item 1 grouped envelopes (no existing TargetGroup field)
                json!({
                    "globally_distinct": true,
                    "groups": [
                        { "categories": ["permanent"], "count": 1, "id": "first", "types_any": ["artifact", "creature"], "zones": ["battlefield"] },
                        { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                    ],
                    "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "unsupported_scope" }
                }),
                json!({
                    "activation_opponent_comparison": "unsupported_comparison",
                    "groups": [{ "categories": ["player"], "count": 1, "id": "opponent", "player_relation": "opponent", "zones": ["player"] }]
                }),
                json!({
                    "globally_distinct": true,
                    "groups": [{ "categories": ["card"], "id": "opponent_graveyard", "max": 1, "min": 0, "owner_relation": "opponent", "token": false, "types_any": ["creature"], "zones": ["graveyard"] }],
                    "opponent_graveyard_target_groups": true
                }),
                json!({
                    "groups": [{ "categories": ["player"], "count": 1, "id": "recipient", "player_relation": "opponent", "zones": ["player"] }],
                    "random_target": true
                }),
                // Item 2 unrepresented fields
                json!({ "categories": ["card"], "owner_relation": "any", "same_owner": true, "up_to": 2, "zones": ["graveyard"] }),
                json!({ "categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["enchantment"], "unique_controlled_rules_name": true, "zones": ["battlefield"] }),
                json!({ "categories": ["permanent"], "count": 1, "types_any": ["artifact", "enchantment"], "up_to": 1, "x_mana_value_max": true, "zones": ["battlefield"] }),
                monocolored_creature,
                // A mixed player/creature/planeswalker target requires exactly one slot.
                json!({ "categories": ["player", "permanent"], "count": 2, "predicate": "player_or_creature_or_planeswalker", "zones": ["player", "battlefield"] }),
            ];
            let player_creature_or_planeswalker = json!({
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_creature_or_planeswalker",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &player_creature_or_planeswalker).unwrap(),
                vec![TargetRequirement::DamageableOrPlayer {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature, CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                }]
            );
            for bad in rejected {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected rejection for {bad}"
                );
            }

            // Stack ability forms widened on schema v6 now lower directly to StackAbility.
            let triggered_you_excl = json!({
                "categories": ["ability"],
                "controller_relation": "you",
                "count": 1,
                "predicate": "triggered_ability",
                "source_exclusion": true,
                "zones": ["stack"]
            });
            assert!(matches!(
                lower_targets(ctx, &triggered_you_excl).expect("triggered ability you + source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Triggered,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::ContextController
                    && predicate.exclude_source
            ));
            let ability_excl = json!({
                "categories": ["ability"],
                "count": 1,
                "source_exclusion": true,
                "zones": ["stack"]
            });
            assert!(matches!(
                lower_targets(ctx, &ability_excl).expect("stack ability source_exclusion").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::Any
                    && predicate.exclude_source
            ));
        });

        // Schema v5 rejects new v6 attacking / face_down filters.
        with_ctx(5, |ctx| {
            for bad in [
                json!({
                    "attacking": true,
                    "categories": ["permanent"],
                    "controller_relation": "you",
                    "count": 1,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
                json!({
                    "categories": ["permanent"],
                    "count": 1,
                    "face_down": true,
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
                json!({
                    "categories": ["permanent"],
                    "count": 1,
                    "state_predicate": { "face_down": true },
                    "types_any": ["creature"],
                    "zones": ["battlefield"]
                }),
            ] {
                assert!(
                    lower_targets(ctx, &bad).is_err(),
                    "expected v5 rejection for {bad}"
                );
            }
        });
    }

    #[test]
    fn lowers_w7m_multi_zone_owner_seat_opposing_controller_and_inferred_categories() {
        with_ctx(6, |ctx| {
            // Eight-and-a-Half-Tails: spell or permanent
            let spell_or_perm = json!({
                "categories": ["spell", "permanent"],
                "count": 1,
                "zones": ["stack", "battlefield"]
            });
            assert_eq!(
                lower_targets(ctx, &spell_or_perm).expect("spell or permanent"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack, Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // battlefield or exile
            let bf_or_exile = json!({
                "categories": ["permanent", "card"],
                "count": 1,
                "zones": ["battlefield", "exile"]
            });
            assert_eq!(
                lower_targets(ctx, &bf_or_exile).expect("battlefield or exile"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield, Zone::Exile],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // stack, battlefield, or graveyard
            let three_zone = json!({
                "categories": ["spell", "permanent", "card"],
                "count": 1,
                "zones": ["stack", "battlefield", "graveyard"]
            });
            assert_eq!(
                lower_targets(ctx, &three_zone).expect("three-zone domain"),
                vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack, Zone::Battlefield, Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                }]
            );

            // Break Open: battlefield schema omitting redundant categories
            let break_open = json!({
                "controller_relation": "opponent",
                "count": 1,
                "face_down": true,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &break_open).expect("inferred battlefield permanent").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.zones == vec![Zone::Battlefield]
                        && predicate.controller == ControllerRelation::Opponent
                        && predicate.types_any == vec![CardType::Creature]
                        && predicate.state_predicate.as_ref().and_then(|s| s.face_down) == Some(true)
            ));

            // Skullsnatcher: owner_seat "$context.target" in graveyard
            let skullsnatcher = json!({
                "categories": ["card"],
                "owner_relation": "any",
                "owner_seat": "$context.target",
                "up_to": 2,
                "zones": ["graveyard"]
            });
            let grp = lower_target_group(ctx, &skullsnatcher).expect("owner_seat target player");
            assert_eq!(grp.count, TargetCount::up_to(2));
            assert!(matches!(
                grp.requirement,
                TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }
                    if predicate.zones == vec![Zone::Graveyard]
                        && predicate.owner == Some(SeatRelation::TargetPlayer)
            ));

            // Reject invalid owner_seat
            let bad_owner_seat = json!({
                "categories": ["card"],
                "owner_relation": "any",
                "owner_seat": "$context.defending_player",
                "count": 1,
                "zones": ["graveyard"]
            });
            assert!(lower_targets(ctx, &bad_owner_seat).is_err());

            // source_exclusion: false is semantically equivalent to omitting source_exclusion
            let src_excl_false = json!({
                "categories": ["permanent"],
                "controller_relation": "you",
                "count": 1,
                "source_exclusion": false,
                "types_any": ["artifact"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &src_excl_false).expect("source_exclusion false").as_slice(),
                [TargetRequirement::Object { predicate }] if !predicate.exclude_source
            ));
        });

        // Schema v4 supports opposing_controller and basic/snow/world supertypes_none
        with_ctx(4, |ctx| {
            let dwarven_miner = json!({
                "categories": ["permanent"],
                "count": 1,
                "supertypes_none": ["basic"],
                "types_any": ["land"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &dwarven_miner).expect("dwarven miner nonbasic land").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.supertypes_none == vec!["basic".to_string()]
                        && predicate.types_any == vec![CardType::Land]
            ));

            let opp_ctrl = json!({
                "categories": ["permanent"],
                "controller_relation": "opposing_controller",
                "count": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            });
            assert!(matches!(
                lower_targets(ctx, &opp_ctrl).expect("opposing_controller on v4").as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
            ));
        });
    }

    #[test]
    fn lowers_w8b_fixed_count_expansion_stack_ability_and_controller_seat() {
        with_ctx(6, |ctx| {
            // 1. Petradon: fixed count: 2 land targets expand to 2 Object requirements
            //    matching linked_exile.rs `batch_departure_scope: "two_target_lands"`.
            let petradon = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["land"],
                "count": 2
            });
            let petradon_targets = lower_targets(ctx, &petradon).expect("petradon two lands");
            assert_eq!(petradon_targets.len(), 2);
            assert!(petradon_targets.iter().all(|t| {
                matches!(
                    t,
                    TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Battlefield]
                            && predicate.types_all == vec![CardType::Land]
                )
            }));

            // 2. StackAbility bare (Trickbind, Tishana's Tidebinder, Defabricate mode 2, Sublime Epiphany mode 2).
            let bare_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &bare_ability).expect("bare stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: None,
                }]
            );

            // StackAbility: activated_ability & triggered_ability.
            let activated = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &activated).expect("activated stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: None,
                }]
            );
            let triggered = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "triggered_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &triggered).expect("triggered stack ability"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Triggered,
                    source_predicate: None,
                }]
            );

            // StackAbility: Abstruse Archaic (colorless_ability_source, you, exclude_source).
            let archaic = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "controller_relation": "you",
                "source_exclusion": true,
                "predicate": "colorless_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &archaic).expect("abstruse archaic").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.controller == ControllerRelation::ContextController
                    && predicate.colorless == Some(true)
                    && predicate.exclude_source
            ));

            // StackAbility: Green Slime (artifact_or_enchantment_ability_source).
            let slime = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "artifact_or_enchantment_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &slime).expect("green slime").as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact, CardType::Enchantment]
            ));

            // StackAbility: unknown predicate fails closed.
            let bad_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "unsupported_ability_predicate",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_ability).is_err());

            // 3. ObjectPredicate::controller_seat bindings on v6 battlefield.
            for (wire, expected) in [
                (
                    "$context.defending_player",
                    ControllerSeatBinding::DefendingPlayer,
                ),
                ("$context.target", ControllerSeatBinding::TargetPlayer),
                ("$context.player", ControllerSeatBinding::ContextPlayer),
            ] {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "controller_relation": "any",
                    "controller_seat": wire,
                    "count": 1
                });
                assert!(matches!(
                    lower_targets(ctx, &schema).expect("controller_seat").as_slice(),
                    [TargetRequirement::Object { predicate }]
                        if predicate.controller == ControllerRelation::Any
                            && predicate.controller_seat == Some(expected)
                ));
            }

            // controller_seat conflicts with non-any controller_relation, non-battlefield zone, or unknown binding.
            let conflict_ctrl = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "opponent",
                "controller_seat": "$context.target",
                "count": 1
            });
            assert!(lower_targets(ctx, &conflict_ctrl).is_err());
            let bad_zone = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "controller_seat": "$context.target",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_zone).is_err());
            let bad_binding = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_seat": "$context.other",
                "count": 1
            });
            assert!(lower_targets(ctx, &bad_binding).is_err());
        });

        // Schema v5 rejects StackAbility and controller_seat.
        with_ctx(5, |ctx| {
            let bare_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "count": 1
            });
            assert!(lower_targets(ctx, &bare_ability).is_err());
            let seat_schema = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_seat": "$context.defending_player",
                "count": 1
            });
            assert!(lower_targets(ctx, &seat_schema).is_err());
        });
    }

    #[test]
    fn lowers_w8j_stack_ability_predicates_and_fails_closed_on_missing_variants() {
        with_ctx(6, |ctx| {
            let activated_or_triggered = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_or_triggered_ability",
                "count": 1
            });
            assert_eq!(
                lower_targets(ctx, &activated_or_triggered).expect("activated_or_triggered"),
                vec![TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: None,
                }]
            );

            let activated_artifact = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &activated_artifact)
                    .expect("activated_artifact_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact]
            ));

            let artifact_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "artifact_ability_source",
                "up_to": 1
            });
            assert!(matches!(
                lower_targets(ctx, &artifact_ability)
                    .expect("artifact_ability_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Artifact]
            ));

            let enchantment_ability = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "enchantment_ability_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &enchantment_ability)
                    .expect("enchantment_ability_source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any == vec![CardType::Enchantment]
            ));

            let broad_activated = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_creature_enchantment_land_source",
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &broad_activated)
                    .expect("broad activated source")
                    .as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Activated,
                    source_predicate: Some(predicate),
                }] if predicate.zones == vec![Zone::Stack]
                    && predicate.types_any
                        == vec![
                            CardType::Land,
                            CardType::Creature,
                            CardType::Artifact,
                            CardType::Enchantment,
                        ]
            ));

            // Divert targets a spell with one announced target.
            let mut single_announced_spell = json!({
                "zones": ["stack"], "categories": ["spell"],
                "predicate": "single_announced_stack_target", "count": 1,
            });
            assert_eq!(
                lower_targets(ctx, &single_announced_spell).unwrap(),
                vec![TargetRequirement::SingleTargetSpell]
            );
            single_announced_spell["categories"] = json!(["spell", "ability"]);

            use np_card_program::artifacts::object_predicate::StackItemFilter;
            assert!(matches!(lower_targets(ctx, &single_announced_spell).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { predicate: Some(p), .. }]
                    if p.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::SingleTarget))));
            let mut consign = json!({
                "zones": ["stack"],
                "categories": ["spell", "ability"],
                "predicate": "triggered_ability_or_colorless_spell",
                "source_exclusion": true,
                "count": 1
            });
            assert!(matches!(lower_targets(ctx, &consign).unwrap().as_slice(),
                [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: Some(p) }]
                    if p.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::ColorlessOrTriggered))));
            consign["categories"] = json!(["spell"]);
            assert!(lower_targets(ctx, &consign).is_err());
            let drown_destroy = json!({
                "zones": ["battlefield"], "categories": ["permanent"],
                "types_any": ["creature"], "count": 1,
                "predicate": "mana_value_at_most_target_controller_graveyard",
            });
            assert!(matches!(lower_targets(ctx, &drown_destroy).unwrap().as_slice(),
                [TargetRequirement::Object { predicate: p }]
                    if p.types_any == [CardType::Creature]
                        && p.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostControllerGraveyard)));

            let mut mixed = json!({
                "zones": ["player", "battlefield"], "categories": ["player", "permanent"],
                "predicate": "damageable", "subtypes_none": ["dragon"], "count": 1
            });
            assert!(matches!(lower_targets(ctx, &mixed).unwrap().as_slice(),
                [TargetRequirement::DamageableOrPlayer { predicate }]
                    if predicate.types_any == [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                        && predicate.subtypes_none == ["dragon"]));
            mixed["predicate"] = json!("player_or_creature_or_planeswalker");
            assert!(lower_targets(ctx, &mixed).is_err());
            mixed.as_object_mut().unwrap().remove("subtypes_none");
            mixed["controller_relation"] = json!("opponent");
            assert!(matches!(lower_targets(ctx, &mixed).unwrap().as_slice(),
                [TargetRequirement::DamageableOrPlayer { predicate }]
                    if predicate.controller == ControllerRelation::Opponent
                        && predicate.types_any == [CardType::Creature, CardType::Planeswalker]));
            // different_legendary_noncommander_ability_source now lowers to StackAbility
            let leg_noncmdr = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "different_legendary_noncommander_ability_source",
                "count": 1
            });
            let lowered_leg = lower_targets(ctx, &leg_noncmdr).unwrap();
            assert!(matches!(
                lowered_leg.as_slice(),
                [TargetRequirement::StackAbility {
                    kind: StackAbilityKind::Any,
                    source_predicate: Some(pred),
                }] if pred.legendary == Some(true) && pred.commander == Some(false)
            ));
        });

        // Schema v5 rejects newly wired stack ability predicates and damage_history.
        with_ctx(5, |ctx| {
            let activated_artifact = json!({
                "zones": ["stack"],
                "categories": ["ability"],
                "predicate": "activated_artifact_source",
                "count": 1
            });
            assert!(lower_targets(ctx, &activated_artifact).is_err());
            let damage_history = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "damage_history": { "kind": "was_dealt_damage" },
                "count": 1
            });
            assert!(lower_targets(ctx, &damage_history).is_err());
        });
    }

    #[test]
    fn lowers_all_damage_history_filters_and_rejects_invalid() {
        with_ctx(6, |ctx| {
            for (wire, expected) in [
                ("was_dealt_damage", DamageHistoryFilter::WasDealtDamage),
                (
                    "dealt_damage_to_actor",
                    DamageHistoryFilter::DealtDamageToActor,
                ),
                ("dealt_damage", DamageHistoryFilter::DealtDamage),
            ] {
                let schema = json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": wire },
                    "count": 1
                });
                assert!(
                    matches!(
                        lower_targets(ctx, &schema).expect("damage_history").as_slice(),
                        [TargetRequirement::Object { predicate }]
                            if predicate.damage_history == Some(expected)
                    ),
                    "mismatch for damage_history `{wire}`"
                );
            }
            for invalid in [
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "unknown_kind" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage", "extra": true },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": "was_dealt_damage",
                    "count": 1
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage" },
                    "count": 1
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "damage_history": { "kind": "was_dealt_damage" },
                    "count": 1
                }),
            ] {
                assert!(lower_targets(ctx, &invalid).is_err(), "expected err for {invalid}");
            }
        });
    }

    #[test]
    fn announced_x_ceiling_preserves_artifact_creature_enchantment_union() {
        let mut raw=json!({"categories":["permanent"],"count":1,"zones":["battlefield"],
            "types_any":["artifact","creature","enchantment"],"announced_mana_value_limit":{
                "schema_version":1,"comparison":"at_most","parameter":"x"
            }});
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx,&raw).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if
                    predicate.types_any.contains(&CardType::Artifact)
                    && predicate.types_any.contains(&CardType::Creature)
                    && predicate.types_any.contains(&CardType::Enchantment)
                    && predicate.types_any.len() == 3
                    && predicate.target_predicate == Some(TargetPredicateFilter::ManaValueAtMostAnnouncedX)));
            raw["types_any"] = json!(["artifact","creature","land"]);
            assert!(lower_targets(ctx,&raw).is_err());
        });
    }

    #[test]
    fn entwine_retains_one_ranged_target_branch_alongside_the_untargeted_branch() {
        use crate::lowering::input::AbilityIR;
        let exact = json!({"mode_count":1,"min_modes":1,"max_modes":2,"modes":{
            "mode_1":{"effects":[{"op":"place_counters_on_targets","cards":"$targets",
                "counter":"+1/+1","maximum_targets":2,"amount":1,"source":"$source"}],
                "groups":[{"id":"mode_1_target_1","categories":["permanent"],
                    "zones":["battlefield"],"types_any":["creature"],"up_to":2}],
                "mechanics":["cr-122-counters","cr-115-targets"]},
            "mode_2":{"effects":[{"op":"proliferate","proliferate_order_version":1}],
                "groups":[],"mechanics":["proliferate"]}
        }});
        let (record,program)=test_ctx();
        let mut ability=AbilityIR {
            event:"resolve".into(), active_zone:"stack".into(), trust_level:"trusted".into(),
            capability_dependencies:vec!["casting.additional_cost.entwine_fixed_modes".into()],
            cost_schema:Some(json!({"entwine":{"schema_version":1,"mode_ids":["mode_1","mode_2"],
                "mana":{"B":0,"C":0,"G":0,"GENERIC":3,"R":0,"U":0,"W":1}}})),
            ..Default::default()
        };
        let lower=|ability:&AbilityIR,payload:&Value| {
            let mut ctx=LoweringContext::new(&record,&program,6);
            ctx.current_ability=Some(ability);
            lower_mode_schema(&ctx,payload)
        };
        let modes=lower(&ability,&exact).unwrap();
        assert_eq!((modes.mode_count,modes.min_modes,modes.max_modes),(1,1,1));
        assert_eq!(modes.branches[0].target_groups[0].count,
            TargetCount::Range { minimum: 0, maximum: 2 });
        let mut oversized = exact.clone();
        oversized["modes"]["mode_1"]["groups"][0]["up_to"] = json!(3);
        assert!(lower(&ability, &oversized).is_err());
        assert!(modes.branches[1].targets.is_empty() && modes.branches[1].target_groups.is_empty());
        let mut missing_mechanics = exact.clone();
        missing_mechanics["modes"]["mode_1"].as_object_mut().unwrap().remove("mechanics");
        assert!(lower(&ability,&missing_mechanics).is_err());
        ability.cost_schema.as_mut().unwrap()["entwine"]["mode_ids"]=json!(["mode_2","mode_1"]);
        assert!(lower(&ability,&exact).is_err());
    }

    #[test]
    fn outside_owners_hand_target_requires_exact_stack_spell_envelope() {
        let mut source = json!({
            "categories":["spell"],"count":1,"zones":["stack"],"source_exclusion":true,
            "predicate":"spell_from_outside_hand",
        });
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx,&source).unwrap().as_slice(),
                [TargetRequirement::StackSpell { exclude_self: true, predicate: Some(predicate) }]
                    if predicate.target_predicate == Some(TargetPredicateFilter::StackItem(
                        StackItemFilter::NotCastFromOwnersHand))));
            source["categories"] = json!(["spell","ability"]);
            assert!(lower_targets(ctx,&source).is_err());
        });
    }

    #[test]
    fn combined_stat_creature_targets_keep_and_or_and_sum_distinct() {
        use np_card_program::artifacts::object_predicate::{PowerBound, ToughnessBound};
        let make = |stat: &str, comparison: &str, value: i32| serde_json::json!({
            "zones":["battlefield"], "categories":["permanent"], "count":1, "types_any":["creature"],
            "numeric_characteristic":{"characteristic":stat,"comparison":comparison,"value":value}
        });
        let mut both = make("power_and_toughness", "equal", 1);
        let mut either = make("power_or_toughness", "at_least", 4);
        let mut sum = make("total_power_and_toughness", "at_most", 5);
        with_ctx(5, |ctx| assert!(lower_targets(ctx, &both).is_err()));
        with_ctx(6, |ctx| {
            assert!(matches!(lower_targets(ctx, &both).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.equal_power_toughness
                    && predicate.power == Some(PowerBound::AtLeast(1))
                    && predicate.toughness == Some(ToughnessBound::AtMost(1))));
            assert!(matches!(lower_targets(ctx, &either).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.any_of.len() == 2
                    && predicate.any_of[0].power == Some(PowerBound::AtLeast(4))
                    && predicate.any_of[1].toughness == Some(ToughnessBound::AtLeast(4))));
            assert!(matches!(lower_targets(ctx, &sum).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.target_predicate ==
                    Some(TargetPredicateFilter::TotalPowerAndToughnessAtMost(5))));
            let at_most = make("power_or_toughness", "at_most", 1);
            assert!(matches!(lower_targets(ctx, &at_most).unwrap().as_slice(),
                [TargetRequirement::Object { predicate }] if predicate.any_of.len() == 2
                    && predicate.any_of[0].power == Some(PowerBound::AtMost(1))
                    && predicate.any_of[1].toughness == Some(ToughnessBound::AtMost(1))));
            both["numeric_characteristic"]["value"] = json!(true);
            either["numeric_characteristic"]["comparison"] = json!("equal");
            sum["numeric_characteristic"]["extra"] = json!(0);
            for invalid in [both, either, sum] {
                assert!(lower_targets(ctx, &invalid).is_err());
            }
        });
    }

    #[test]
    fn lowers_suspended_toughness_and_equal_power_toughness_targets() {
        use np_card_program::artifacts::object_predicate::ToughnessBound;

        with_ctx(6, |ctx| {
            let direct_toughness = json!({
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "toughness": { "at_least": 4 },
                "equal_power_toughness": true,
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &direct_toughness)
                    .expect("direct toughness and equal_power_toughness")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.toughness == Some(ToughnessBound::AtLeast(4))
                        && predicate.equal_power_toughness
            ));

            let numeric_toughness = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "types_any": ["creature"],
                "numeric_characteristic": {
                    "characteristic": "toughness",
                    "comparison": "at_most",
                    "value": 2
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &numeric_toughness)
                    .expect("numeric_characteristic toughness")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.toughness == Some(ToughnessBound::AtMost(2))
                        && predicate.power.is_none()
            ));

            let suspended_target = json!({
                "zones": ["exile"],
                "categories": ["card"],
                "types_any": ["creature"],
                "state_predicate": {
                    "suspended": true
                },
                "count": 1
            });
            assert!(matches!(
                lower_targets(ctx, &suspended_target)
                    .expect("suspended state_predicate")
                    .as_slice(),
                [TargetRequirement::Object { predicate }]
                    if predicate.state_predicate.as_ref().and_then(|s| s.suspended) == Some(true)
            ));
        });
    }

    #[test]
    fn attack_and_cycling_groups_preserve_nonconstant_counts() {
        let mut attack = json!({"categories":["permanent"],"zones":["battlefield"],
            "types_any":["creature"],"attack_limit":{"kind":"opponents_attacked_this_turn","schema_version":1},
            "count_parameter":{"schema_version":2,"parameter":"any_number","selection":"up_to"}});
        let mut cycling = json!({"categories":["card"], "zones":["graveyard"], "owner_relation":"you",
            "max_count":null,"min_count":0,"has_cycling_ability":true,
            "types_any":["artifact","battle","creature","enchantment","land","planeswalker"]});
        with_ctx(5, |ctx| assert!(lower_target_group(ctx,&attack).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_target_group(ctx,&attack).unwrap(), TargetGroup::attack_history_creatures(false));
            assert!(lower_targets(ctx,&attack).is_err());
            attack["controller_relation"] = json!("you");
            assert_eq!(lower_target_group(ctx,&attack).unwrap(), TargetGroup::attack_history_creatures(true));
            attack["attack_limit"]["schema_version"] = json!(2);
            assert!(lower_target_group(ctx,&attack).is_err());
            assert_eq!(lower_target_group(ctx,&cycling).unwrap().count, TargetCount::AnyNumber {minimum:0});
            cycling["owner_relation"] = json!("any");
            assert!(lower_target_group(ctx,&cycling).is_err());
        });
    }

    #[test]
    fn shared_creature_type_is_an_exact_own_graveyard_pair() {
        let mut raw = json!({"categories":["card"],"count":2,"owner_relation":"you",
            "shared_creature_type":true,"types_any":["creature"],"zones":["graveyard"]});
        with_ctx(5, |ctx| assert!(lower_targets(ctx,&raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_targets(ctx,&raw).unwrap(),vec![TargetRequirement::shared_creature_return();2]);
            raw["owner_relation"] = json!("opponent");
            assert!(lower_targets(ctx,&raw).is_err());
        });
    }

    #[test]
    fn graveyard_exile_group_preserves_owner_and_count() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "zones":["graveyard"], "categories":["card"], "owner_relation":"any",
                "same_owner":true, "up_to":3
            });
            let group = lower_target_group(ctx, &schema).unwrap();
            assert_eq!(group, TargetGroup::same_owner_graveyard_cards(3));
            assert!(lower_targets(ctx, &schema).is_err());
        });
    }

    #[test]
    fn modal_graveyard_exile_keeps_the_optional_same_owner_group() {
        with_ctx(6, |base| {
            let ability = crate::lowering::input::AbilityIR {
                event: "resolve".into(),
                active_zone: "stack".into(),
                ..Default::default()
            };
            let ctx = LoweringContext { current_ability: Some(&ability), ..*base };
            let mut branch = json!({
                "categories":["card"],"owner_relation":"any","same_owner":true,"up_to":3,
                "zones":["graveyard"],"mechanics":["exile"],
                "effects":[{"op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":3}]
            });
            let lowered = lower_mode_entry(&ctx, 2, &branch).unwrap();
            assert!(lowered.targets.is_empty());
            assert_eq!(lowered.target_groups, [TargetGroup::same_owner_graveyard_cards(3)]);
            branch["effects"][0]["maximum_targets"] = json!(2);
            assert!(lower_mode_entry(&ctx, 2, &branch).is_err());
        });
    }

    #[test]
    fn mana_value_limits_never_drop_the_announced_x_binding() {
        with_ctx(6, |ctx| {
            for (mut schema, limit) in [
                (
                    json!({"categories":["permanent"],"zones":["battlefield"],
                           "count":1,"types_any":["artifact"],"types_none":["creature"]}),
                    json!({"parameter":"x","comparison":"equal","schema_version":3,
                           "scope":"noncreature_artifact"}),
                ),
                (
                    json!({"categories":["card"],"zones":["graveyard"],
                           "count":1,"owner_relation":"any","types_any":["creature"]}),
                    json!({"parameter":"x","comparison":"equal","schema_version":1,
                           "scope":"public_graveyard_creature"}),
                ),
                (
                    json!({"categories":["permanent"],"zones":["battlefield"],
                           "count":1,"types_any":["creature"]}),
                    json!({"parameter":"x","comparison":"at_most","schema_version":1}),
                ),
            ] {
                schema["announced_mana_value_limit"] = limit;
                schema["announced_mana_value_limit"]["unrecognized"] = json!(true);
                assert!(lower_target_group(ctx, &schema).is_err());
                assert!(lower_targets(ctx, &schema).is_err());
            }
        });
    }

    #[test]
    fn recent_graveyard_creatures_preserve_range_and_reject_false_history() {
        let mut raw = json!({"categories":["card"], "zones":["graveyard"], "owner_relation":"you",
            "token":false, "types_any":["creature"], "up_to":4, "graveyard_from_battlefield_this_turn":true});
        with_ctx(5, |ctx| assert!(lower_target_group(ctx, &raw).is_err()));
        with_ctx(6, |ctx| {
            assert_eq!(lower_target_group(ctx, &raw).unwrap(), TargetGroup::own_recent_graveyard_creatures());
            assert!(lower_targets(ctx, &raw).is_err());
            raw["token"] = json!(true);
            assert!(lower_target_group(ctx, &raw).is_err());
            raw["token"] = json!(false);
            raw["graveyard_from_battlefield_this_turn"] = json!(false);
            assert!(lower_target_group(ctx, &raw).is_err());
        });
    }

    #[test]
    fn validates_same_owner_graveyard_domain_and_fails_closed_without_runtime_carrier() {
        // Same-owner positive: typed validation captures `same_owner: true` on v6
        // single-zone graveyard domains without conflating owner with controller.
        let any_up_to_2 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "any",
            "same_owner": true,
            "up_to": 2
        });
        let domain = validate_object_domain(6, any_up_to_2.as_object().unwrap(), true, true)
            .expect("v6 graveyard same_owner up_to 2 validates");
        assert!(domain.same_owner);
        assert!(!domain.distinct_controllers);
        assert_eq!(domain.count, TargetCount::up_to(2));
        assert!(matches!(
            &domain.requirement,
            TargetRequirement::Object { predicate }
                if predicate.zones == vec![Zone::Graveyard]
                    && predicate.owner.is_none()
                    && predicate.controller == ControllerRelation::Any
        ));

        let opp_fixed_2 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "opponent",
            "same_owner": true,
            "count": 2
        });
        let opp_domain = validate_object_domain(6, opp_fixed_2.as_object().unwrap(), true, true)
            .expect("v6 opponent graveyard same_owner count 2 validates");
        assert!(opp_domain.same_owner);
        assert!(!opp_domain.distinct_controllers);
        assert_eq!(opp_domain.count, TargetCount::Fixed(2));
        assert!(matches!(
            &opp_domain.requirement,
            TargetRequirement::AnyGraveyard { predicate, .. }
                if predicate.zones == vec![Zone::Graveyard]
                    && predicate.owner == Some(SeatRelation::Opponent)
                    && predicate.controller == ControllerRelation::Any
        ));

        let range_0_3 = json!({
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "any",
            "same_owner": true,
            "min": 0,
            "max": 3
        });
        let range_domain = validate_object_domain(6, range_0_3.as_object().unwrap(), true, true)
            .expect("v6 graveyard same_owner range 0..=3 validates");
        assert!(range_domain.same_owner);
        assert_eq!(
            range_domain.count,
            TargetCount::Range {
                minimum: 0,
                maximum: 3
            }
        );

        with_ctx(6, |ctx| {
            // Vacuous single-target `same_owner: true` continues to lower cleanly.
            let single_card = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "same_owner": true,
                "count": 1
            });
            assert!(lower_target_group(ctx, &single_card).is_ok());
            assert!(lower_targets(ctx, &single_card).is_ok());

            let single_up_to = json!({
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "same_owner": true,
                "up_to": 1
            });
            assert!(lower_target_group(ctx, &single_up_to).is_ok());

            // Multi-card `same_owner: true` lowers into `TargetGroup { same_owner: true }`,
            // while flat `lower_targets` still rejects multi-card `same_owner`.
            for multi in [&any_up_to_2, &opp_fixed_2, &range_0_3] {
                let group = lower_target_group(ctx, multi)
                    .expect("multi-card same_owner lowers into TargetGroup::same_owner");
                assert!(
                    group.same_owner,
                    "lowered group must preserve same_owner for {multi}"
                );
                assert!(
                    lower_targets(ctx, multi).is_err(),
                    "flat lower_targets must reject multi-card same_owner: {multi}"
                );
            }

            // Cross-owner / non-graveyard / controller-conflation negatives.
            let invalid_domains = [
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "controller_relation": "you",
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "distinct_controllers": true,
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["exile"],
                    "categories": ["card"],
                    "same_owner": true,
                    "count": 2
                }),
                json!({
                    "zones": ["battlefield", "graveyard"],
                    "categories": ["permanent", "card"],
                    "same_owner": true,
                    "count": 2
                }),
            ];
            for bad in invalid_domains {
                assert!(
                    validate_object_domain(6, bad.as_object().unwrap(), true, true).is_err(),
                    "expected rejection for {bad}"
                );
            }
        });

        // Malformed refusal: non-boolean, false, unknown owner_relation, and pre-v6.
        let malformed = [
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": false,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": "true",
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": 1,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": null,
                    "count": 2
                }),
            ),
            (
                6,
                json!({
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "same_owner": "yes",
                    "count": 1
                }),
            ),
            (
                6,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "teammate",
                    "same_owner": true,
                    "count": 2
                }),
            ),
            (
                5,
                json!({
                    "zones": ["graveyard"],
                    "categories": ["card"],
                    "owner_relation": "any",
                    "same_owner": true,
                    "count": 1
                }),
            ),
        ];
        for (version, bad) in malformed {
            assert!(
                validate_object_domain(version, bad.as_object().unwrap(), true, true).is_err(),
                "expected v{version} refusal for {bad}"
            );
        }
    }

    #[test]
    fn announced_x_limits_check_exact_scope_and_comparison() {
        let schemas = [
            (json!({"categories":["permanent"],"count":1,"types_any":["artifact"],
                    "types_none":["creature"],"zones":["battlefield"],
                    "announced_mana_value_limit":{"comparison":"equal","parameter":"x",
                    "schema_version":3,"scope":"noncreature_artifact"}}),
                TargetPredicateFilter::ManaValueEqualsAnnouncedX),
            (json!({"categories":["card"],"count":1,"types_any":["creature"],
                    "owner_relation":"you","zones":["graveyard"],
                    "announced_mana_value_limit":{"comparison":"at_most","parameter":"x",
                    "schema_version":2,"scope":"own_graveyard_creature"}}),
                TargetPredicateFilter::ManaValueAtMostAnnouncedX),
        ];
        for (schema, expected) in schemas {
            with_ctx(5, |ctx| assert!(lower_targets(ctx, &schema).is_err()));
            with_ctx(6, |ctx| {
                let targets = lower_targets(ctx, &schema).unwrap();
                assert!(matches!(targets.as_slice(),
                    [TargetRequirement::Object { predicate }]
                    | [TargetRequirement::OwnGraveyard { predicate, .. }]
                        if predicate.target_predicate == Some(expected)));
                for (key, value) in [
                    ("parameter", json!("y")),
                    ("comparison", json!("less_than")),
                    ("scope", json!("artifact_or_creature")),
                    ("extra", json!(true)),
                ] {
                    let mut bad = schema.clone();
                    bad["announced_mana_value_limit"][key] = value;
                    assert!(lower_targets(ctx, &bad).is_err());
                }
                let mut conflict = schema.clone();
                conflict["mana_value_max"] = json!(1);
                assert!(lower_targets(ctx, &conflict).is_err());
            });
        }
    }

    #[test]
    fn grouped_target_envelope_extra_keys_fail_closed_without_runtime_support() {
        with_ctx(6, |ctx| {
            let unsupported_envelopes = [
                // P37 / Ma7b12e9894e25c: Ravenous Gigantotherium (`etb-divided-damage-per-controller-power-v1`)
                json!({
                    "groups": [{
                        "id": "creatures",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "min": 0,
                        "max": 0,
                        "distinct": true
                    }],
                    "etb_divided_damage_per_controller_power_schema_version": 1
                }),
                // Deferred: Witch Hunt (`random_target`)
                json!({
                    "groups": [{
                        "id": "recipient",
                        "zones": ["player"],
                        "categories": ["player"],
                        "player_relation": "opponent",
                        "count": 1
                    }],
                    "random_target": true
                }),
            ];
            for schema in unsupported_envelopes {
                let err = lower_target_groups(ctx, &schema).unwrap_err();
                assert_eq!(
                    err.message,
                    "unsupported grouped target schema envelope",
                    "unexpected error for {schema}"
                );
            }

            let opposing = json!({
                "opponent_graveyard_target_groups": true,
                "globally_distinct": true,
                "groups": [{
                    "id": "opponent_graveyard", "zones": ["graveyard"], "categories": ["card"],
                    "types_any": ["creature"], "token": false, "owner_relation": "opponent",
                    "min": 0, "max": 1,
                }],
            });
            let role_error = "per-opponent reanimation requires its exact mandatory entry and optional graveyard roles";
            assert_eq!(lower_target_groups(ctx, &opposing).unwrap_err().message, role_error);
            let mut ability = crate::lowering::input::AbilityIR {
                event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
                trust_level: "trusted".into(),
                provenance: json!({"template_id":"opponent-graveyard-targeted-entry-v1"}),
                capability_dependencies: [
                    "target.revalidate_resolution", "target.set.one_per_player",
                    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                    "zone.change.destination_replacement", "zone.move.fixed_public_set",
                    "zone.reanimate.opponent_graveyard_target_groups",
                ].into_iter().map(str::to_owned).collect(),
                effects: vec![json!({"op":"choose_option", "cards":"$targets", "player":"$controller",
                    "opponent_graveyard_trigger_return":1})],
                target_schema: Some(opposing.clone()),
                ..Default::default()
            };
            {
                let framed = LoweringContext { current_ability: Some(&ability), ..*ctx };
                let groups = lower_target_groups(&framed, &opposing).unwrap();
                assert_eq!(groups, [TargetGroup::opposing_graveyard_creatures_per_owner()]);
                let [group] = groups.as_slice() else { unreachable!() };
                assert_eq!(group.count, TargetCount::AnyNumber { minimum: 0 });
                assert!(group.distinct_controllers && group.globally_distinct);
                assert!(matches!(&group.requirement, TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }
                    if predicate.zones == [Zone::Graveyard] && predicate.owner == Some(SeatRelation::Opponent)
                        && predicate.types_any == [CardType::Creature] && predicate.token == Some(false)));
                for (field, value) in [("min", json!(1)), ("owner_relation", json!("any"))] {
                    let mut wrong = opposing.clone();
                    wrong["groups"][0][field] = value;
                    assert_eq!(lower_target_groups(&framed, &wrong).unwrap_err().message, role_error);
                }
            }
            ability.event = "resolve".into();
            let framed = LoweringContext { current_ability: Some(&ability), ..*ctx };
            assert_eq!(lower_target_groups(&framed, &opposing).unwrap_err().message, role_error);

            // W9B: Legerdemain & Role Reversal (`shared_permanent_type_pair`)
            let legerdemain = json!({
                "globally_distinct": true,
                "groups": [
                    { "categories": ["permanent"], "count": 1, "id": "first", "types_any": ["artifact", "creature"], "zones": ["battlefield"] },
                    { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                ],
                "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "artifact_or_creature" }
            });
            let leg_groups = lower_target_groups(ctx, &legerdemain).expect("Legerdemain");
            assert_eq!(leg_groups.len(), 2);
            assert!(leg_groups[0].globally_distinct && leg_groups[1].globally_distinct);
            assert_eq!(
                leg_groups[1].shared_permanent_type_group,
                Some(SharedPermanentTypeLink {
                    group: TargetGroupId(0),
                    scope: SharedPermanentTypeScope::ArtifactOrCreature,
                })
            );

            let role_reversal = json!({
                "globally_distinct": true,
                "groups": [
                    { "categories": ["permanent"], "count": 1, "id": "first", "zones": ["battlefield"] },
                    { "categories": ["permanent"], "count": 1, "id": "second", "zones": ["battlefield"] }
                ],
                "shared_permanent_type_pair": { "left": "first", "right": "second", "schema_version": 1, "scope": "permanent" }
            });
            let rr_groups = lower_target_groups(ctx, &role_reversal).expect("Role Reversal");
            assert_eq!(
                rr_groups[1].shared_permanent_type_group,
                Some(SharedPermanentTypeLink {
                    group: TargetGroupId(0),
                    scope: SharedPermanentTypeScope::Permanent,
                })
            );

            // W9B: Keeper cycle (`activation_opponent_comparison`)
            let keeper_dead = json!({
                "activation_opponent_comparison": "two_fewer_creature_cards",
                "groups": [
                    { "id": "opponent", "zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1 },
                    { "id": "creature", "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"], "colors_none": ["B"], "retain_controller": true }
                ],
                "same_player_groups": [["opponent", "creature"]]
            });
            let kd_groups = lower_target_groups(ctx, &keeper_dead).expect("Keeper of the Dead");
            assert_eq!(
                kd_groups[0].activation_opponent_comparison,
                Some(ActivationOpponentComparison::TwoFewerCreatureCards)
            );
            assert_eq!(kd_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(kd_groups[1].activation_opponent_comparison, None);

            let keeper_light = json!({
                "activation_opponent_comparison": "more_life",
                "groups": [{ "id": "opponent", "zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1 }]
            });
            let kl_groups = lower_target_groups(ctx, &keeper_light).expect("Keeper of the Light");
            assert_eq!(
                kl_groups[0].activation_opponent_comparison,
                Some(ActivationOpponentComparison::MoreLife)
            );
        });
    }

    #[test]
    fn mode_schema_rejects_untracked_chosen_this_turn_key_v6() {
        with_ctx(6, |ctx| {
            let schema = json!({
                "mode_count": 1,
                "exclude_chosen_this_turn": true,
                "modes": {
                    "1": {
                        "effects": [{"op": "gain_life", "amount": 2}],
                        "mechanics": ["cr-119-life"]
                    },
                    "2": {
                        "effects": [{"op": "create_token", "name": "Treasure"}],
                        "mechanics": ["cr-111-tokens"]
                    }
                }
            });
            let err = lower_mode_schema(ctx, &schema).unwrap_err();
            assert_eq!(
                err.message,
                "native mode entry requires one declared mode from a bounded domain"
            );
        });
    }

    #[test]
    fn lowers_cast_mode_limit_and_rejects_invalid_envelopes() {
        let mode_body = json!({
            "effects": [{"op": "draw", "count": 1}],
            "mechanics": ["cr-121-drawing"]
        });
        with_ctx(6, |ctx| {
            let cmd = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            let lowered_cmd = lower_mode_schema(ctx, &cmd).expect("controls_commander v1");
            assert_eq!(
                lowered_cmd.cast_mode_limit,
                Some(CastModeLimitSpec {
                    condition: CastModeLimitCondition::ControlsCommander,
                })
            );

            let wiz = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_wizard", "schema_version": 2},
                "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
            });
            let lowered_wiz = lower_mode_schema(ctx, &wiz).expect("controls_wizard v2");
            assert_eq!(
                lowered_wiz.cast_mode_limit,
                Some(CastModeLimitSpec {
                    condition: CastModeLimitCondition::ControlsWizard,
                })
            );

            for bad in [
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 2},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_wizard", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_dragon", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1, "extra": true},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 3,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 2,
                    "allow_repeat_modes": true,
                    "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }
        });
        with_ctx(5, |ctx| {
            let cmd = json!({
                "mode_count": 1,
                "min_modes": 1,
                "max_modes": 2,
                "cast_mode_limit": {"condition": "controls_commander", "schema_version": 1},
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &cmd).is_err());
        });
    }

    #[test]
    fn lowers_distinct_trigger_modes_and_optional_zero_min_modes() {
        let mode_body = json!({
            "effects": [{"op": "draw", "count": 1}],
            "mechanics": ["cr-121-drawing"]
        });
        with_ctx(6, |ctx| {
            for v in 1..=4 {
                let distinct = json!({
                    "mode_count": 1,
                    "min_modes": 1,
                    "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": v,
                    "modes": {
                        "mode_1": mode_body,
                        "mode_2": mode_body,
                        "mode_3": mode_body
                    }
                });
                let lowered = lower_mode_schema(ctx, &distinct).expect("distinct trigger modes");
                assert!(lowered.distinct_trigger_modes_this_turn);
                assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (1, 1, 1));
            }
            for bad in [
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": 5,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 1,
                    "distinct_trigger_modes_this_turn_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 1,
                    "allow_repeat_modes": true,
                    "distinct_trigger_modes_this_turn_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }

            // Optional zero-min: choose up to one / choose any number / Satsuki marker.
            let up_to_one = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            let lowered = lower_mode_schema(ctx, &up_to_one).expect("up to one");
            assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (0, 0, 1));
            assert!(!lowered.distinct_trigger_modes_this_turn);

            let any_num = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 3,
                "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
            });
            let lowered = lower_mode_schema(ctx, &any_num).expect("any number");
            assert_eq!((lowered.mode_count, lowered.min_modes, lowered.max_modes), (0, 0, 3));

            let satsuki = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "optional_saga_death_modes_version": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &satsuki).is_ok());

            // Reject globally_distinct, legal_mode_counts, and zero-min with repeat.
            for bad in [
                json!({
                    "mode_count": 1, "min_modes": 1, "max_modes": 3,
                    "globally_distinct": true,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "legal_mode_counts": [0, 2],
                    "modes": {"mode_1": mode_body, "mode_2": mode_body, "mode_3": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "allow_repeat_modes": true,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
                json!({
                    "mode_count": 0, "min_modes": 0, "max_modes": 2,
                    "optional_saga_death_modes_version": 1,
                    "modes": {"mode_1": mode_body, "mode_2": mode_body}
                }),
            ] {
                assert!(lower_mode_schema(ctx, &bad).is_err(), "expected error for {bad}");
            }
        });
        with_ctx(5, |ctx| {
            let distinct = json!({
                "mode_count": 1, "min_modes": 1, "max_modes": 1,
                "distinct_trigger_modes_this_turn_version": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &distinct).is_err());
            let up_to_one = json!({
                "mode_count": 0, "min_modes": 0, "max_modes": 1,
                "modes": {"mode_1": mode_body, "mode_2": mode_body}
            });
            assert!(lower_mode_schema(ctx, &up_to_one).is_err());
        });
    }

    #[test]
    fn lowers_same_player_groups_envelope_and_rejects_malformed_pairs() {
        with_ctx(6, |ctx| {
            // Yosei, the Morning Star
            let yosei = json!({
                "groups": [
                    {
                        "id": "target_0",
                        "zones": ["player"],
                        "categories": ["player"],
                        "player_relation": "any",
                        "count": 1
                    },
                    {
                        "id": "target_1",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "up_to": 5
                    }
                ],
                "same_player_groups": [["target_0", "target_1"]]
            });
            let yosei_groups = lower_target_groups(ctx, &yosei).expect("yosei same_player_groups");
            assert_eq!(yosei_groups.len(), 2);
            assert_eq!(yosei_groups[0].same_player_group, None);
            assert_eq!(yosei_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(yosei_groups[1].count, TargetCount::up_to(5));

            // Goblin Welder
            let welder = json!({
                "groups": [
                    {
                        "id": "battlefield_artifact",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["artifact"],
                        "count": 1
                    },
                    {
                        "id": "graveyard_artifact",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "types_any": ["artifact"],
                        "count": 1
                    }
                ],
                "same_player_groups": [["battlefield_artifact", "graveyard_artifact"]]
            });
            let welder_groups =
                lower_target_groups(ctx, &welder).expect("goblin welder same_player_groups");
            assert_eq!(welder_groups.len(), 2);
            assert_eq!(welder_groups[0].same_player_group, None);
            assert_eq!(welder_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(welder_groups[1].count, TargetCount::Fixed(1));

            // Dwell on the Past lowers cleanly with same_owner + same_player_group binding.
            let dwell = json!({
                "groups": [
                    {"id": "player", "zones": ["player"], "categories": ["player"], "count": 1},
                    {
                        "id": "cards",
                        "zones": ["graveyard"],
                        "categories": ["card"],
                        "min": 0,
                        "max": 4,
                        "predicate": "target_player_graveyard_cards_v1",
                        "same_owner": true
                    }
                ],
                "same_player_groups": [["player", "cards"]]
            });
            let dwell_groups = lower_target_groups(ctx, &dwell).expect("dwell target groups");
            assert_eq!(dwell_groups.len(), 2);
            assert_eq!(dwell_groups[0].requirement, TargetRequirement::Player);
            assert!(dwell_groups[1].same_owner);
            assert_eq!(dwell_groups[1].same_player_group, Some(TargetGroupId(0)));
            assert_eq!(dwell_groups[1].count, TargetCount::Range { minimum: 0, maximum: 4 });
            assert!(matches!(
                &dwell_groups[1].requirement,
                TargetRequirement::Object { predicate }
                    if predicate.zones == vec![Zone::Graveyard] && predicate.target_predicate.is_none()
            ));

            // w9_target_predicate single-target v6 schemas lower to typed TargetPredicateFilter variants.
            for (schema, expected_filter) in [
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_controller_controls_island", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::ControllerControlsIsland,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "controller_three_pirate_damage_v1", "types_none": ["land"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::ControllerThreePirateDamageThisTurn,
                ),
                (
                    json!({"categories": ["card"], "count": 1, "owner_relation": "any", "predicate": "current_turn_milled_land", "types_any": ["land"], "zones": ["graveyard"]}),
                    TargetPredicateFilter::CurrentTurnMilled,
                ),
                (
                    json!({"categories": ["card"], "count": 1, "owner_relation": "opponent", "predicate": "current_turn_library_arrival", "types_any": ["artifact", "creature"], "zones": ["graveyard"]}),
                    TargetPredicateFilter::CurrentTurnLibraryArrival,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_with_activated_tap_cost", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::HasActivatedTapCost,
                ),
                (
                    json!({"categories": ["permanent"], "count": 1, "predicate": "creature_power_at_most_controlled_islands", "types_any": ["creature"], "zones": ["battlefield"]}),
                    TargetPredicateFilter::PowerAtMostActorIslands,
                ),
            ] {
                let reqs = lower_targets(ctx, &schema).expect("w9 target predicate should lower");
                assert_eq!(reqs.len(), 1);
                let pred = match &reqs[0] {
                    TargetRequirement::Object { predicate }
                    | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
                    other => panic!("unexpected requirement: {other:?}"),
                };
                assert_eq!(pred.target_predicate, Some(expected_filter));
            }

            // Malformed same_player_groups fail closed.
            let base_groups = json!([
                {"id": "a", "zones": ["player"], "categories": ["player"], "count": 1},
                {"id": "b", "zones": ["battlefield"], "categories": ["permanent"], "count": 1},
                {"id": "c", "zones": ["graveyard"], "categories": ["card"], "count": 1}
            ]);
            for bad_pairs in [
                json!([]),
                json!([["a"]]),
                json!([["a", "missing"]]),
                json!([["a", "a"]]),
                json!([["b", "a"]]),
                json!([["a", "c"], ["b", "c"]]),
                json!([["a", "b"], ["a", "b"]]),
            ] {
                let schema = json!({
                    "groups": base_groups,
                    "same_player_groups": bad_pairs
                });
                assert!(
                    lower_target_groups(ctx, &schema).is_err(),
                    "expected rejection for same_player_groups={bad_pairs}"
                );
            }
        });

        // Schema v5 rejects same_player_groups.
        with_ctx(5, |ctx| {
            let schema = json!({
                "groups": [
                    {"id": "target_0", "zones": ["player"], "categories": ["player"], "count": 1},
                    {"id": "target_1", "zones": ["battlefield"], "categories": ["permanent"], "count": 1}
                ],
                "same_player_groups": [["target_0", "target_1"]]
            });
            assert!(lower_target_groups(ctx, &schema).is_err());
        });
    }
}

#[cfg(test)]
#[test]
fn modal_paid_groups_preserve_commander_choice_and_any_graveyard() {
    use crate::lowering::input::{AbilityIR, CardRecord, CardProgram};
    let record = CardRecord::default();
    let program = CardProgram::default();
    for (commander, schema, caps) in [
        (true, serde_json::from_str::<Value>(r#"
            {"cast_mode_limit":{"condition":"controls_commander","schema_version":1},"max_modes":2,"min_modes":1,"mode_count":
            1,"modes":{"mode_1":{"effects":[{"amount":{"coefficient":1,"kind":"cast_x_effect_amount","schema_version":
            1},"groups":[{"controller_relation":"any","kind":"permanents","query":{"colorless":null,"colors_all":[],"colors_any":
            [],"controller":null,"exclude_ref":null,"excluded_controllers":[],"excluded_subtypes":[],"excluded_types":
            [],"include_phased_out":false,"keywords_all":[],"keywords_none":["flying"],"known_to_actor":null,"minimum_color_count":
            null,"owner":null,"state_predicate":null,"subtypes_all":[],"subtypes_any":[],"supertypes_all":[],"tapped":
            null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":null}],
            "op":"damage_fixed_set","source":"$source"}],"groups":[],"mechanics":["declared-effect-amount","cr-120-damage"]},
            "mode_2":{"effects":[{"announced_target_count":true,"cards":"$target_group.target","maximum_targets":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"op":"destroy_targets"}],"group_scope":"mode","groups":
            [{"categories":["permanent"],"count_parameter":{"parameter":"x","schema_version":1,"selection":"up_to"},"id":
            "target","types_any":["artifact","enchantment"],"zones":["battlefield"]}],"mechanics":["destroy","cr-115-targets",
            "mana-announced-target-set"]}}}
            "#).unwrap(), ["choice.modal.commander_cast_both", "choice.modal.fixed_nonrepeating", "damage.amount.positive", "damage.batch.fixed_set", "damage.result.multitype_permanent", "damage.source.stack_current_or_lki", "permanent.destroy.effect", "quantity_expression.declared_effect_amount", "resolution.effect.fixed_homogeneous_target_set", "target.cardinality.mana_announced_x", "target.permanent.characteristic_predicate", "target.revalidate_resolution"].into_iter().map(String::from).collect()),
        (false, serde_json::from_str::<Value>(r#"
            {"mode_count":1,"modes":{"mode_1":{"categories":["permanent"],"count":1,"effects":[{"card":"$target.0","op":
            "modify_stats_until_end_of_turn","power":{"coefficient":-1,"kind":"cast_x_effect_amount","schema_version":
            1},"toughness":{"coefficient":-1,"kind":"cast_x_effect_amount","schema_version":1}},{"delta":{"coefficient":
            1,"kind":"cast_x_effect_amount","schema_version":1},"op":"life","player":"$controller"}],"mechanics":["declared-effect-amount",
            "fixed-effect-clause-sequence","cr-611-continuous-effects","cr-115-targets","cr-119-life"],"types_any":["creature"],
            "zones":["battlefield"]},"mode_2":{"categories":["card"],"count_parameter":{"coefficient":2,"parameter":"x",
            "schema_version":4,"selection":"up_to"},"effects":[{"announced_target_count":true,"cards":"$targets","maximum_targets":
            {"coefficient":2,"kind":"cast_x_effect_amount","schema_version":2},"op":"exile_public_graveyard_targets"}],
            "mechanics":["exile","fixed-public-zone-move","cr-115-targets","mana-announced-target-set","announced-x-shrink-life-or-graveyard-exile-modal"],
            "owner_relation":"any","zones":["graveyard"]}}}
            "#).unwrap(), ["card.exile.public_graveyard", "choice.modal.announced_x_shrink_life_or_graveyard_exile", "choice.modal.fixed_one", "continuous.resolution.fixed_characteristics_until_end_of_turn", "life.change.effect", "quantity_expression.declared_effect_amount", "resolution.effect.fixed_homogeneous_target_set", "resolution.effect_sequence.fixed_clauses", "target.cardinality.mana_announced_x", "target.revalidate_resolution"].into_iter().map(String::from).collect()),
    ] {
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), target_schema: Some(schema),
            capability_dependencies: caps, ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_mode_schema(&ctx, ability.target_schema.as_ref().unwrap())
        };
        let result = lower(&ability).unwrap();
        assert_eq!(result.max_modes, if commander { 2 } else { 1 });
        let group = &result.branches[1].target_groups[0];
        assert_eq!(group.count, TargetCount::AnnouncedX {
            minimum: 0, coefficient: if commander { 1 } else { 2 }, up_to: true,
        });
        if commander {
            assert!(matches!(group.requirement, TargetRequirement::Object { .. }));
            ability.target_schema.as_mut().unwrap()["cast_mode_limit"]["condition"] =
                serde_json::json!("controls_wizard");
            ability.target_schema.as_mut().unwrap()["cast_mode_limit"]["schema_version"] =
                serde_json::json!(2);
        } else {
            assert!(matches!(group.requirement, TargetRequirement::AnyGraveyard { .. }));
            ability.target_schema.as_mut().unwrap()["modes"]["mode_2"]["owner_relation"] =
                serde_json::json!("you");
        }
        assert!(lower(&ability).is_err());
    }
}
