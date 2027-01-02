//! Modal/optional choices, sequencing, conditionals, soulbond, stack counter/mana/echo,
//! turn manipulation, cast permissions, and fail-closed variant handlers.

pub mod copy;
pub mod retarget;
pub mod copy_tokens_transform;
pub mod counterspell;
pub mod emblems;
pub mod emblems_emblems_choice;
pub mod extra_turn;
pub mod optional_draw;
pub use optional_draw::reconcile_tempting_offer_keyword;
mod echo_discard;
mod surveil_transform;
pub mod initiative;
pub mod monarch_misc_tail;
pub mod outcome;
pub mod outcome_life;
pub mod outcome_misc_tail;
pub mod reselect_attackers;

mod blocked_attacker;
pub mod combat_steps;
pub mod land_plays;
pub mod monarch;
pub mod skip;
pub mod turn_control;

use serde_json::{Map, Value};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use np_card_program::artifacts::instruction_path::{
    EffectCondition,
    InstructionBranch,
    MAX_CHILD_DEPTH,
};
use np_card_program::artifacts::recipient::OptionalControlled;
use np_card_program::artifacts::{LibraryInstruction, ObjectPredicate, TokenDefinition};
use np_game_types::object::Zone;
use np_lowering_input::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    as_u16,
    exact_keys,
    err,
    is_spell_source,
    req_field,
    str_field,
};
use np_lower_queries::quantities::lower_public_condition;

use crate::hooks::ControlHooks;
use np_card_program::OperationValidateExt;
use np_lower_inst_helpers::helpers::*;

pub fn lower_choose_option_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    match (hooks.lower_choose_option)(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => (hooks.lower_entry_return_payment)(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            crate::control_stack_turns::reselect_attackers::lower_reselect_attack_batch(ctx, map, targets, derivatives)
        })
        .or_else(|_| {
            crate::control_stack_turns::reselect_attackers::lower_attacking_card_entry(ctx, map, targets, derivatives)
        })
        .or_else(|_| {
            (hooks.lower_choose_option_w7)(ctx, map, targets, derivatives)
        }),
    }
}

pub fn lower_choose_objects_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("end_step_total_toughness_thresholds") {
        let invalid = || err("ordered toughness thresholds require the exact controller end-step trigger");
        let ability = require_ability(ctx)?;
        let node = serde_json::json!({"op":"choose_objects","end_step_total_toughness_thresholds":1});
        if ctx.schema_version != 6 || !targets.is_empty() || !is_event_zone(ctx, "step.begin", "battlefield")
            || ctx.current_instruction_index != Some(0) || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ability.target_schema.is_some() || node.as_object() != Some(map)
            || ability.effects.as_slice() != std::slice::from_ref(&node)
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"end_step"},
                {"condition":{"kind":"controller_creatures_total_toughness_at_least","minimum":10,"schema_version":1},
                    "field":"fixed_public_state_condition","op":"truthy","value":true}
            ]}))
            || !has_all_caps(ctx, &["life.change.effect","life.loss.half_current_player",
                "permanent.tap_state.fixed_set","quantity_expression.public_characteristic_aggregate",
                "trigger.condition.fixed_public_state","trigger.effect.fixed_event","trigger.placement.apnap",
                "zone.draw.library_to_hand"])
        {
            return Err(invalid());
        }
        return Ok(Operation::DrawByPublicCount { quantity:
            np_card_program::artifacts::instruction::PublicDrawCount::ControllerToughnessThresholds });
    }
    match (hooks.lower_controlled_return)(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => {
            if map.contains_key("copy_source") {
                return crate::control_stack_turns::copy_tokens_transform::lower_choose_objects_copy_source(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            if map.contains_key("own_commander_return") {
                return (hooks.lower_own_commander_return)(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            if map.contains_key("owned_commander_mana_value") {
                return (hooks.lower_owned_commander_mana_value)(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            (hooks.lower_choose_objects_w7)(ctx, map, targets, derivatives)
        }
    }
}

pub fn lower_offer_optional_payment_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    match (hooks.lower_offer_optional_payment)(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => (hooks.lower_offer_optional_source_sacrifice)(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            (hooks.lower_offer_optional_payment_w7)(
                ctx,
                map,
                targets,
                derivatives,
            )
        }),
    }
}

pub fn lower_unblocked_optional_draw(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::recipient::OptionalControlled;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !targets.is_empty()
        || !ctx.current_ability.is_some_and(|ability| {
            np_lower_triggers::combat::unblocked::is_legacy_unblocked_optional_draw(ability)
                && ability.effects.first().and_then(Value::as_object) == Some(map)
        })
    {
        return Err(err("optional unblocked draw requires the exact self-attacker occurrence"));
    }
    Ok(Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller,
        body: vec![Operation::Draw { amount: 1 }, Operation::SuppressOccurrenceCombatDamage],
    }})
}

pub fn lower_offer_optional_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if targets.is_empty() && !ctx.has_instruction_children() && ctx.current_mode.is_none()
        && let Some(ability) = ctx.current_ability
        && ability.effects.first().and_then(Value::as_object) == Some(map)
        && let Some((_, operation)) = np_lower_triggers::entry_and_zone::counters::optional_event_result(
            ctx.schema_version, ability,
        )
    {
        return Ok(operation);
    }
    if let Some(operation) = (hooks.lower_optional_blocked_attacker_damage)(ctx, map, targets)? {
        return Ok(operation);
    }
    if map.contains_key("surveil_graveyard_threshold_optional_transform_version") {
        return surveil_transform::lower_surveil_transform(ctx, map, targets);
    }
    if ctx.schema_version < 3 {
        return Err(err("offer_optional_effect requires schema version 3+"));
    }
    if is_event_zone(ctx, "combat.player_attacked", "battlefield")
        && str_field(map, "player") == Some("$context.player")
    {
        return (hooks.lower_declared_attack_tokens_optional)(ctx, map, targets, derivatives);
    }
    if let Some(operation) = blocked_attacker::lower_optional_blocked_attacker(ctx, map, targets)? {
        return Ok(operation);
    }
    if let Some(operation) = (hooks.try_lower_optional_pair)(ctx, map, targets)? {
        return Ok(operation);
    }
    if ctx.has_capability("trigger.etb.optional_fight_delayed_die_draw") {
        return Err(err(
            "optional fight requires a delayed draw trigger for each actual participant that dies this turn",
        ));
    }
    let has_schema_version = map.contains_key("schema_version");
    if has_schema_version {
        require_exact_keys(map, &["op", "player", "effects", "schema_version"])?;
        match as_u16(&map["schema_version"]) {
            Some(v) if v >= 1 => {}
            other => {
                return Err(err(format!(
                    "offer_optional_effect has unsupported schema_version {other:?}"
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "player", "effects"])?;
    }
    let children = req_array(map, "effects")?;
    if children.is_empty() {
        return Err(err(
            "offer_optional_effect requires at least one child effect",
        ));
    }

    let land_target = matches!(targets, [TargetRequirement::Object { predicate }]
        if predicate.zones == [Zone::Battlefield]
            && (predicate.types_any == [np_card_program::artifacts::CardType::Land]
                || predicate.types_all == [np_card_program::artifacts::CardType::Land]));
    let sacrifice_land = land_target && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("activation.source_zone_change.fixed")
        && ctx.current_ability.and_then(|ab| ab.cost_schema.as_ref()).is_some_and(|cost|
            cost.get("sacrifice_source").and_then(Value::as_bool) == Some(true)
            && cost.get("tap_source").and_then(Value::as_bool) == Some(true));
    let enter_land = land_target && is_event_zone(ctx, "permanent.enter.self", "battlefield")
        && ctx.has_capability("trigger.event.normalized_zone_change");
    let hand_discard = is_event_zone(ctx, "activate", "hand")
        && ctx.has_capability("activation.source_zone_change.fixed")
        && ctx.has_capability("activation.mana_cost.ability_local_public_value")
        && ctx.current_ability.is_some_and(|ability| ability.effects.len() == 2
            && ability.cost_schema.as_ref().is_some_and(|cost| cost["discard_source"].as_bool() == Some(true)));
    // Resolve the affected controller's search independently of any later search.
    if let Some(player_obj) = map["player"].as_object() {
        if has_schema_version
            || ctx.schema_version < 6
            || !(is_spell_source(ctx) || sacrifice_land || enter_land || hand_discard)
            || targets.len() != 1
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !ctx.has_capability("resolution.target_controller_information")
            || children.len() != 1
        {
            return Err(err(
                "target-controller optional effect lacks exact departed controller",
            ));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller optional search requires instruction index"))?;
        // A modal spell has its own sequence per mode. Never borrow the
        // previous instruction from a different mode or a parent operation.
        let effects = if let Some(mode) = ctx.current_mode {
            let key = format!("mode_{}", usize::from(mode) + 1);
            ability.target_schema.as_ref()
                .and_then(|schema| schema.get("modes"))
                .and_then(|modes| modes.get(key.as_str()))
                .and_then(|item| item.get("effects"))
                .and_then(Value::as_array)
                .ok_or_else(|| err("target-controller search lacks its mode body"))?
        } else {
            &ability.effects
        };
        let previous = idx.checked_sub(1).and_then(|i| effects.get(i));
        let destroyed = previous.and_then(Value::as_object).is_some_and(|m| {
            exact_keys(m, &["op", "card"])
                && str_field(m, "op") == Some("destroy")
                && str_field(m, "card") == Some("$target.0")
                && ctx.has_capability("permanent.destroy.effect")
                && ctx.has_capability("library.search.fixed_to_battlefield")
                && is_permanent_or_alternatives_target_list(targets, ctx.schema_version)
        });
        if ctx.instruction_child_depth != 0
            || !(destroyed || (is_spell_source(ctx) && previous.is_some_and(is_exile_permanent_target0)))
            || (!is_spell_source(ctx) && (idx != 1 || ctx.current_mode.is_some()
                || !ctx.has_capability("effect.choice.optional_fixed")))
        {
            return Err(err(
                "target-controller optional search requires preceding exile_permanent or destroy on `$target.0`",
            ));
        }
        let search = children[0]
            .as_object()
            .ok_or_else(|| err("affected search child must be an object"))?;
        let normal_entry = destroyed && !search.contains_key("enters_tapped_override");
        if normal_entry {
            require_exact_keys(search, &[
                "op", "searching_player", "count", "destination", "selector",
                "shuffle_after", "zone",
            ])?;
        } else {
            require_exact_keys(search, &[
                "op", "searching_player", "count", "destination", "selector",
                "shuffle_after", "zone", "enters_tapped_override",
            ])?;
        }
        let sp = search
            .get("searching_player")
            .and_then(Value::as_object)
            .ok_or_else(|| err("affected search requires searching_player"))?;
        let count_ok = search
            .get("count")
            .and_then(Value::as_object)
            .is_some_and(|c| exact_keys(c, &["minimum", "maximum"])
                && as_u16(&c["minimum"]) == Some(1)
                && as_u16(&c["maximum"]) == Some(1));
        let basic_types = hand_discard && normal_entry && search.get("selector") == Some(&serde_json::json!({
            "types":["land"], "subtypes_any":["forest","island","mountain","plains","swamp"]
        }));
        let selector_ok = if hand_discard {
            basic_types
        } else {
            search.get("selector").and_then(Value::as_object).is_some_and(is_basic_land_selector)
        };
        if str_field(search, "op") != Some("search")
            || !is_target_info_ref(sp, "target_controller_information")
            || str_field(search, "zone") != Some("library")
            || !count_ok
            || !selector_ok
            || search.get("shuffle_after").and_then(Value::as_bool) != Some(true)
            || str_field(search, "destination") != Some("battlefield")
            || (!normal_entry && search.get("enters_tapped_override")
                .and_then(Value::as_bool) != Some(true))
        {
            return Err(err("affected optional search shape is not supported"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::TargetController { slot: 0 },
                body: vec![Operation::Library {
                    instruction: if basic_types {
                        LibraryInstruction::SearchTargetControllerLandWithBasicType { slot: 0 }
                    } else {
                        LibraryInstruction::SearchTargetControllerBasic { slot: 0, normal_entry }
                    },
                }],
            },
        });
    }

    if str_field(map, "player") != Some("$controller") {
        return Err(err("optional instruction requires `$controller` actor"));
    }
    // A second basic-land offer belongs to the resolving controller. Its
    // ordinary land entry and shuffle must use that player's own library.
    if sacrifice_land && ctx.schema_version >= 6 && ctx.current_instruction_index == Some(2)
        && ctx.instruction_child_depth == 0 && ctx.current_mode.is_none()
        && children[0].get("op").and_then(Value::as_str) == Some("search")
    {
        use np_card_program::artifacts::{
            LandPlacement, LandSearch, LandSelector, LibrarySelection,
        };
        let ability = require_ability(ctx)?;
        if has_schema_version || ability.effects.len() != 3
            || !ability.effects[1].get("player").is_some_and(Value::is_object)
            || children.as_slice() != [serde_json::json!({
                "op":"search", "count":{"minimum":1,"maximum":1}, "destination":"battlefield",
                "selector":{"supertypes":["basic"],"types":["land"]},
                "shuffle_after":true, "zone":"library"
            })]
        {
            return Err(err("expected a second independent controller basic land search"));
        }
        let preceding = ability.effects[1].as_object()
            .ok_or_else(|| err("missing preceding affected search"))?;
        if str_field(preceding, "op") != Some("offer_optional_effect") {
            return Err(err("preceding effect must be an affected search offer"));
        }
        lower_offer_optional_effect(&ctx.for_instruction(1), preceding, targets, derivatives, hooks)?;
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::Selection {
                        selection: LibrarySelection::SearchLand {
                            search: LandSearch {
                                selector: LandSelector::Basic, placement: LandPlacement::Battlefield,
                            },
                        },
                    },
                }],
            },
        });
    }
    if children.iter().any(|node| node.get("self_death_exile_reflexive").is_some()) {
        use np_card_program::artifacts::instruction::DeathExileResult;
        let fail = || err("self-death exile requires one untargeted may and an exact deferred target schema");
        if ctx.schema_version < 6 || !targets.is_empty() || has_schema_version
            || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
            || require_ability(ctx)?.effects.len() != 1
            || !is_event_zone(ctx, "creature.dies.self", "battlefield")
            || !has_all_caps(ctx, &["effect.choice.optional_fixed","trigger.reflexive.fixed_action_result",
                "trigger.event.normalized_zone_change", "target.revalidate_resolution",
                "zone.change.destination_replacement"])
            || children.len() != 1
        {
            return Err(fail());
        }
        let child = children[0].as_object().ok_or_else(fail)?;
        require_exact_keys(child, &["op","schema_version","self_death_exile_reflexive","reflexive_program"])?;
        if str_field(child, "op") != Some("exile") || as_u16(&child["schema_version"]) != Some(1) {
            return Err(fail());
        }
        let program = &child["reflexive_program"];
        let result = match as_u16(&child["self_death_exile_reflexive"]) {
            Some(2) if has_all_caps(ctx, &["card.return.own_graveyard_to_owner_hand",
                "trigger.dies.optional_exile_self_reflexive_return_creature",
                "target.ability_source.current_or_lki"])
                && program == &serde_json::json!({
                    "kind":"reflexive_trigger_program", "schema_version":2,
                    "effects":[{"op":"return_graveyard_card_to_owner_hand","card":"$target.0"}],
                    "target_schema":{"categories":["card"],"count":1,"owner_relation":"you",
                        "types_any":["creature"],"zones":["graveyard"]},
                    "mechanic_ids":["return-to-owner-hand","cr-115-targets"]
                }) => DeathExileResult::ReturnOwnCreature,
            Some(1) if has_all_caps(ctx, &["permanent.exile.effect","target.cardinality.any_number",
                "resolution.effect.fixed_homogeneous_target_set","target.set.one_per_player"])
                && program == &serde_json::json!({
                    "kind":"reflexive_trigger_program", "schema_version":2,
                    "effects":[{"op":"exile_permanent_targets","announced_target_count":true,
                        "cards":"$targets","maximum_targets":{"kind":"selected_target_count","schema_version":1}}],
                    "target_schema":{"categories":["permanent"],"controller_relation":"opponent",
                        "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                        "distinct_controllers":true,"retain_controller":true,
                        "types_any":["creature"],"zones":["battlefield"]},
                    "mechanic_ids":["exile","cr-115-targets","fixed-homogeneous-target-set",
                        "any-number-target-set","fixed-per-player-target-set"]
                }) => DeathExileResult::ExileCreaturePerOpponent,
            _ => return Err(fail()),
        };
        return Ok(Operation::OptionalControlled { optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::ExileDeathForReflexive { result }],
        }});
    }
    let body = if targets.is_empty() && ctx.instruction_child_depth == 0
        && ctx.current_instruction_index == Some(0) && ctx.current_mode.is_none()
        && ctx.current_ability.is_some_and(|source| source.effects.as_slice() == [Value::Object(map.clone())]
            && np_lower_triggers::committed_tokens::lower_optional_artifact_creature_death(
                ctx.schema_version, source,
            ).is_some())
    {
        let descriptor = serde_json::json!({"op":"investigate_sequential","schema_version":1,
            "controller":"$controller","count":1});
        vec![(hooks.lower_investigate_sequential)(
            &ctx.with_instruction_child(InstructionBranch::Optional, 0),
            descriptor.as_object().expect("fixed investigate descriptor"), targets, derivatives,
        )?]
    } else {
        lower_child_ops(ctx, InstructionBranch::Optional, children, targets, derivatives, 1, hooks)?
    };
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body,
        },
    })
}

pub fn lower_offer_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if matches!(map.get("event_optional_draw_version").and_then(Value::as_u64), Some(4 | 7 | 8 | 10))
        || map.contains_key("tempt_draw_token_version")
    {
        return optional_draw::lower_seat_offer(ctx, map, targets, derivatives, hooks);
    }
    if map.get("event_optional_draw_version").and_then(Value::as_u64) == Some(3) {
        let dealer = serde_json::json!({
            "kind": "damage_dealer_controller_information", "schema_version": 1
        });
        let expected = serde_json::json!({
            "op": "offer_draw", "drawer": dealer, "player": dealer, "count": 1,
            "private": true, "event_optional_draw_version": 3
        });
        let ability = require_ability(ctx)?;
        if !targets.is_empty() || ctx.current_instruction_index != Some(0)
            || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
            || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
            || expected.as_object() != Some(map)
            || !has_all_caps(ctx, &[
                "resolution.event_player.damage_dealer_optional_draw",
                "resolution.event_player.optional_draw", "zone.draw.library_to_hand",
            ])
            || !matches!(
                (hooks.lower_trigger)(ctx, ability)?,
                Some(np_card_program::artifacts::AbilityKind::Triggered {
                    event: np_card_program::artifacts::TriggerEvent::DamageDealtFiltered {
                        filter, batch: false, limit: None, intervening: None,
                    }
                }) if filter.combat_dealer_characteristics().is_some()
            )
        {
            return Err(err("dealer optional draw requires one exact combat damage occurrence and its controller"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::OccurrenceController,
                body: vec![Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::OccurrenceController,
                }],
            },
        });
    }

    if ctx.schema_version >= 6 && is_event_zone(ctx, "creature.dies", "battlefield")
        && targets.is_empty() && ctx.instruction_child_depth == 0
        && ctx.has_capability("resolution.event_player.optional_draw")
        && ctx.has_capability("zone.draw.library_to_hand")
        && require_ability(ctx)?.event_condition.as_ref()
            == Some(&serde_json::json!({"field":"token","op":"in","value":[false,true]}))
        && map == serde_json::json!({
            "op":"offer_draw","drawer":"$context.previous_controller",
            "player":"$context.previous_controller","count":1,
            "private":true,"event_optional_draw_version":2
        }).as_object().unwrap()
    {
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::ContextPlayer,
                body: vec![Operation::DrawFor {
                    amount: 1, recipient: RecipientRef::ContextPlayer,
                }],
            },
        });
    }
    if map.get("event_optional_draw_version").and_then(Value::as_u64) == Some(5) {
        return optional_draw::defender_draw_and_remove_source(ctx, map, targets, hooks);
    }
    if ctx.schema_version >= 6
        && is_event_zone(ctx, "creature.attacks", "battlefield")
        && targets.is_empty()
        && map.contains_key("event_optional_draw_version")
    {
        require_exact_keys(
            map,
            &[
                "op",
                "drawer",
                "player",
                "count",
                "private",
                "event_optional_draw_version",
            ],
        )?;
        if as_u16(&map["event_optional_draw_version"]) != Some(1)
            || str_field(map, "drawer") != Some("$context.defending_player")
            || str_field(map, "player") != Some("$context.defending_player")
            || as_u16(&map["count"]) != Some(1)
            || map["private"].as_bool() != Some(true)
        {
            return Err(err(
                "offer_draw on creature.attacks requires event_optional_draw_version 1 private defending player draw 1",
            ));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::ContextPlayer,
                body: vec![Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::ContextPlayer,
                }],
            },
        });
    }
    let allowed_event = is_event_zone(ctx, "creature.dies.self", "battlefield")
        || is_v6_damage_trigger(ctx);
    if ctx.schema_version < 5 || !allowed_event || !targets.is_empty() {
        return Err(err(
            "offer_draw requires an untargeted V5+ self-death trigger or V6+ battlefield damage trigger",
        ));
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

fn lower_child_ops(
    ctx: &LoweringContext<'_>,
    branch: InstructionBranch,
    items: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
    hooks: &ControlHooks,
) -> LoweringResult<Vec<Operation>> {
    if depth > MAX_CHILD_DEPTH {
        return Err(err(format!(
            "nested instruction body exceeds MAX_CHILD_DEPTH ({MAX_CHILD_DEPTH})"
        )));
    }
    if items.is_empty() {
        return Err(err(
            "nested instruction body must contain at least one instruction",
        ));
    }
    let mut body = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        if index > 0
            && np_lower_attachments::linked_exile::is_paired_source_departure_return(&items[index - 1], item)
        {
            continue;
        }
        let map = item
            .as_object()
            .ok_or_else(|| err("effect instruction must be a JSON object"))?;
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;
        let child_ctx = ctx.with_instruction_child(branch, body.len());
        let lowered = match op {
            "sequence" => {
                lower_sequence_with_depth(&child_ctx, map, targets, derivatives, depth + 1, hooks)?
            }
            _ => (hooks.lower_instruction)(&child_ctx, item, targets, derivatives)?,
        };
        body.push(lowered);
    }
    Ok(body)
}

fn lower_sequence_with_depth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
    hooks: &ControlHooks,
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
    let body = lower_child_ops(
        ctx,
        InstructionBranch::Sequence,
        items,
        targets,
        derivatives,
        depth,
        hooks,
    )?;
    Ok(Operation::Sequence { body })
}

pub fn lower_sequence(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    lower_sequence_with_depth(ctx, map, targets, derivatives, 1, hooks)
}

pub fn lower_conditional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    lower_conditional_with_groups(ctx, map, targets, &[], derivatives, hooks)
}

pub fn lower_conditional_with_groups(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if ctx.current_ability.is_some_and(|ability|
        needs_turn_wide_kicked_attack_rule(&ability.effects, map))
    {
        return Err(err("kicked turn-wide attack prohibition requires a rule covering creatures arriving later in the turn"));
    }
    if ctx.has_capability("resolution.effect.monarch_selected_player_mill") {
        return outcome::lower_upkeep_monarch_target_group_mill(ctx, map, targets, target_groups);
    }
    if let Some(version) = map.get("entrant_power_branch_version") {
        use np_card_program::artifacts::instruction::EntrantPowerEffect;
        let fail = || err("entrant power branch requires its exact creature trigger, role and result");
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6 || !is_event_zone(ctx, "creature.enter", "battlefield")
            || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
            || ctx.current_mode.is_some() || ability.effects.len() != 1 || !target_groups.is_empty()
            || !has_all_caps(ctx, &["resolution.effect.public_condition",
                "trigger.effect.fixed_event", "trigger.event.normalized_zone_change"])
            || str_field(map, "op") != Some("apply_if_public_condition")
            || str_field(map, "player") != Some("$controller")
        {
            return Err(fail());
        }
        let controlled = serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"});
        let other = serde_json::json!({"all":[controlled,
            {"field":"card","op":"ne","value":"$source.ref"}]});
        let effect = match as_u16(version) {
            Some(1) if targets.is_empty() && ability.event_condition.as_ref() == Some(&controlled)
                && map.get("minimum").and_then(as_u16) == Some(3)
                && map.get("counter_count").and_then(as_u16) == Some(2)
                && has_all_caps(ctx, &["resolution.effect.entrant_power_branch", "zone.draw.library_to_hand",
                    "counter.producer.fixed_effect", "counter.producer.fixed_event_object"]) => {
                require_exact_keys(map, &["op", "player", "entrant_power_branch_version", "minimum", "counter_count"])?;
                EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters
            }
            Some(3) if targets == [TargetRequirement::OpponentPlayer]
                && str_field(map, "target") == Some("$target.0")
                && ability.event_condition.as_ref() == Some(&controlled)
                && has_all_caps(ctx, &["resolution.effect.entrant_stat_gap_life_loss",
                    "life.change.effect", "target.revalidate_resolution"]) => {
                require_exact_keys(map, &["op","player","entrant_power_branch_version","target"])?;
                EntrantPowerEffect::OpponentLosesStatDifference
            }
            Some(4 | 5) if targets.is_empty() && ability.event_condition.as_ref() == Some(&other)
                && has_all_caps(ctx, &["counter.producer.fixed_effect","counter.producer.fixed_event_object"]) => {
                require_exact_keys(map, &["op","player","entrant_power_branch_version"])?;
                match as_u16(version) {
                    Some(4) if ctx.has_capability("resolution.effect.entrant_source_power_counter") =>
                        EntrantPowerEffect::CounterOnEntrantIfLessOtherwiseSource,
                    Some(5) if ctx.has_capability("resolution.effect.entrant_current_power_counters") =>
                        EntrantPowerEffect::CountersEqualPower,
                    _ => return Err(fail()),
                }
            }
            _ => return Err(fail()),
        };
        return Ok(Operation::EntrantPower { effect });
    }
    match lower_conditional_base(ctx, map, targets, target_groups, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => (hooks.lower_kicked_conditional_general)(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            (hooks.lower_kicked_branch_general)(ctx, map, targets, derivatives)
        })
        .map_err(|_| existing_err),
    }
}

#[cfg(test)]
#[test]
fn kicked_attack_rule_cannot_use_current_battlefield_snapshot() {
    use serde_json::json;
    let prior = json!({"op":"prohibit_casting_until_end_of_turn"});
    let mut branch=json!({"cast_fact":"$context.kicked","effects":[{
        "op":"grant_declaration_restriction_until_end_of_turn","restriction":"cant_attack",
        "set":{"controller_relation":"any","exclude_source":false,
            "query":{"zones":["battlefield"],"types_all":["creature"]}}
    }]});
    assert!(needs_turn_wide_kicked_attack_rule(&[prior.clone(),branch.clone()],branch.as_object().unwrap()));
    branch["effects"][0]["set"]["controller_relation"]=json!("source_opponents");
    assert!(!needs_turn_wide_kicked_attack_rule(&[prior,branch.clone()],branch.as_object().unwrap()));
}

fn needs_turn_wide_kicked_attack_rule(effects: &[Value], branch_map: &Map<String, Value>) -> bool {
    let [prior, branch] = effects else { return false; };
    prior.get("op").and_then(Value::as_str) == Some("prohibit_casting_until_end_of_turn")
        && branch.as_object() == Some(branch_map)
        && branch.get("cast_fact").and_then(Value::as_str) == Some("$context.kicked")
        && matches!(branch.get("effects").and_then(Value::as_array).map(Vec::as_slice),
            Some([effect]) if effect.get("op").and_then(Value::as_str)
                == Some("grant_declaration_restriction_until_end_of_turn")
                && effect.get("restriction").and_then(Value::as_str) == Some("cant_attack")
                && effect.pointer("/set/controller_relation").and_then(Value::as_str) == Some("any")
                && effect.pointer("/set/exclude_source").and_then(Value::as_bool) == Some(false)
                && effect.pointer("/set/query/types_all")
                    == Some(&serde_json::json!(["creature"])))
}

fn lower_conditional_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("attack_counter_hand_win") {
        return outcome::lower_attack_milestone(ctx, map, targets, target_groups);
    }
    if ctx.schema_version < 4 {
        return Err(err("conditional branch requires schema version 4+"));
    }
    let cond_kind = map
        .get("condition")
        .and_then(Value::as_object)
        .and_then(|c| str_field(c, "kind"));
    if cond_kind != Some("kicked_cast") && ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
        const ALLOWED_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
            "resolution_ordinal",
            "target_binding",
            "source_binding",
            "cast_fact",
            "condition_target",
        ];
        for key in map.keys() {
            if !ALLOWED_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if let Some(val) = map.get("resolution_ordinal") {
            if !val.is_null() {
                return Err(err(
                    "apply_if_public_condition `resolution_ordinal` must be null",
                ));
            }
        }
        let has_condition_target = map.contains_key("condition_target");
        if let Some(target_binding) = map.get("target_binding") {
            let valid_tb_ver = if has_condition_target {
                matches!(map.get("schema_version").and_then(as_u16), Some(8 | 16 | 17))
            } else {
                map.get("schema_version").and_then(as_u16) == Some(8)
            };
            if !valid_tb_ver {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires `schema_version: 8`",
                ));
            }
            let ability = require_ability(ctx)?;
            let Some(expected) = ability.target_schema.as_ref() else {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires a targeted ability",
                ));
            };
            let condition_slot = np_lower_queries::predicates::public_state_choice::extract_condition_target_slot(map)?
                .map(usize::from);
            let matches_schema = np_lower_queries::predicates::apply_if_target::target_binding_matches_ability_schema(
                target_binding,
                expected,
                condition_slot,
            );
            if (targets.is_empty() && target_groups.is_empty()) || !matches_schema {
                return Err(err(
                    "apply_if_public_condition `target_binding` must match the ability target schema",
                ));
            }
        }
        if let Some(source_binding) = map.get("source_binding") {
            if map.get("schema_version").and_then(as_u16) != Some(9) {
                return Err(err(
                    "apply_if_public_condition `source_binding` requires `schema_version: 9`",
                ));
            }
            if source_binding.as_str() != Some("$source") {
                return Err(err(
                    "apply_if_public_condition `source_binding` must be `\"$source\"`",
                ));
            }
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err(
                "apply_if_public_condition requires `player: \"$controller\"`",
            ));
        }
        let effect_condition = if has_condition_target {
            use np_lower_queries::predicates::public_state_choice::{
                ConditionTargetClassification, classify_condition_target_envelope,
            };
            match classify_condition_target_envelope(map, targets)? {
                ConditionTargetClassification::ControllerCondition(inner) => {
                    EffectCondition::PublicCondition(lower_public_condition(
                        inner,
                        ctx.schema_version,
                    )?)
                }
                ConditionTargetClassification::TargetCondition { slot, inner } => {
                    EffectCondition::PublicCondition(
                        np_lower_queries::predicates::apply_if_target::lower_target_scope_condition(
                            inner,
                            slot,
                            ctx.schema_version,
                        )?,
                    )
                }
                ConditionTargetClassification::NightScope => EffectCondition::PublicCondition(
                    np_lower_queries::predicates::apply_if_target::lower_night_scope_condition(),
                ),
                ConditionTargetClassification::TargetPredicateRequired { kind, scope } => {
                    let condition = np_lower_queries::predicates::apply_if_target::lower_current_target_branch(
                        ctx, map, targets, kind, scope,
                    )?.ok_or_else(|| err(format!("unrepresented current target condition {kind}")))?;
                    EffectCondition::PublicCondition(condition)
                }
            }
        } else if cond_kind == Some("other_spell_cast_this_turn") {
            if !target_groups.is_empty() || targets != [TargetRequirement::AnyTarget] {
                return Err(err("other-spell condition requires exactly one any-target slot"));
            }
            outcome::lower_other_spell_cast_this_turn(ctx, map)?
        } else if map.contains_key("cast_fact") {
            match crate::control_stack_turns::outcome::validate_cast_fact_envelope(ctx, map)? {
                Some(condition) => EffectCondition::PublicCondition(condition),
                None => EffectCondition::PaidKicker,
            }
        } else {
            let cond_val = req_field(map, "condition")?;
            EffectCondition::PublicCondition(lower_public_condition(cond_val, ctx.schema_version)?)
        };
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Then,
                then_items,
                targets,
                derivatives,
                1,
                hooks,
            )?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val.as_array().ok_or_else(|| {
                    err("apply_if_public_condition `otherwise_effects` must be an array")
                })?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1, hooks)?
                }
            }
        };
        if (then_body.is_empty() && else_body.is_empty())
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "public condition requires at least one non-empty branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: effect_condition,
            then_body,
            else_body,
        });
    }
    if cond_kind == Some("kicked_cast")
        && ctx.schema_version >= 6
        && matches!(as_u16(&map["schema_version"]), Some(4 | 5))
    {
        if !is_spell_source(ctx) {
            return Err(err("conditional branch requires a V4+ resolving spell"));
        }
        const KICKED_V6_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
        ];
        for key in map.keys() {
            if !KICKED_V6_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if str_field(map, "player") != Some("$controller")
            || str_field(map, "cast_fact") != Some("$context.kicked")
        {
            return Err(err("conditional branch has invalid kicked-cast envelope"));
        }
        let cond = map["condition"]
            .as_object()
            .ok_or_else(|| err("conditional `condition` must be an object"))?;
        if str_field(cond, "kind") != Some("kicked_cast")
            || as_u16(&cond["schema_version"]) != Some(1)
        {
            return Err(err("only kicked_cast condition v1 is supported"));
        }
        let ability = require_ability(ctx)?;
        let has_kicker =
            (hooks.lower_spell_cost)(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
        if !has_kicker {
            return Err(err(
                "conditional branch references an undeclared kicker payment",
            ));
        }
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Then,
                then_items,
                targets,
                derivatives,
                1,
                hooks,
            )?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val.as_array().ok_or_else(|| {
                    err("apply_if_public_condition `otherwise_effects` must be an array")
                })?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1, hooks)?
                }
            }
        };
        if then_body.is_empty()
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "kicked conditional branch requires a non-empty then branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            then_body,
            else_body,
        });
    }
    if !is_spell_source(ctx) {
        return Err(err("conditional branch requires a V4+ resolving spell"));
    }
    if let Some(kind) = cond_kind {
        if kind != "kicked_cast" {
            return fail_missing_variant(
                format!("apply_if_public_condition ({kind})"),
                "EffectCondition variant beyond PaidKicker / PriorZoneCardType",
            );
        }
    }
    if targets.len() != 1 {
        return Err(err("kicked conditional branch requires one spell target"));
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
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let idx = ctx
        .current_instruction_index
        .ok_or_else(|| err("conditional branch requires an instruction index"))?;
    let ability = require_ability(ctx)?;
    let has_kicker =
        (hooks.lower_spell_cost)(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err(
            "conditional branch references an undeclared kicker payment",
        ));
    }
    if idx == 0 || idx >= ability.effects.len() {
        return Err(err(
            "kicked branch requires a preceding return-to-hand instruction",
        ));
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
    let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, 0);
    let child = (hooks.lower_instruction)(&child_ctx, &children[0], &[], derivatives)?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

pub fn lower_soulbond_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("pairing.soulbond") {
        return Err(err(
            "soulbond choice lacks V6, untargeted scope, or pairing.soulbond",
        ));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield"
        || !matches!(
            ab.event.as_str(),
            "permanent.enter.self" | "permanent.enter"
        )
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

pub fn lower_counter_stack_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_counter_stack_target_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            let Some(ab) = ctx.current_ability else {
                return Err(existing_err);
            };
            let ability_kind = match ab.event.as_str() {
                "resolve" => "spell",
                "activate" => "activated",
                _ => "triggered",
            };
            crate::control_stack_turns::counterspell::lower_counter_stack_target_native_ext(
                u32::from(ctx.schema_version),
                map,
                ability_kind,
                &ab.active_zone,
                &ab.event,
                targets,
            )
        }
    }
}

fn lower_counter_stack_target_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let destination = if let Some(raw_dest) = map.get("counter_destination") {
        if ctx.schema_version < 6 {
            return Err(err("counter_destination requires schema version 6+"));
        }
        require_exact_keys(map, &["op", "stack", "counter_destination"])?;
        match raw_dest.as_str() {
            Some("graveyard") => {
                np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard
            }
            Some("exile") => np_card_program::artifacts::instruction::CounterTargetDestination::Exile,
            Some("owner_hand") => {
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerHand
            }
            Some("library_top") => {
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop
            }
            Some("library_bottom") => {
                np_card_program::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom
            }
            other => {
                return Err(err(format!(
                    "unsupported counter_destination `{}`",
                    other.unwrap_or("<non-string>")
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "stack"])?;
        np_card_program::artifacts::instruction::CounterTargetDestination::Graveyard
    };
    if !is_spell_source(ctx)
        || str_field(map, "stack") != Some("$target.0")
        || !matches!(
            targets,
            [TargetRequirement::StackSpell {
                exclude_self: true,
                ..
            }]
        )
    {
        return Err(err(
            "counter_stack_target requires a resolving spell and non-self stack target",
        ));
    }
    Ok(Operation::CounterStackTarget {
        target: 0,
        destination,
    })
}

fn lower_counter_payment_result(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::CounterPaymentResult;
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use np_card_program::artifacts::{ApnapAction, ApnapSelection, ApnapZone};

    let fail = || err("counter payment requires its exact price, stack binding and result");
    if !is_spell_source(ctx) || ctx.schema_version < 6 || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || require_ability(ctx)?.effects.len() != 1
        || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
        || !has_all_caps(ctx, &["stack.counter.effect", "stack.counter.controller_payment",
            "target.revalidate_resolution"])
        || str_field(map, "stack") != Some("$target.0")
        || str_field(map, "player") != Some("$target.current_controller.0")
        || str_field(map, "op") != Some("counter_unless_pay")
    {
        return Err(fail());
    }
    let cost = map.get("cost").and_then(Value::as_object).ok_or_else(fail)?;
    require_exact_keys(cost, &["W","U","B","R","G","C","GENERIC"])?;
    if ["W","U","B","R","G","C"].iter().any(|key| as_u16(&cost[*key]) != Some(0)) {
        return Err(fail());
    }
    let x = serde_json::json!({"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1});
    let amount = if cost["GENERIC"] == x && ctx.has_capability("quantity_expression.declared_effect_amount") {
        (hooks.require_announced_x)(ctx)?;
        AmountExpr::Captured(BoundAmountRef::AnnouncedX)
    } else {
        AmountExpr::Fixed(i32::from(as_u16(&cost["GENERIC"]).filter(|n| *n != 0).ok_or_else(fail)?))
    };
    let result = match map.get("schema_version").and_then(as_u16) {
        Some(4) if ctx.has_capability("stack.counter.destination_replacement") => {
            require_exact_keys(map, &["op","stack","cost","player","schema_version","counter_destination"])?;
            if str_field(map, "counter_destination") != Some("exile") {
                return Err(fail());
            }
            CounterPaymentResult::Exile
        }
        Some(5) if ctx.has_capability("stack.counter.payment_followup") => {
            require_exact_keys(map, &["op","stack","cost","player","schema_version","counter_payment_followup"])?;
            let follow = map["counter_payment_followup"].as_object().ok_or_else(fail)?;
            require_exact_keys(follow, &["effect","when","mechanic_ids"])?;
            let effect = &follow["effect"];
            let mechanics = &follow["mechanic_ids"];
            let announced = matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX));
            let child = match (str_field(follow, "when"), effect.get("op").and_then(Value::as_str)) {
                (Some("always"), Some("damage")) if announced
                    && has_all_caps(ctx, &["damage.amount.positive","damage.result.player_life",
                        "damage.source.stack_current_or_lki"])
                    && mechanics == &serde_json::json!(["cr-120-damage","cr-115-targets"])
                    && effect == &serde_json::json!({"op":"damage","source":"$source",
                        "target":"$target.current_controller.0","amount":x}) =>
                    Operation::DamageToAmount { amount: amount.clone(),
                        recipient: RecipientRef::TargetController { slot: 0 } },
                (Some("always"), Some("life")) if announced && ctx.has_capability("life.change.effect")
                    && mechanics == &serde_json::json!(["cr-119-life"])
                    && effect == &serde_json::json!({"op":"life","player":"$controller","delta":x}) =>
                    Operation::GainLifeAmount { amount: amount.clone(), recipient: RecipientRef::Controller },
                (Some("always"), Some("choose_cards_apnap")) if !announced
                    && has_all_caps(ctx, &["choice.affected_player.fixed_discard","zone.change.destination_replacement"])
                    && mechanics == &serde_json::json!(["fixed-affected-player-discard","cr-402-hand","cr-115-targets"])
                    && effect == &serde_json::json!({
                        "actor": "$controller",
                        "count": 1,
                        "hidden": true,
                        "op": "choose_cards_apnap",
                        "players": [
                            "$target.current_controller.0"
                        ],
                        "predicate": {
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
                            "types_all": [],
                            "types_any": [],
                            "zones": [
                                "hand"
                            ]
                        },
                        "prompt": "Choose the required card(s) to discard.",
                        "target": "$target.current_controller.0",
                        "then": "discard",
                        "zone": "hand"
                    }) =>
                    Operation::ChooseCardsApnap { selection: ApnapSelection {
                        players: RecipientRef::TargetController { slot: 0 }, zone: ApnapZone::Hand,
                        predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                        count: 1, count_expr: None, alternative_discard: None, minimum: None,
                        hidden: true, action: ApnapAction::Discard,
                    }},
                (Some("paid"), Some("surveil")) if !announced
                    && ctx.has_capability("library.surveil.fixed_controller")
                    && mechanics == &serde_json::json!(["surveil"])
                    && effect == &serde_json::json!({"op":"surveil","player":"$controller","count":2}) =>
                    Operation::Library { instruction: LibraryInstruction::Surveil { count: 2 } },
                (Some("paid"), Some("create_token")) if !announced
                    && has_all_caps(ctx, &["token.ability.fixed_lander","token.creation.fixed_definition"])
                    && mechanics == &serde_json::json!(["cr-111-tokens"])
                    && effect.get("controller").and_then(Value::as_str) == Some("$controller")
                    && effect.get("quantity").and_then(as_u16) == Some(1)
                    && effect.pointer("/characteristics/activated_ability_profile").and_then(Value::as_str)
                        == Some("two_tap_sac_basic_land_search_v1") =>
                    (hooks.lower_instruction)(
                        &ctx.with_instruction_child(InstructionBranch::Then, 0), effect, targets, derivatives,
                    )?,
                _ => return Err(fail()),
            };
            let effect = Box::new(child);
            if str_field(follow, "when") == Some("paid") {
                CounterPaymentResult::Paid { effect }
            } else {
                CounterPaymentResult::Always { effect }
            }
        }
        _ => return Err(fail()),
    };
    let operation = Operation::CounterUnlessPaidAmount { target: 0, amount, result: Some(result) };
    operation.validate().map_err(|e| err(e.detail))?;
    Ok(operation)
}

pub fn lower_counter_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("counter_destination") || map.contains_key("counter_payment_followup") {
        return lower_counter_payment_result(ctx, map, targets, derivatives, hooks);
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "counter_unless_pay requires a V6 resolving spell or ability targeting a spell",
        ));
    }
    let spell_source = is_spell_source(ctx);
    if !spell_source {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
    }
    let hand_counter = is_event_zone(ctx, "activate", "hand")
        && has_all_caps(ctx, &["activation.source_zone_change.fixed",
            "stack.counter.effect","stack.counter.controller_payment","target.revalidate_resolution"])
        && ctx.instruction_child_depth == 0 && ctx.current_instruction_index == Some(0)
        && require_ability(ctx)?.effects.len() == 1
        && require_ability(ctx)?.cost_schema.as_ref().is_some_and(|cost|
            cost.get("discard_source").and_then(Value::as_bool) == Some(true))
        && map.get("schema_version").and_then(as_u16) == Some(2)
        && str_field(map, "stack") == Some("$target.0")
        && str_field(map, "player") == Some("$target.current_controller.0")
        && matches!(targets, [TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None }]);
    let first_target_ok = match targets.first() {
        Some(TargetRequirement::StackSpell { exclude_self, .. }) => {
            !spell_source || *exclude_self
        }
        _ => hand_counter,
    };
    let is_group_clause_0 = str_field(map, "stack")
        == Some(counterspell::TARGET_GROUP_CLAUSE_0_BINDING)
        && str_field(map, "player")
            == Some(counterspell::TARGET_GROUP_CLAUSE_0_CONTROLLER_BINDING);
    let target_ok = if is_group_clause_0 {
        !targets.is_empty() && first_target_ok
    } else {
        targets.len() == 1 && first_target_ok
    };
    if !target_ok {
        return Err(err(
            "counter_unless_pay requires a V6 resolving spell or ability targeting a spell",
        ));
    }
    if map.get("schema_version").and_then(as_u16) == Some(2)
        && map.get("cost").and_then(|price| price.get("GENERIC")).is_some_and(Value::is_object)
    {
        use np_card_program::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
        let mut expected = serde_json::json!({
            "op": "counter_unless_pay", "schema_version": 2, "stack": "$target.0",
            "player": "$target.current_controller.0",
            "cost": {
                "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                "GENERIC": {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}
            }
        });
        let amount = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        let amount = if ctx.current_mode.is_some()
            && map["cost"]["GENERIC"] == serde_json::json!({
                "kind":"cast_x_effect_amount","schema_version":2,"coefficient":2
            })
        {
            expected["cost"]["GENERIC"] = map["cost"]["GENERIC"].clone();
            AmountExpr::Adjusted {
                expr: Box::new(amount),
                arithmetic: AmountArithmetic { multiplier: 2, ..Default::default() },
            }
        } else {
            amount
        };
        if !spell_source || targets.len() != 1 || expected.as_object() != Some(map)
            || !ctx.has_capability("stack.counter.controller_payment")
            || !ctx.has_capability("stack.counter.effect")
            || !ctx.has_capability("target.revalidate_resolution")
            || !ctx.has_capability("quantity_expression.declared_effect_amount")
        {
            return Err(err("announced X counter requires the exact target controller price"));
        }
        (hooks.require_announced_x)(ctx)?;
        return Ok(Operation::CounterUnlessPaidAmount {
            target: 0,
            result: None,
            amount,
        });
    }
    if map
        .get("cost")
        .and_then(|c| c.get("GENERIC"))
        .is_some_and(Value::is_object)
    {
        return counterspell::lower_counter_unless_pay_dynamic_cost(ctx.schema_version, map);
    }
    require_exact_keys(map, &["op", "cost", "player", "schema_version", "stack"])?;
    let binding_ok = (str_field(map, "stack") == Some(counterspell::TARGET_ZERO_BINDING)
        && str_field(map, "player") == Some(counterspell::TARGET_ZERO_CONTROLLER_BINDING))
        || is_group_clause_0;
    if as_u16(&map["schema_version"]) != Some(2) || !binding_ok {
        return Err(err(
            "counter_unless_pay must quote targeted spell's controller",
        ));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("counter_unless_pay cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err(
            "counter_unless_pay requires a positive generic mana price",
        ));
    }
    Ok(Operation::CounterUnlessPaid { target: 0, price })
}

pub fn lower_echo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("payment") {
        return echo_discard::lower(ctx, map, targets);
    }
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || !targets.is_empty()
        || !ctx.has_capability("trigger.keyword.echo.fixed_mana")
    {
        return Err(err(
            "echo_upkeep requires an untargeted controller upkeep trigger",
        ));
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

pub fn lower_extra_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("spell_color_history_version") || map.contains_key("extra_turn_end_step_loss_version") {
        return extra_turn::lower_extra_turn_tail(ctx, map, targets, derivatives, hooks);
    }
    match lower_extra_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            crate::control_stack_turns::extra_turn::lower_extra_turn_tail(ctx, map, targets, derivatives, hooks)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_extra_turn_base(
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
        return Err(err(
            "extra_turn requires sole announced player target on resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player", "source"])?;
    if str_field(map, "player") != Some("$target.0") || str_field(map, "source") != Some("$source")
    {
        return Err(err("extra_turn requires `$target.0` and `$source`"));
    }
    Ok(Operation::ExtraTurn {
        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
    })
}

pub fn lower_skip_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_skip_next_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            skip::lower_schedule_turn_skip(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_skip_next_turn_base(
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
        return Err(err(
            "schedule_turn_skip lacks its exact ordered controller body",
        ));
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
        return Err(err(
            "schedule_turn_skip requires exact controller next-turn count 1",
        ));
    }
    Ok(Operation::SkipNextTurn {
        recipient: RecipientRef::Controller,
    })
}

pub fn lower_grant_cast_permission(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    match lower_grant_cast_permission_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => land_plays::lower_additional_land_play(
            ctx,
            map,
            targets,
            derivatives,
            hooks,
        )
        .or_else(|_| {
            np_lower_cast_perms::cast_permissions::next_spell::lower_grant_cast_permission_extended(
                ctx,
                map,
                targets,
                derivatives,
                &outcome::require_admitted_source_frame,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_grant_cast_permission_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && map.contains_key("additional_land_plays") {
        return land_plays::lower_additional_land_play(ctx,map,targets,_derivatives,hooks);
    }
    Err(err("unsupported grant_cast_permission instruction shape"))
}

pub fn lower_add_one_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err(
            "add_one_mana requires schema version 6+ and no targets",
        ));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::AddOneMana)
}

pub fn fail_missing_variant(
    opcode: impl std::fmt::Display,
    variant: &str,
) -> LoweringResult<Operation> {
    Err(err(format!(
        "`{opcode}` requires missing native artifact variant `{variant}`"
    )))
}

pub fn lower_madness_cast_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("madness_cast_choice requires V6 and no targets"));
    }
    const ALLOWED_KEYS: &[&str] = &["op", "cost", "mana", "madness", "player", "schema_version"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "madness_cast_choice has unsupported field `{key}`"
            )));
        }
    }
    if let Some(player) = map.get("player") {
        if player.as_str() != Some("$controller") {
            return Err(err("madness_cast_choice requires `$controller` player"));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver) != Some(1) {
            return Err(err("madness_cast_choice requires schema_version 1"));
        }
    }
    let cost_map = match (map.get("cost"), map.get("mana"), map.get("madness")) {
        (Some(c), None, None) | (None, Some(c), None) => c
            .as_object()
            .ok_or_else(|| err("madness_cast_choice mana cost must be an object"))?,
        (None, None, Some(m)) => {
            let madness = m
                .as_object()
                .ok_or_else(|| err("madness_cast_choice `madness` descriptor must be an object"))?;
            if str_field(madness, "kind") != Some("madness") {
                return Err(err(
                    "madness_cast_choice requires `madness.kind == \"madness\"`",
                ));
            }
            if let Some(sv) = madness.get("schema_version") {
                if as_u16(sv) != Some(1) {
                    return Err(err("only ordinary fixed-mana Madness v1 is supported"));
                }
            }
            if let Some(extra) = madness.get("additional_costs") {
                let empty = extra.is_null() || extra.as_array().is_some_and(Vec::is_empty);
                if !empty {
                    return Err(err(
                        "only ordinary fixed-mana Madness without additional_costs is supported",
                    ));
                }
            }
            madness
                .get("mana_cost")
                .and_then(Value::as_object)
                .ok_or_else(|| err("madness_cast_choice requires non-null `madness.mana_cost`"))?
        }
        _ => {
            return Err(err(
                "madness_cast_choice requires exactly one of `cost`, `mana`, or `madness`",
            ));
        }
    };
    let mana = parse_mana_cost_map(cost_map)?;
    Ok(Operation::MadnessCastChoice { mana })
}

mod upkeep_alternative;
mod upkeep_units;
mod flexible_payment;

pub fn lower_optional_mana_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("affected_player_sacrifice_alternative") {
        return (hooks.lower_affected_sacrifice_alternative)(ctx, map, targets);
    }
    if map.contains_key("scheduled_upkeep_life_return") {
        return (hooks.lower_scheduled_upkeep_life_return)(ctx, map, targets);
    }
    if map.get("payment").and_then(|payment| payment.get("kind")).and_then(Value::as_str)
        == Some("life_gain_equal_life_draw")
    {
        return lower_life_gain_draw_payment(ctx, map, targets);
    }
    if str_field(map, "action") == Some("attacker_discard_draw") {
        return lower_attacker_discard_draw(ctx, map, targets);
    }
    if map.contains_key("alternative_mana_price") {
        return upkeep_alternative::lower(ctx, map, targets);
    }
    if map.get("payment").and_then(|cost| cost["kind"].as_str())
        .is_some_and(|kind| matches!(kind, "hybrid_mana" | "mana_life"))
    {
        return flexible_payment::lower(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("counter_payment") || map.get("upkeep_effect_cost").and_then(|cost| cost["kind"].as_str())
        == Some("opponent_life_gain")
    {
        return upkeep_units::lower(ctx, map, targets);
    }
    if map.contains_key("upkeep_effect_cost") {
        let ability=require_ability(ctx)?;
        let effect=serde_json::json!({"op":"offer_optional_mana_payment","player":"$controller",
            "schema_version":10,"source":"$source.zone_object",
            "upkeep_effect_cost":{"kind":"add_mana","schema_version":1,"color":"R","unit_amount":1}});
        let condition=serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]});
        if ctx.schema_version<6 || effect.as_object()!=Some(map) || !targets.is_empty()
            || ability.event!="step.begin" || ability.active_zone!="battlefield"
            || ability.event_condition.as_ref()!=Some(&condition) || ability.target_schema.is_some()
            || ability.effects.as_slice()!=[effect]
            || !["counter.producer.cumulative_upkeep_effect_costs","counter.producer.fixed_player_effect",
                "effect.choice.optional_fixed_mana_payment","mana.production.fixed_resolution",
                "trigger.source.fixed_maintenance"].into_iter().all(|cap|ability.has_capability(cap))
        {
            return Err(err("mana cumulative upkeep requires its exact upkeep choice and source"));
        }
        return Ok(Operation::CumulativeUpkeepAddMana {color:np_card_program::artifacts::ManaColor::Red});
    }
    if map.contains_key("cumulative_payment") {
        return (hooks.lower_cumulative_object_payment)(ctx, map, targets);
    }
    if map.contains_key("recover") {
        return lower_recover_payment(ctx, map, targets);
    }
    if map.contains_key("life_gain_counter_result_version") {
        return lower_life_gain_counter_payment(ctx, map, targets);
    }
    if is_event_zone(ctx, "creature.attacks", "battlefield")
        && ctx.has_capability("trigger.event.normalized_self_attack")
        && as_u16(map.get("schema_version").unwrap_or(&Value::Null)) == Some(2)
        && map.get("effects").and_then(Value::as_array).is_some_and(Vec::is_empty)
        && map.get("declined_effects").and_then(Value::as_array).is_some_and(|effects| {
            effects.first().and_then(Value::as_object).and_then(|op| str_field(op, "op")) == Some("damage")
        })
    {
        return lower_self_attack_damage_unless_pay(ctx, map, targets);
    }
    if as_u16(map.get("schema_version").unwrap_or(&Value::Null)) == Some(14)
        && str_field(map, "player") == Some("$context.player")
        && ctx.has_capability("choice.affected_player.fixed_sacrifice")
    {
        return lower_cast_player_sacrifice_unless_pay(ctx, map, targets);
    }
    if as_u16(map.get("schema_version").unwrap_or(&Value::Null)) == Some(2)
        && map.get("effects").and_then(Value::as_array).is_some_and(Vec::is_empty)
        && map.contains_key("declined_effects")
        && (ctx.has_capability("effect.choice.target_player_fixed_life_decline")
            || ctx.has_capability("keyword_action.blight.fixed"))
        && map.get("payment").and_then(Value::as_object).is_some_and(|payment| {
            matches!(str_field(payment, "kind"), Some("life" | "blight"))
        })
    {
        return lower_decline_only_nonmana_payment(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("opponent_event_mana_payment_version") || map.contains_key("beneficiary") {
        return lower_opponent_event_payment(ctx, map, targets, derivatives, hooks);
    }
    if let Some(op) =
        (hooks.try_lower_unconditional_source_sacrifice)(ctx, map, targets)?
    {
        return Ok(op);
    }
    if ctx.schema_version >= 6 && matches!(targets, [TargetRequirement::SingleTargetSpell])
        && serde_json::json!({
            "op":"offer_optional_mana_payment","player":"$target.current_controller.0",
            "stack":"$target.0","schema_version":15,
            "cost":{"B":0,"C":0,"G":0,"GENERIC":2,"R":0,"U":0,"W":0},
            "declined_effects":[{"op":"retarget_stack_item","stack":"$target.0",
                "mandatory_single_stack_target_change":1}]
        }).as_object() == Some(map)
    {
        return Ok(Operation::OfferOptionalManaPayment {
            payer: np_card_program::artifacts::RecipientRef::TargetController { slot: 0 },
            price: np_card_program::artifacts::ManaCost { generic: 2, colored: [0; 6] },
            then_body: vec![],
            else_body: vec![Operation::ChangeSingleSpellTarget],
        });
    }
    match lower_optional_mana_payment_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(base_err) => {
            let is_non_mana_payment = map
                .get("payment")
                .and_then(Value::as_object)
                .and_then(|p| str_field(p, "kind"))
                .is_some_and(|k| k != "mana");
            let has_source = map.contains_key("source");
            if !is_non_mana_payment && !has_source {
                return Err(base_err);
            }
            (hooks.lower_offer_optional_source_sacrifice)(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| {
                (hooks.lower_offer_optional_payment_w7)(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
        }
    }
}

#[cfg(any())]
fn _deferred_lower_cumulative_object_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::zone_moves::sacrifice_sacrifice_opt::{
        parse_cumulative_payment, CumulativePaymentKind,
    };
    use np_lower_queries::predicates::lower_object_predicate_ext;

    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map) || !targets.is_empty()
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}))
        || !has_all_caps(ctx, &["cost.object.repeated_resolution",
            "counter.producer.cumulative_upkeep_fixed_objects", "trigger.source.fixed_maintenance",
            "zone.change.destination_replacement"])
    {
        return Err(err("object upkeep requires its exact battlefield controller upkeep trigger"));
    }
    let spec = parse_cumulative_payment(ctx.schema_version, map)?;
    let amount = u16::try_from(spec.amount).map_err(|_| err("object upkeep price exceeds u16"))?;
    let (zone, capability) = match spec.kind {
        CumulativePaymentKind::Sacrifice => (Zone::Battlefield, "choice.affected_player.fixed_sacrifice"),
        CumulativePaymentKind::Discard => (Zone::Hand, "choice.affected_player.fixed_discard"),
    };
    if !ctx.has_capability(capability) || spec.predicate.get("zones") != Some(&serde_json::json!([zone])) {
        return Err(err("object upkeep lacks its exact payment zone or capability"));
    }
    let predicate = lower_object_predicate_ext(&spec.predicate, Some(&[zone]),
        None, None, ctx.schema_version, true, true, true)?;
    let cost_per_counter = match spec.kind {
        CumulativePaymentKind::Sacrifice => OptionalPaymentCost::Sacrifice { predicate, amount },
        CumulativePaymentKind::Discard => OptionalPaymentCost::Discard { predicate, amount },
    };
    let operation = Operation::CumulativeUpkeepObjects { cost_per_counter };
    operation.validate().map_err(|error| err(error.to_string()))?;
    Ok(operation)
}

fn lower_life_gain_draw_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map)
        || !is_event_zone(ctx, "life.gained", "battlefield")
        || !targets.is_empty() || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || !ability.modes.is_empty() || ability.trigger_limit.is_some()
        || ability.event_condition != Some(json!({"field":"player","op":"eq","value":"$source.controller"}))
        || json!({
            "op":"offer_optional_mana_payment", "payment":{"amount":"$context.amount","kind":"life_gain_equal_life_draw"},
            "player":"$controller","schema_version":20,
        }).as_object() != Some(map)
        || !has_all_caps(ctx, &["effect.choice.life_gain_amount_life_draw", "trigger.effect.fixed_event",
            "trigger.event.normalized_life_gain", "trigger.placement.apnap", "zone.draw.library_to_hand"])
    {
        return Err(err("life payment and draw require the controller's exact gain receipt"));
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::PayLifeFromGain,
        mandatory: false,
        then_body: vec![Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }],
        else_body: vec![],
    })
}

fn lower_attacker_discard_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use serde_json::json;

    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map)
        || !is_event_zone(ctx, "combat.player_attacked", "battlefield")
        || !targets.is_empty() || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || !ability.modes.is_empty() || ability.trigger_limit.is_some()
        || ability.event_condition != Some(json!({
            "field": "source_attached_player", "op": "eq", "value": "$context.defender",
        }))
        || json!({
            "op": "offer_optional_mana_payment", "action": "attacker_discard_draw",
            "player": "$context.player", "schema_version": 41,
        }).as_object() != Some(map)
        || !has_all_caps(ctx, &["choice.affected_player.fixed_discard", "trigger.effect.fixed_event",
            "trigger.event.direct_player_attack", "trigger.event.normalized_public_action",
            "trigger.placement.apnap", "zone.change.destination_replacement", "zone.draw.library_to_hand"])
    {
        return Err(err("attacker discard requires the exact attack on the enchanted player"));
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::AttackingPlayer,
        cost: OptionalPaymentCost::Discard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                known_to_actor: Some(true),
                ..ObjectPredicate::default()
            },
            amount: 1,
        },
        mandatory: false,
        then_body: vec![Operation::DrawFor { amount: 1, recipient: RecipientRef::AttackingPlayer }],
        else_body: vec![],
    })
}

fn exact_payment_frame(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> bool {
    ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(0)
        && ctx.current_mode.is_none() && ctx.instruction_child_depth == 0
        && str_field(map, "op") == Some("offer_optional_mana_payment")
        && ctx.has_capability("effect.choice.optional_fixed_mana_payment")
        && ctx.current_ability.is_some_and(|ability| {
            ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
        })
}

fn lower_decline_only_nonmana_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::CardType;
    use np_card_program::artifacts::object_predicate::ControllerRelation;
    use np_lower_queries::predicates::lower_object_predicate_ext;

    require_exact_keys(map, &["op", "player", "payment", "effects", "declined_effects", "schema_version"])?;
    if !exact_payment_frame(ctx, map) {
        return Err(err("decline-only nonmana payment requires its exact resolving ability"));
    }
    let payment = map["payment"].as_object().ok_or_else(|| err("expected a payment object"))?;
    require_exact_keys(payment, &["kind", "amount", "predicate", "requirements", "schema_version"])?;
    let amount = as_u16(&payment["amount"]).filter(|amount| *amount > 0)
        .ok_or_else(|| err("payment amount must be positive"))?;
    if !payment["requirements"].is_null() {
        return Err(err("nonmana payment must not include mana requirements"));
    }
    let [declined] = req_array(map, "declined_effects")?.as_slice() else {
        return Err(err("decline-only payment requires one declined result"));
    };
    let child = declined.as_object().ok_or_else(|| err("expected a declined result object"))?;
    let ability = require_ability(ctx)?;
    let (payer, cost) = match (str_field(payment, "kind"), as_u16(&payment["schema_version"])) {
        (Some("life"), Some(2)) if is_spell_source(ctx)
            && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
            && str_field(map, "player") == Some("$target.0")
            && payment["predicate"].is_null()
            && has_all_caps(ctx, &["effect.choice.target_player_fixed_life_decline",
                "target.revalidate_resolution", "zone.discard.whole_hand"])
            && declined == &serde_json::json!({
                "op":"discard_whole_hands", "players":["$target.0"], "actor":"$controller"
            }) => (RecipientRef::AnnouncedTarget { slot: 0 }, OptionalPaymentCost::PayLife { amount }),
        (Some("blight"), Some(9)) if is_event_zone(ctx, "step.begin", "battlefield")
            && targets.is_empty() && str_field(map, "player") == Some("$controller")
            && has_all_caps(ctx, &["keyword_action.blight.fixed", "life.change.effect"])
            && ability.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"main"},
                {"field":"phase","op":"eq","value":"precombat_main"}
            ]}))
            && exact_keys(child, &["op", "player", "amount"])
            && str_field(child, "op") == Some("lose_life")
            && str_field(child, "player") == Some("$controller")
            && child["amount"].as_u64().is_some_and(|loss| loss > 0 && loss <= u64::from(u32::MAX)) =>
        {
            let predicate = lower_object_predicate_ext(&payment["predicate"], Some(&[Zone::Battlefield]),
                None, None, ctx.schema_version, true, true, true)?;
            if predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, known_to_actor: Some(true),
                ..ObjectPredicate::default()
            }) {
                return Err(err("blight payment must choose a creature the payer controls"));
            }
            (RecipientRef::Controller, OptionalPaymentCost::Blight { predicate, amount })
        }
        _ => return Err(err("decline-only payment has an unsupported payer, price, or result")),
    };
    let else_body = lower_child_ops(ctx, InstructionBranch::Else, std::slice::from_ref(declined),
        targets, derivatives, 1, hooks)?;
    let operation = Operation::OfferOptionalPayment {
        payer, cost, mandatory: false, then_body: Vec::new(), else_body,
    };
    operation.validate().map_err(|e| err(e.to_string()))?;
    Ok(operation)
}

fn fixed_optional_mana_price(map: &Map<String, Value>) -> LoweringResult<np_card_program::artifacts::ManaCost> {
    let payment = map["payment"].as_object().ok_or_else(|| err("expected a mana payment object"))?;
    require_exact_keys(payment, &["kind", "amount", "predicate", "requirements", "schema_version"])?;
    if str_field(payment, "kind") != Some("mana")
        || as_u16(&payment["schema_version"]) != Some(2)
        || as_u16(&payment["amount"]) != Some(1)
        || !payment["predicate"].is_null() || payment["requirements"] != map["cost"]
    {
        return Err(err("optional payment requires matching fixed mana requirements"));
    }
    let price = parse_mana_cost_map(map["cost"].as_object().ok_or_else(|| err("expected mana cost"))?)?;
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("optional payment requires positive fixed mana"));
    }
    Ok(price)
}

fn lower_self_attack_damage_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op","player","payment","cost","effects","schema_version","declined_effects"])?;
    let ability = require_ability(ctx)?;
    if !exact_payment_frame(ctx, map) || !targets.is_empty()
        || !is_event_zone(ctx, "creature.attacks", "battlefield")
        || ability.event_condition.as_ref() != Some(&serde_json::json!({
            "field":"card","op":"eq","value":"$source.ref"
        }))
        || str_field(map, "player") != Some("$controller")
        || !has_all_caps(ctx, &["damage.amount.positive", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "trigger.event.normalized_self_attack"])
    {
        return Err(err("declined damage requires the exact attacking source and its ability controller"));
    }
    let [child] = req_array(map, "declined_effects")?.as_slice() else {
        return Err(err("expected one declined damage instruction"));
    };
    let child = child.as_object().ok_or_else(|| err("expected declined damage object"))?;
    require_exact_keys(child, &["op","amount","source","target"])?;
    if str_field(child, "op") != Some("damage") || str_field(child, "source") != Some("$source")
        || str_field(child, "target") != Some("$controller")
    {
        return Err(err("declined damage must be from the source to the ability controller"));
    }
    let amount = req_positive_u32(child, "amount")?;
    Ok(Operation::OfferOptionalManaPayment {
        payer: RecipientRef::Controller, price: fixed_optional_mana_price(map)?,
        then_body: vec![],
        else_body: vec![Operation::DamageTo { amount, recipient: RecipientRef::Controller }],
    })
}

fn lower_life_gain_counter_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::CounterKind;
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use np_lower_targets::targets::is_creature_target_list;

    require_exact_keys(map, &["op","player","payment","cost","effects","schema_version",
        "life_gain_counter_result_version"])?;
    let ability = require_ability(ctx)?;
    let condition = serde_json::json!({"field":"player","op":"eq","value":"$source.controller"});
    let placement = serde_json::json!({
        "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},
        "card":"$target.0","counter":"+1/+1","op":"place_counters","source":"$source"
    });
    if !exact_payment_frame(ctx, map)
        || !is_event_zone(ctx, "life.gained", "battlefield") || !is_creature_target_list(targets)
        || ability.event_condition.as_ref() != Some(&condition)
        || as_u16(&map["schema_version"]) != Some(2)
        || as_u16(&map["life_gain_counter_result_version"]) != Some(1)
        || str_field(map, "player") != Some("$controller")
        || !has_all_caps(ctx, &["counter.producer.fixed_event_trigger", "counter.producer.fixed_effect",
            "quantity_expression.scalar_effect_amount", "target.revalidate_resolution",
            "trigger.event.normalized_life_gain"])
        || req_array(map, "effects")?.as_slice() != [placement]
    {
        return Err(err("life gain payment must place the committed gained amount on the announced creature"));
    }
    Ok(Operation::OfferOptionalManaPayment {
        payer: RecipientRef::Controller,
        price: fixed_optional_mana_price(map)?,
        then_body: vec![Operation::AddCountersAmount { target: 0, kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        }],
        else_body: vec![],
    })
}

fn lower_cast_player_sacrifice_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{ApnapAction, ApnapSelection, ApnapZone};
    use np_lower_queries::predicates::lower_object_predicate_ext;

    require_exact_keys(map, &["op", "player", "payment", "cost", "effects", "declined_effects", "schema_version"])?;
    let ability = require_ability(ctx)?;
    let condition = ability.event_condition.as_ref();
    let opponent = serde_json::json!({"field":"controller","op":"ne","value":"$source.controller"});
    let creature = serde_json::json!({"field":"types","op":"contains_any","value":["creature"]});
    if !exact_payment_frame(ctx, map)
        || !is_event_zone(ctx, "spell.cast", "battlefield") || !targets.is_empty()
        || !has_all_caps(ctx, &["choice.affected_player.fixed_sacrifice",
            "trigger.event.normalized_spell_cast", "zone.change.destination_replacement"])
        || !matches!(condition, Some(value) if value == &opponent || value == &creature)
        || str_field(map, "player") != Some("$context.player")
        || !req_array(map, "effects")?.is_empty()
    {
        return Err(err("cast payment requires its exact qualifying caster"));
    }
    let price = fixed_optional_mana_price(map)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err("cast payment requires positive generic mana"));
    }
    let [declined] = req_array(map, "declined_effects")?.as_slice() else {
        return Err(err("cast payment requires one declined result"));
    };
    let child = declined.as_object().ok_or_else(|| err("expected a declined result object"))?;
    require_exact_keys(child, &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"])?;
    if str_field(child, "op") != Some("choose_cards_apnap")
        || str_field(child, "actor") != Some("$controller")
        || child["players"] != serde_json::json!(["$context.player"])
        || as_u16(&child["count"]) != Some(1)
        || str_field(child, "zone") != Some("battlefield")
        || str_field(child, "then") != Some("sacrifice")
        || !child["prompt"].is_string()
        || child["predicate"].get("zones") != Some(&serde_json::json!(["battlefield"]))
    {
        return Err(err("declined cast payment must ask the original caster to sacrifice one permanent"));
    }
    let predicate = lower_object_predicate_ext(&child["predicate"], Some(&[Zone::Battlefield]),
        None, None, ctx.schema_version, true, true, true)?;
    if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() }) {
        return Err(err("cast payment decline requires an unfiltered permanent"));
    }
    let selection = ApnapSelection {
        players: RecipientRef::ContextPlayer, zone: ApnapZone::Battlefield, predicate,
        count: 1, count_expr: None, alternative_discard: None, minimum: None, hidden: false,
        action: ApnapAction::Sacrifice,
    };
    let operation = Operation::OfferOptionalManaPayment {
        payer: RecipientRef::ContextPlayer, price,
        then_body: Vec::new(), else_body: vec![Operation::ChooseCardsApnap { selection }],
    };
    operation.validate().map_err(|e| err(e.to_string()))?;
    Ok(operation)
}

/// Recover offers payment even when another trigger has
/// already moved this incarnation. Only the matching graveyard source moves.
fn lower_recover_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "creature.dies", "graveyard")
        || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some()
        || ctx.instruction_child_depth != 0
        || ability.effects.len() != 1
        || !targets.is_empty()
        || ability.event_condition.as_ref()
            != Some(&serde_json::json!({"field":"owner","op":"eq","value":"$source.owner"}))
        || !ctx.has_capability("zone.move.recover_source")
        || !ctx.has_capability("zone.change.destination_replacement")
        || !ctx.has_capability("effect.choice.optional_fixed_mana_payment")
        || !ctx.has_capability("trigger.event.normalized_zone_change")
        || str_field(map, "op") != Some("offer_optional_mana_payment")
        || str_field(map, "player") != Some("$controller")
        || map.get("schema_version").and_then(as_u16) != Some(12)
    {
        return Err(err("recover requires an untargeted owner death trigger in the graveyard"));
    }
    let recover = map.get("recover").and_then(Value::as_object)
        .ok_or_else(|| err("recover must be an object"))?;
    require_exact_keys(recover, &["kind", "payment", "schema_version"])?;
    let payment = recover["payment"].as_object()
        .ok_or_else(|| err("recover payment must be an object"))?;
    let then_body = vec![Operation::MoveSourceToOwnerZone { destination: Zone::Hand, position: None }];
    let else_body = vec![Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }];
    match (str_field(recover, "kind"), as_u16(&recover["schema_version"])) {
        (Some("recover_fixed_mana"), Some(1)) if ctx.has_capability("keyword.recover.fixed_mana") => {
            require_exact_keys(map, &["op", "cost", "player", "recover", "schema_version"])?;
            require_exact_keys(payment, &["kind", "amount", "schema_version", "predicate", "requirements"])?;
            if str_field(payment, "kind") != Some("mana")
                || as_u16(&payment["schema_version"]) != Some(2)
                || as_u16(&payment["amount"]) != Some(1)
                || !payment["predicate"].is_null()
                || payment["requirements"] != map["cost"]
            {
                return Err(err("recover requires matching fixed mana requirements"));
            }
            let price = parse_mana_cost_map(map["cost"].as_object()
                .ok_or_else(|| err("recover requires a mana cost"))?)?;
            if price.generic == 0 && price.colored == [0; 6] {
                return Err(err("recover requires a nonzero fixed mana cost"));
            }
            Ok(Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller, price, then_body, else_body,
            })
        }
        (Some("recover_half_current_life"), Some(2))
            if ctx.has_capability("keyword.recover.half_current_life")
                && ctx.has_capability("cost.life.half_current_resolution") => {
            require_exact_keys(map, &["op", "player", "recover", "schema_version"])?;
            if recover["payment"] != serde_json::json!({
                "kind":"half_current_payer_life", "schema_version":1,
                "quantity":{"kind":"half_quantity","divisor":2,"rounding":"up","schema_version":1}
            }) {
                return Err(err("recover life payment must be half current payer life rounded up"));
            }
            Ok(Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayHalfCurrentLifeRoundedUp,
                mandatory: false, then_body, else_body,
            })
        }
        _ => Err(err("unsupported recover payment")),
    }
}

/// A spell's caster and a card's drawer are event players. For an
/// attacking creature the payment instead belongs to its controller.
fn lower_opponent_event_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &[
        "op", "player", "beneficiary", "schema_version", "opponent_event_mana_payment_version",
        "payment", "cost", "effects", "declined_effects",
    ])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || ability.effects.len() != 1
        || !targets.is_empty()
        || ability.active_zone != "battlefield"
        || !ctx.has_capability("effect.choice.opponent_event_fixed_mana_payment")
        || !ctx.has_capability("effect.choice.optional_fixed_mana_payment")
        || str_field(map, "op") != Some("offer_optional_mana_payment")
        || str_field(map, "beneficiary") != Some("$controller")
        || as_u16(&map["schema_version"]) != Some(2)
        || !req_array(map, "effects")?.is_empty()
    {
        return Err(err("expected a single untargeted opponent event payment"));
    }
    let version = as_u16(&map["opponent_event_mana_payment_version"]);
    let payer = match (ability.event.as_str(), str_field(map, "player"), version) {
        ("spell.cast", Some("$context.controller"), Some(1))
        | ("card.drawn", Some("$context.player"), Some(1)) => RecipientRef::ContextPlayer,
        ("creature.attacks", Some("$event.attack_creature_controller"), Some(3)) => {
            RecipientRef::OccurrenceController
        }
        _ => return Err(err("opponent event payment has no matching event payer")),
    };
    let condition = ability.event_condition.as_ref()
        .ok_or_else(|| err("missing opponent event condition"))?;
    let field = if ability.event == "card.drawn" { "player" } else { "controller" };
    let opposing = serde_json::json!({"field":field,"op":"ne","value":"$source.controller"});
    let creature = serde_json::json!({"field":"types","op":"contains_any","value":["creature"]});
    let valid_condition = match ability.event.as_str() {
        "spell.cast" => condition == &opposing
            || condition == &serde_json::json!({"all":[opposing,creature]})
            || condition == &serde_json::json!({"all":[opposing,{"not":creature}]}),
        "card.drawn" => condition == &opposing,
        "creature.attacks" => condition == &serde_json::json!({"all":[opposing,
            {"field":"defending_player","op":"eq","value":"$source.controller"}]}),
        _ => false,
    };
    if !valid_condition {
        return Err(err("opponent event payment requires an authenticated opponent condition"));
    }
    let payment = map["payment"].as_object().ok_or_else(|| err("expected mana payment"))?;
    require_exact_keys(payment, &["amount", "kind", "predicate", "requirements", "schema_version"])?;
    if as_u16(&payment["schema_version"]) != Some(2)
        || str_field(payment, "kind") != Some("mana")
        || as_u16(&payment["amount"]) != Some(1)
        || !payment["predicate"].is_null()
        || payment["requirements"] != map["cost"]
    {
        return Err(err("opponent event payment requires identical fixed mana costs"));
    }
    let price = parse_mana_cost_map(map["cost"].as_object().ok_or_else(|| err("expected mana cost"))?)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err("opponent event payment requires a positive generic cost"));
    }
    let [child] = req_array(map, "declined_effects")?.as_slice() else {
        return Err(err("expected one declined opponent payment effect"));
    };
    let child_map = child.as_object().ok_or_else(|| err("expected declined effect object"))?;
    let declined = match (ability.event.as_str(), str_field(child_map, "op")) {
        ("spell.cast", Some("offer_draw")) if ctx.has_capability("zone.draw.library_to_hand")
            && child == &serde_json::json!({"op":"offer_draw","player":"$controller",
                "drawer":"$controller","count":1,"private":true}) => {
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Draw { amount: 1 }],
                },
            }
        }
        ("spell.cast", Some("lose_life")) if ctx.has_capability("life.change.effect")
            && str_field(child_map, "player") == Some("$context.controller") => {
            require_exact_keys(child_map, &["op","player","amount"])?;
            let mut loss = child.clone();
            loss["player"] = Value::from("$context.player");
            (hooks.lower_instruction)(
                &ctx.with_instruction_child(InstructionBranch::Else, 0), &loss, targets, derivatives,
            )?
        }
        ("card.drawn" | "creature.attacks", Some("create_token"))
            if ctx.has_capability("token.creation.fixed_definition")
                && str_field(child_map, "controller") == Some("$controller")
                && child_map.get("quantity").and_then(as_u16) == Some(1) => {
            (hooks.lower_instruction)(
                &ctx.with_instruction_child(InstructionBranch::Else, 0), child, targets, derivatives,
            )?
        }
        _ => return Err(err("unsupported declined opponent payment effect")),
    };
    Ok(Operation::OfferOptionalManaPayment {
        payer,
        price,
        then_body: Vec::new(),
        else_body: vec![declined],
    })
}

fn lower_optional_mana_payment_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_mana_payment requires schema version 6+",
        ));
    }
    match map.get("target_value_energy").and_then(Value::as_str) {
        Some("gain_control") => return (hooks.lower_target_value_energy_control)(ctx, map, targets),
        Some("reanimate") => return (hooks.lower_target_value_energy_reanimation)(ctx, map, targets),
        _ => {}
    }
    if map.contains_key("action") {
        return lower_commander_learn(map);
    }
    let payment_price = if let Some(payment_val) = map.get("payment") {
        let payment = payment_val
            .as_object()
            .ok_or_else(|| err("offer_optional_mana_payment `payment` must be an object"))?;
        if str_field(payment, "kind") != Some("mana") {
            return (hooks.lower_offer_optional_payment)(ctx, map, targets, derivatives);
        }
        let reqs = payment
            .get("requirements")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err("offer_optional_mana_payment mana `payment.requirements` must be an object")
            })?;
        Some(parse_mana_cost_map(reqs)?)
    } else {
        None
    };
    if map.contains_key("source") {
        return (hooks.lower_source_sacrifice_optional_payment)(
            ctx.schema_version,
            map,
            targets,
        );
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "player",
        "cost",
        "payment",
        "effects",
        "then_body",
        "else_body",
        "else_effects",
        "declined_effects",
        "reflexive_program",
        "schema_version",
        "kind",
        "reason",
        "role",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported field `{key}`"
            )));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if !matches!(as_u16(ver), Some(1 | 2 | 4 | 14)) {
            return Err(err(
                "offer_optional_mana_payment has unsupported schema_version",
            ));
        }
    }
    let payer = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.current_controller.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target controller requires one target",
                ));
            }
            RecipientRef::TargetController { slot: 0 }
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target payer requires one target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported player {other:?}"
            )));
        }
    };
    let price = match (map.get("cost"), payment_price) {
        (Some(cost_val), None) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            parse_mana_cost_map(cost_map)?
        }
        (None, Some(pay_price)) => pay_price,
        (Some(cost_val), Some(pay_price)) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            let cost_price = parse_mana_cost_map(cost_map)?;
            if cost_price != pay_price {
                return Err(err(
                    "offer_optional_mana_payment `cost` does not match `payment.requirements`",
                ));
            }
            cost_price
        }
        (None, None) => {
            return Err(err(
                "offer_optional_mana_payment requires `cost` or mana `payment.requirements`",
            ));
        }
    };
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("offer_optional_mana_payment cost must be non-zero"));
    }
    let reflexive_op = if let Some(reflexive_val) = map.get("reflexive_program") {
        let reflexive_map = reflexive_val.as_object().ok_or_else(|| {
            err("offer_optional_mana_payment `reflexive_program` must be an object")
        })?;
        Some(np_lower_triggers::reflexive::parse_reflexive_program_v4(
            ctx,
            reflexive_map,
            targets,
            derivatives,
            hooks.lower_targets,
            np_lower_attachments::linked_exile::is_paired_source_departure_return,
            hooks.lower_instruction_with_groups,
        )?)
    } else {
        None
    };
    let mut then_body = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => {
            let then_items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_mana_payment body must be an array"))?;
            if then_items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(
                    ctx,
                    InstructionBranch::Then,
                    then_items,
                    targets,
                    derivatives,
                    1,
                    hooks,
                )?
            }
        }
        (None, None) if reflexive_op.is_some() => Vec::with_capacity(1),
        _ => {
            return Err(err(
                "offer_optional_mana_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if let Some(op) = reflexive_op {
        then_body.push(op);
    }
    let else_body = match (
        map.get("else_body"),
        map.get("else_effects"),
        map.get("declined_effects"),
    ) {
        (None, None, None) => Vec::new(),
        (Some(a), None, None) | (None, Some(a), None) | (None, None, Some(a)) => {
            let items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_mana_payment else body must be an array"))?;
            if items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1, hooks)?
            }
        }
        _ => {
            return Err(err(
                "offer_optional_mana_payment accepts at most one of `else_body`, `else_effects`, or `declined_effects`",
            ));
        }
    };
    if then_body.is_empty() && else_body.is_empty() {
        return Err(err(
            "offer_optional_mana_payment requires a non-empty then or else body",
        ));
    }
    Ok(Operation::OfferOptionalManaPayment {
        payer,
        price,
        then_body,
        else_body,
    })
}

fn lower_commander_learn(map: &Map<String, Value>) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "action", "player", "rules_scope", "schema_version"])?;
    if str_field(map, "action") != Some("learn") {
        return Err(err(
            "offer_optional_mana_payment only supports `action == \"learn\"`",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "commander learn action requires `$controller` player",
        ));
    }
    if str_field(map, "rules_scope") != Some("commander") {
        return Err(err(
            "learn action requires `rules_scope == \"commander\"`",
        ));
    }
    if as_u16(&map["schema_version"]) != Some(5) {
        return Err(err("commander learn action requires schema_version 5"));
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::Discard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            amount: 1,
        },
        then_body: vec![Operation::Draw { amount: 1 }],
        else_body: Vec::new(),
        mandatory: false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::quantity::{
        EffectiveStat, NumericComparison, PublicCondition,
    };
    use serde_json::json;

    fn make_spell_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Spell".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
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

    #[test]
    #[ignore = "requires full np-lowering::triggers::lower_trigger"]
    fn combat_damage_dealer_draw_rejects_unbound_controller_or_damage_roles() {
        panic!("deferred to np-lowering integration test");
    }
    #[cfg(any())]
    fn _deferred_combat_damage_dealer_draw_rejects_unbound_controller_or_damage_roles() {
        let dealer = json!({"kind":"damage_dealer_controller_information","schema_version":1});
        let effect = json!({
            "op":"offer_draw","drawer":dealer,"player":dealer,"count":1,
            "private":true,"event_optional_draw_version":3
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.active_zone = "battlefield".into();
        ability.event = "damage.dealt".into();
        ability.destination = None;
        ability.capability_dependencies = vec![
            "resolution.event_player.damage_dealer_optional_draw".into(),
            "resolution.event_player.optional_draw".into(),
            "zone.draw.library_to_hand".into(),
        ];
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_offer_draw(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        for clauses in [
            json!([
                {"field":"source_types","op":"contains_any","value":["creature"]},
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"target","op":"ne","value":"$source.controller"}
            ]),
            json!([
                {"field":"source_subtypes","op":"contains_any","value":["sliver"]},
                {"field":"combat","op":"truthy","value":true},
                {"field":"target_kind","op":"eq","value":"player"}
            ]),
        ] {
            ability.event_condition = Some(json!({"all":clauses}));
            let ctx = LoweringContext::new(&record, &fixture_program, 6);
            assert!(matches!(crate::lowering::triggers::lower_trigger(&ctx, ability).unwrap(),
                Some(np_card_program::artifacts::AbilityKind::Triggered {
                    event: np_card_program::artifacts::TriggerEvent::DamageDealtFiltered {
                        filter, batch: false, limit: None, intervening: None,
                    },
                }) if filter.combat_dealer_characteristics().is_some()));
            assert_eq!(lower(ability).unwrap(), Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::OccurrenceController,
                    body: vec![Operation::DrawFor {
                        amount: 1, recipient: RecipientRef::OccurrenceController,
                    }],
                },
            });
            ability.effects[0]["player"] = json!("$context.target");
            assert!(lower(ability).is_err());
            ability.effects[0] = effect.clone();
            ability.event_condition.as_mut().unwrap()["all"][0]["value"] = json!([]);
            assert!(lower(ability).is_err());
        }
        ability.event_condition = Some(json!({
            "all":[{"field":"combat","op":"eq","value":false},
                   {"field":"target_kind","op":"eq","value":"player"}]
        }));
        assert!(lower(ability).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::sacrifice_sacrifice_opt hook"]
    fn cumulative_object_upkeep_rejects_wrong_scope_step_and_zone() {
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$controller","source":"$source.zone_object",
            "schema_version":7,"cumulative_payment":{"schema_version":1,"payment_per_age":{
                "kind":"sacrifice","amount":1,"requirements":null,"schema_version":2,
                "predicate":{
                    "colors_all":[],"colors_any":[],"controller":"$controller","exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":["land"],"types_any":[],"zones":["battlefield"]
                }
            }}
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.active_zone = "battlefield".into();
        ability.event = "step.begin".into();
        ability.event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}));
        ability.capability_dependencies = [
            "cost.object.repeated_resolution","counter.producer.cumulative_upkeep_fixed_objects",
            "effect.choice.optional_fixed_mana_payment","trigger.source.fixed_maintenance",
            "zone.change.destination_replacement","choice.affected_player.fixed_sacrifice",
        ].into_iter().map(str::to_owned).collect();
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(ability).unwrap(), Operation::CumulativeUpkeepObjects {
            cost_per_counter: OptionalPaymentCost::Sacrifice { amount:1, .. },
        }));
        ability.effects[0]["cumulative_payment"]["payment_per_age"]["predicate"]
            .as_object_mut().unwrap().remove("known_to_actor");
        assert!(lower(ability).is_err());
        ability.effects[0] = effect.clone();
        ability.effects[0]["cumulative_payment"]["payment_per_age"]["predicate"]["zones"] = json!(["graveyard"]);
        assert!(lower(ability).is_err());
        ability.effects[0] = effect.clone();
        ability.effects[0]["cumulative_payment"]["payment_per_age"]["predicate"]["controller"] = json!("opponent");
        assert!(lower(ability).is_err());
        ability.effects[0] = effect;
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("end_step");
        assert!(lower(ability).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn target_life_offer_lowers_only_the_bound_players_declined_discard() {
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$target.0","schema_version":2,
            "effects":[],"declined_effects":[{
                "op":"discard_whole_hands","actor":"$controller","players":["$target.0"]
            }],
            "payment":{"kind":"life","amount":7,"predicate":null,"requirements":null,"schema_version":2}
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        program.abilities[0].capability_dependencies = vec![
            "effect.choice.optional_fixed_mana_payment".into(),
            "effect.choice.target_player_fixed_life_decline".into(),
            "target.revalidate_resolution".into(),
            "zone.discard.whole_hand".into(),
        ];
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), targets, &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        let ability = &mut program.abilities[0];
        assert_eq!(lower(ability, &[TargetRequirement::Player]).unwrap(), Operation::OfferOptionalPayment {
            payer: RecipientRef::AnnouncedTarget { slot: 0 },
            cost: OptionalPaymentCost::PayLife { amount: 7 },
            mandatory: false, then_body: vec![],
            else_body: vec![Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 }, random_count: None,
            }],
        });
        assert!(lower(ability, &[TargetRequirement::Creature]).is_err());
        ability.effects[0]["declined_effects"][0]["players"] = json!(["$controller"]);
        assert!(lower(ability, &[TargetRequirement::Player]).is_err());
        ability.effects[0] = effect;
        ability.effects[0]["declined_effects"] = json!([]);
        assert!(lower(ability, &[TargetRequirement::Player]).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn declining_own_first_main_blight_pays_life_through_the_effect_branch() {
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$controller","schema_version":2,
            "effects":[],"declined_effects":[{"op":"lose_life","player":"$controller","amount":3}],
            "payment":{"kind":"blight","amount":2,"requirements":null,"schema_version":9,
                "predicate":{"zones":["battlefield"],"controller":"$controller",
                    "types_all":["creature"],"known_to_actor":true}}
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "step.begin".into();
        ability.active_zone = "battlefield".into();
        ability.event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"main"},
            {"field":"phase","op":"eq","value":"precombat_main"}
        ]}));
        ability.capability_dependencies = vec![
            "effect.choice.optional_fixed_mana_payment".into(),
            "keyword_action.blight.fixed".into(),
            "life.change.effect".into(),
        ];
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(ability).unwrap(), Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller, cost: OptionalPaymentCost::Blight { amount: 2, .. },
            mandatory: false, then_body, else_body,
        } if then_body.is_empty() && else_body.len() == 1));
        ability.effects[0]["payment"]["predicate"]["controller"] = json!("opponent");
        assert!(lower(ability).is_err());
        ability.effects[0] = effect;
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!("postcombat_main");
        assert!(lower(ability).is_err());
    }

    #[test]
    fn attack_payment_decline_keeps_the_attacking_source_and_ability_controller() {
        let mana = json!({"B":0,"C":0,"G":0,"GENERIC":2,"R":0,"U":0,"W":0});
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$controller","schema_version":2,
            "cost":mana,"effects":[],
            "payment":{"kind":"mana","amount":1,"predicate":null,"requirements":mana,"schema_version":2},
            "declined_effects":[{"op":"damage","source":"$source","target":"$controller","amount":3}]
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "creature.attacks".into();
        ability.active_zone = "battlefield".into();
        ability.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        ability.capability_dependencies = [
            "effect.choice.optional_fixed_mana_payment", "damage.amount.positive",
            "damage.result.player_life", "damage.source.stack_current_or_lki", "trigger.event.normalized_self_attack",
        ].into_iter().map(str::to_owned).collect();
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(ability).unwrap(), Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller, then_body, else_body, ..
        } if then_body.is_empty() && matches!(else_body.as_slice(), [
            Operation::DamageTo { amount: 3, recipient: RecipientRef::Controller }
        ])));
        ability.effects[0]["declined_effects"][0]["source"] = json!("$context.source");
        assert!(lower(ability).is_err());
        ability.effects[0] = effect;
        ability.event_condition = Some(json!({"field":"controller","op":"eq","value":"$source.controller"}));
        assert!(lower(ability).is_err());
    }

    #[test]
    fn life_gain_payment_uses_committed_amount_and_announced_creature() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let mana = json!({"B":0,"C":0,"G":0,"GENERIC":1,"R":0,"U":0,"W":1});
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$controller","schema_version":2,
            "life_gain_counter_result_version":1,"cost":mana,
            "payment":{"kind":"mana","amount":1,"predicate":null,"requirements":mana,"schema_version":2},
            "effects":[{"op":"place_counters","card":"$target.0","counter":"+1/+1","source":"$source",
                "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}}]
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "life.gained".into();
        ability.active_zone = "battlefield".into();
        ability.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        ability.capability_dependencies = [
            "effect.choice.optional_fixed_mana_payment", "counter.producer.fixed_event_trigger",
            "counter.producer.fixed_effect", "quantity_expression.scalar_effect_amount",
            "target.revalidate_resolution", "trigger.event.normalized_life_gain",
        ].into_iter().map(str::to_owned).collect();
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), targets, &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(ability, &[TargetRequirement::Creature]).unwrap(),
            Operation::OfferOptionalManaPayment { then_body, else_body, .. }
            if else_body.is_empty() && matches!(then_body.as_slice(), [Operation::AddCountersAmount {
                target: 0, amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), ..
            }])
        ));
        assert!(lower(ability, &[TargetRequirement::Player]).is_err());
        ability.effects[0]["effects"][0]["amount"]["coefficient"] = json!(2);
        assert!(lower(ability, &[TargetRequirement::Creature]).is_err());
        ability.effects[0] = effect;
        ability.event_condition.as_mut().unwrap()["op"] = json!("ne");
        assert!(lower(ability, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn qualifying_caster_owns_both_payment_and_declined_sacrifice() {
        let mana = json!({"B":0,"C":0,"G":0,"GENERIC":1,"R":0,"U":0,"W":0});
        let effect = json!({
            "op":"offer_optional_mana_payment","player":"$context.player","schema_version":14,
            "cost":mana,"effects":[],
            "payment":{"kind":"mana","amount":1,"predicate":null,"requirements":mana,"schema_version":2},
            "declined_effects":[{"op":"choose_cards_apnap","actor":"$controller","count":1,
                "players":["$context.player"],"predicate":{"zones":["battlefield"]},
                "prompt":"Choose the required permanent(s) to sacrifice.","then":"sacrifice","zone":"battlefield"}]
        });
        let (record, mut program) = make_spell_ctx_data(vec![effect.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "spell.cast".into();
        ability.active_zone = "battlefield".into();
        ability.capability_dependencies = vec![
            "effect.choice.optional_fixed_mana_payment".into(),
            "choice.affected_player.fixed_sacrifice".into(),
            "trigger.event.normalized_spell_cast".into(),
            "zone.change.destination_replacement".into(),
        ];
        let fixture_program = CardProgram::default();
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &fixture_program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_optional_mana_payment(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        for condition in [
            json!({"field":"controller","op":"ne","value":"$source.controller"}),
            json!({"field":"types","op":"contains_any","value":["creature"]}),
        ] {
            ability.event_condition = Some(condition);
            assert!(matches!(lower(ability).unwrap(), Operation::OfferOptionalManaPayment {
                payer: RecipientRef::ContextPlayer, then_body, else_body, ..
            } if then_body.is_empty() && matches!(else_body.as_slice(), [
                Operation::ChooseCardsApnap { selection }
            ] if selection.players == RecipientRef::ContextPlayer && selection.count == 1)));
            ability.effects[0]["declined_effects"][0]["players"] = json!(["$controller"]);
            assert!(lower(ability).is_err());
            ability.effects[0] = effect.clone();
            ability.effects[0]["payment"]["requirements"]["GENERIC"] = json!(2);
            assert!(lower(ability).is_err());
            ability.effects[0] = effect.clone();
        }
        ability.event_condition = None;
        assert!(lower(ability).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::helpers::require_announced_x hook"]
    fn announced_x_counter_binds_target_controller_and_rejects_changed_costs() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let node = json!({
            "op":"counter_unless_pay", "schema_version":2, "stack":"$target.0",
            "player":"$target.current_controller.0",
            "cost":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,
                "GENERIC":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}}
        });
        let (mut rec, mut prog) = make_spell_ctx_data(vec![node.clone()]);
        rec.mana_cost = Some("{X}{U}".into());
        prog.abilities[0].capability_dependencies = [
            "stack.counter.controller_payment", "stack.counter.effect",
            "target.revalidate_resolution", "quantity_expression.declared_effect_amount",
        ].into_iter().map(String::from).collect();
        let lower = |v: &Value, version, exclude_self| {
            let ctx = LoweringContext::new(&rec, &prog, version).for_ability(&prog.abilities[0]).unwrap();
            lower_counter_unless_pay(&ctx, v.as_object().unwrap(),
                &[TargetRequirement::StackSpell { exclude_self, predicate: None }], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(&node, 6, true).unwrap(), Operation::CounterUnlessPaidAmount {
            target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), result: None,
        }));
        assert!(lower(&node, 5, true).is_err());
        assert!(lower(&node, 6, false).is_err());
        for (pointer, value) in [
            ("/player", json!("$controller")), ("/stack", json!("$target.1")),
            ("/cost/U", json!(1)), ("/cost/GENERIC/coefficient", json!(2)),
        ] {
            let mut bad = node.clone();
            *bad.pointer_mut(pointer).unwrap() = value;
            assert!(lower(&bad, 6, true).is_err());
        }
    }

    fn creature_numeric_exists_op(
        characteristic: &str,
        comparison: &str,
        value: i32,
        exclude_ref: Value,
    ) -> Value {
        json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "condition": {
                "kind": "controller_creature_numeric_exists",
                "schema_version": 5,
                "amount": null,
                "counter_name": null,
                "quantity": null,
                "predicate": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "commander": null,
                    "controller": null,
                    "exclude_ref": exclude_ref,
                    "excluded_controllers": [],
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "keywords_none": [],
                    "known_to_actor": null,
                    "minimum_color_count": null,
                    "numeric_characteristic": {
                        "characteristic": characteristic,
                        "comparison": comparison,
                        "value": value
                    },
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            },
            "effects": [
                { "op": "draw", "player": "$controller", "count": 2, "private": true }
            ],
            "otherwise_effects": [
                { "op": "draw", "player": "$controller", "count": 1, "private": true }
            ],
            "mechanic_ids": [],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": []
        })
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn lower_conditional_lowers_controller_creature_numeric_exists_power_at_least() {
        let op = creature_numeric_exists_op("power", "at_least", 4, Value::Null);
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_conditional(&ctx, map, &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
            .expect("controller_creature_numeric_exists should lower on v6+");
        assert!(derivatives.is_empty());
        assert_eq!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerCreatureNumericExists {
                        characteristic: EffectiveStat::Power,
                        comparison: NumericComparison::AtLeast,
                        value: 4,
                        exclude_source: false,
                    }
                ),
                then_body: vec![Operation::Draw { amount: 2 }],
                else_body: vec![Operation::Draw { amount: 1 }],
            }
        );
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn lower_conditional_lowers_controller_creature_numeric_exists_toughness_at_most_excluding_source() {
        let op = creature_numeric_exists_op(
            "toughness",
            "at_most",
            2,
            json!("$source.zone_object"),
        );
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_conditional(&ctx, map, &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
            .expect("controller_creature_numeric_exists with exclude_ref should lower on v6+");
        assert!(derivatives.is_empty());
        match lowered {
            Operation::Conditional {
                condition:
                    EffectCondition::PublicCondition(
                        PublicCondition::ControllerCreatureNumericExists {
                            characteristic,
                            comparison,
                            value,
                            exclude_source,
                        },
                    ),
                ..
            } => {
                assert_eq!(characteristic, EffectiveStat::Toughness);
                assert_eq!(comparison, NumericComparison::AtMost);
                assert_eq!(value, 2);
                assert!(exclude_source);
            }
            other => panic!("unexpected lowered op: {other:?}"),
        }
    }

    #[test]
    fn lower_conditional_rejects_controller_creature_numeric_exists_before_v6() {
        let op = creature_numeric_exists_op("power", "at_least", 4, Value::Null);
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 5);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        assert!(lower_conditional(&ctx, map, &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS).is_err());
    }

    fn commander_learn_op() -> Value {
        json!({
            "action": "learn",
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "rules_scope": "commander",
            "schema_version": 5
        })
    }

    #[test]
    fn lower_optional_mana_payment_lowers_commander_learn_to_optional_discard_draw() {
        let op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_optional_mana_payment(&ctx, map, &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
            .expect("commander learn should lower on v6+");
        assert!(derivatives.is_empty());
        assert_eq!(
            lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Discard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    amount: 1,
                },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
                mandatory: false,
            }
        );
    }

    #[test]
    fn lower_optional_mana_payment_allows_decline_and_no_lesson_branch_for_commander_learn() {
        let op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_optional_mana_payment(&ctx, map, &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
            .expect("commander learn should lower");
        match lowered {
            Operation::OfferOptionalPayment {
                payer,
                cost,
                then_body,
                else_body,
                mandatory,
            } => {
                // Decline is always legal (mandatory: false) with no outside-game Lesson fetch
                // and no free draw without paying the discard cost.
                assert_eq!(payer, RecipientRef::Controller);
                assert!(!mandatory);
                assert!(matches!(
                    cost,
                    OptionalPaymentCost::Discard {
                        amount: 1,
                        predicate,
                    } if predicate.zones == vec![Zone::Hand]
                ));
                assert_eq!(then_body, vec![Operation::Draw { amount: 1 }]);
                assert!(else_body.is_empty());
            }
            other => panic!("expected OfferOptionalPayment for commander learn, got {other:?}"),
        }
    }

    #[test]
    fn lower_optional_mana_payment_rejects_malformed_and_pre_v6_commander_learn() {
        let base_op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![base_op.clone()]);

        // Pre-v6 schema gate.
        let pre_v6_base = LoweringContext::new(&rec, &prog, 5);
        let pre_v6_ctx = pre_v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        assert!(
            lower_optional_mana_payment(&pre_v6_ctx, base_op.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );

        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let mut wrong_scope = base_op.clone();
        wrong_scope["rules_scope"] = json!("constructed");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_scope.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );

        let mut wrong_action = base_op.clone();
        wrong_action["action"] = json!("venture");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_action.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );

        let mut wrong_player = base_op.clone();
        wrong_player["player"] = json!("$target.0");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_player.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );

        let mut wrong_ver = base_op.clone();
        wrong_ver["schema_version"] = json!(6);
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_ver.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );

        let mut extra_field = base_op;
        extra_field["lesson_zone"] = json!("outside_game");
        assert!(
            lower_optional_mana_payment(&v6_ctx, extra_field.as_object().unwrap(), &[], &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
                .is_err()
        );
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::choose_option::payments hook"]
    fn lower_offer_optional_payment_with_w7_lowers_untargeted_reflexive_and_surfaces_target_schema_error() {
        let untargeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "target_schema": null,
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let (rec, prog) = make_spell_ctx_data(vec![untargeted.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let lowered = lower_offer_optional_payment_with_w7(
            &ctx,
            untargeted.as_object().unwrap(),
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .expect("untargeted reflexive sacrifice should lower");
        assert!(matches!(
            lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Sacrifice { amount: 1, .. },
                mandatory: false,
                ref then_body,
                ref else_body,
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: false,
                        targets,
                        target_groups,
                        body,
                        paid_x_binding: false,
                        mechanic_ids,
                    }] if targets.is_empty() && target_groups.is_empty() && body == &vec![Operation::Draw { amount: 1 }]
                        && mechanic_ids == &vec!["cr-121-drawing-a-card".to_string()]
                )
        ));

        let targeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1, "zones": ["battlefield"] },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let targeted_lowered = lower_offer_optional_payment_with_w7(
            &ctx,
            targeted.as_object().unwrap(),
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .expect("targeted reflexive sacrifice should lower");
        assert!(matches!(
            targeted_lowered,
            Operation::OfferOptionalPayment {
                ref then_body,
                ref else_body,
                ..
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        target_schema_present: true,
                        targets,
                        target_groups,
                        ..
                    }] if targets.len() == 1 && target_groups.is_empty()
                )
        ));

        let modal_targeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "min_modes": 2, "max_modes": 2, "modes": {} },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let err = lower_offer_optional_payment_with_w7(
            &ctx,
            modal_targeted.as_object().unwrap(),
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .unwrap_err();
        assert!(
            err.message.contains("target_schema"),
            "expected reflexive target_schema diagnostic, got: {}",
            err.message
        );
    }

    #[test]
    fn lower_choose_objects_with_w7_surfaces_copy_source_diagnostic() {
        let op = json!({
            "op": "choose_objects",
            "copy_source": "$context.event_spell_copy_source",
            "player": "$controller",
            "stack": "$context.stack",
            "counter_kinds_cast_copy": { "schema_version": 1 }
        });
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let err = lower_choose_objects_with_w7(
            &ctx,
            op.as_object().unwrap(),
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .unwrap_err();
        assert!(
            err.message.contains("Operation::CopyStackItem"),
            "expected CopyStackItem diagnostic, got: {}",
            err.message
        );
    }

    #[test]
    fn entrant_power_requires_controller_other_and_exact_player_role() {
        let lower = |version: u16, other: bool, targets: &[TargetRequirement]| {
            let mut node = json!({"op":"apply_if_public_condition","player":"$controller",
                "entrant_power_branch_version":version});
            if version == 3 { node["target"] = json!("$target.0"); }
            let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            let ab = &mut program.abilities[0];
            ab.event = "creature.enter".into();
            ab.active_zone = "battlefield".into();
            let controlled = json!({"field":"controller","op":"eq","value":"$source.controller"});
            ab.event_condition = Some(if other {
                json!({"all":[controlled,{"field":"card","op":"ne","value":"$source.ref"}]})
            } else { controlled });
            ab.capability_dependencies = ["resolution.effect.public_condition",
                "trigger.effect.fixed_event","trigger.event.normalized_zone_change",
                "resolution.effect.entrant_stat_gap_life_loss","life.change.effect",
                "target.revalidate_resolution","counter.producer.fixed_effect",
                "counter.producer.fixed_event_object","resolution.effect.entrant_source_power_counter",
                "resolution.effect.entrant_current_power_counters"].into_iter().map(String::from).collect();
            let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_conditional(&ctx, node.as_object().unwrap(), targets, &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(lower(3, false, &[TargetRequirement::OpponentPlayer]).is_ok());
        assert!(lower(3, false, &[TargetRequirement::Player]).is_err());
        assert!(lower(3, true, &[TargetRequirement::OpponentPlayer]).is_err());
        for version in [4, 5] {
            assert!(lower(version, true, &[]).is_ok());
            assert!(lower(version, false, &[]).is_err());
            assert!(lower(version, true, &[TargetRequirement::OpponentPlayer]).is_err());
        }
        assert!(lower(6, true, &[]).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn target_guard_condition_target_classification_and_fail_closed() {
        let target_schema = json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let controller_snow = json!({
            "op": "apply_if_public_condition",
            "schema_version": 16,
            "player": "$controller",
            "condition_target": "$target.0",
            "target_binding": target_schema.clone(),
            "condition": {
                "kind": "bound_preparation_condition",
                "schema_version": 1,
                "scope": "controller",
                "condition": {
                    "kind": "query_count_at_least",
                    "schema_version": 2,
                    "amount": 3,
                    "counter_name": null,
                    "predicate": null,
                    "quantity": {
                        "schema_version": 1,
                        "scope": "controller_zone",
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
                            "supertypes_all": ["snow"],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        }
                    }
                }
            },
            "effects": [
                { "op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source" }
            ],
            "otherwise_effects": [],
            "mechanic_ids": ["cr-122-counters"],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": []
        });
        let (rec, mut prog) = make_spell_ctx_data(vec![controller_snow.clone()]);
        prog.abilities[0].target_schema = Some(target_schema.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let lowered = lower_conditional_base(
            &ctx,
            controller_snow.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .expect("controller-scoped bound_preparation_condition should lower");
        assert!(matches!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(_),
                ..
            }
        ));

        // Out-of-bounds target slot and non-target binding fail closed.
        let mut bad_slot = controller_snow.clone();
        bad_slot["condition_target"] = json!("$target.1");
        assert!(lower_conditional_base(
            &ctx,
            bad_slot.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .is_err());

        let mut bad_ref = controller_snow.clone();
        bad_ref["condition_target"] = json!("$source");
        assert!(lower_conditional_base(
            &ctx,
            bad_ref.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .is_err());

        // sv 16 target scope lowers source_entered_this_turn to PublicCondition::TargetEnteredThisTurn.
        let mut target_scope = controller_snow.clone();
        target_scope["condition"] = json!({
            "kind": "bound_preparation_condition",
            "schema_version": 1,
            "scope": "target",
            "condition": {
                "kind": "source_entered_this_turn",
                "schema_version": 1,
                "amount": null,
                "counter_name": null
            }
        });
        let lowered = lower_conditional_base(
            &ctx,
            target_scope.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .expect("target source_entered_this_turn should lower");
        assert!(matches!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::TargetEnteredThisTurn { slot: 0 }),
                ..
            }
        ));

        // sv 16 night scope lowers to PublicCondition::IsNight.
        let mut night_scope = controller_snow;
        night_scope["condition"] = json!({
            "kind": "bound_preparation_condition",
            "schema_version": 1,
            "scope": "night",
            "condition": null
        });
        let lowered_night = lower_conditional_base(
            &ctx,
            night_scope.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .expect("night scope should lower to PublicCondition::IsNight");
        assert!(matches!(
            lowered_night,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::IsNight),
                ..
            }
        ));

        // Incomplete v17 branches must remain closed for target and night scopes.
        let sv17_target = json!({
            "op": "apply_if_public_condition",
            "schema_version": 17,
            "player": "$controller",
            "condition_target": "$target.0",
            "target_binding": target_schema,
            "condition": {
                "kind": "current_target_replacement_condition",
                "schema_version": 1,
                "scope": "target",
                "queries_any": []
            },
            "effects": [],
            "otherwise_effects": []
        });
        let err = lower_conditional_base(
            &ctx,
            sv17_target.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .unwrap_err();
        assert!(err.message.contains("current target branch requires"));

        let mut sv17_night = sv17_target;
        sv17_night["condition"]["scope"] = json!("night");
        let err = lower_conditional_base(
            &ctx,
            sv17_night.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .unwrap_err();
        assert!(err.message.contains("current target branch requires"));

        // sv 40 target-relative counter/animate shapes fail closed naming TargetMatches.
        let sv40 = json!({
            "op": "apply_if_public_condition",
            "schema_version": 40,
            "player": "$controller",
            "condition_target": "$target.0",
            "condition": {
                "kind": "untap_then_subtype_counter",
                "subtype": "bear",
                "predicate": { "types_all": ["creature"], "subtypes_any": ["bear"], "zones": ["battlefield"] }
            },
            "effects": []
        });
        let err = lower_conditional_base(
            &ctx,
            sv40.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives, &crate::hooks::test_stubs::STUB_HOOKS)
        .unwrap_err();
        assert!(err.message.contains("current target branch requires"));
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn replacement_branch_checks_exact_public_target_domain_and_day_state() {
        let schema = json!({"categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]});
        for scope in ["target", "night"] {
            let queries = if scope == "target" { json!([
                {"zones":["battlefield"],"subtypes_any":["human"]},
                {"zones":["battlefield"],"supertypes_all":["legendary"]}
            ]) } else { json!([]) };
            let node = json!({
                "op":"apply_if_public_condition","schema_version":17,"player":"$controller",
                "condition_target":"$target.0","target_binding":schema,
                "condition":{"kind":"current_target_replacement_condition","schema_version":1,
                    "scope":scope,"queries_any":queries},
                "effects":[{"op":"modify_stats_until_end_of_turn","card":"$target.0","power":3,"toughness":3}],
                "otherwise_effects":[{"op":"modify_stats_until_end_of_turn","card":"$target.0","power":2,"toughness":2}]
            });
            let (record, mut program) = make_spell_ctx_data(vec![node]);
            let ability = &mut program.abilities[0];
            ability.target_schema = Some(schema.clone());
            ability.capability_dependencies = [
                "resolution.effect.current_target_self_replacement","resolution.effect.public_condition",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "target.revalidate_resolution","card_form.day_night",
            ].map(str::to_owned).to_vec();
            let lower = |program: &CardProgram| {
                let ctx = LoweringContext::new(&record, program, 6);
                let ability = &program.abilities[0];
                lower_conditional_base(&ctx.for_ability(ability).unwrap().for_instruction(0),
                    ability.effects[0].as_object().unwrap(), &[TargetRequirement::Creature], &[], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
            };
            let Operation::Conditional { condition: EffectCondition::PublicCondition(condition), then_body, else_body } =
                lower(&program).unwrap() else { panic!("missing live branch") };
            assert_eq!(then_body.len(), 1);
            assert_eq!(else_body.len(), 1);
            assert!(if scope == "night" { condition == PublicCondition::IsNight }
                else { matches!(condition, PublicCondition::Any { conditions } if conditions.len() == 2) });
            program.abilities[0].effects[0]["condition_target"] = json!("$target.1");
            assert!(lower(&program).is_err());
        }
    }

    #[test]
    fn optional_fight_without_its_participant_watch_stays_blocked() {
        let node = json!({
            "op":"offer_optional_effect","player":"$controller","effects":[{
                "op":"creature_power_damage","kind":"fight","source":"$target.0",
                "target":"$target.1","target_must_be_creature":true,"source_lki":null
            }]
        });
        let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "permanent.enter.self".into();
        ability.active_zone = "battlefield".into();
        ability.capability_dependencies.push("trigger.etb.optional_fight_delayed_die_draw".into());
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let error = lower_offer_optional_effect(
            &ctx, node.as_object().unwrap(),
            &[TargetRequirement::Creature, TargetRequirement::Creature], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS).unwrap_err();
        assert!(error.message.contains("each actual participant that dies this turn"));
    }

    #[test]
    fn destroyed_permanent_search_checks_same_slot_and_mode() {
        let destroy = json!({"op":"destroy","card":"$target.0"});
        let search = json!({
            "effects": [
                {
                    "count": {
                        "maximum": 1,
                        "minimum": 1
                    },
                    "destination": "battlefield",
                    "enters_tapped_override": true,
                    "op": "search",
                    "searching_player": {
                        "index": 0,
                        "kind": "target_controller_information",
                        "schema_version": 1
                    },
                    "selector": {
                        "supertypes": [
                            "basic"
                        ],
                        "types": [
                            "land"
                        ]
                    },
                    "shuffle_after": true,
                    "zone": "library"
                }
            ],
            "op": "offer_optional_effect",
            "player": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            }
        });
        let (record, mut program) = make_spell_ctx_data(vec![destroy.clone(), search.clone()]);
        program.abilities[0].capability_dependencies = vec![
            "resolution.target_controller_information".into(),
            "permanent.destroy.effect".into(),
            "library.search.fixed_to_battlefield".into(),
        ];
        let lower = |program: &CardProgram, mode: Option<u8>, node: &Value| {
            let base = LoweringContext::new(&record, program, 6);
            let mut ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
            ctx.current_mode = mode;
            lower_offer_optional_effect(&ctx, node.as_object().unwrap(),
                &[TargetRequirement::CreatureOrPlaneswalker], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        let result = lower(&program, None, &search).unwrap();
        assert!(matches!(result, Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::TargetController { slot: 0 }
                && matches!(optional.body.as_slice(), [Operation::Library {
                    instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, .. }
                }])));
        let mut normal = search.clone();
        normal["effects"][0].as_object_mut().unwrap().remove("enters_tapped_override");
        assert!(matches!(lower(&program, None, &normal).unwrap(),
            Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(), [Operation::Library {
                instruction: LibraryInstruction::SearchTargetControllerBasic {
                    slot: 0, normal_entry: true,
                }
            }])));
        normal["effects"][0]["enters_tapped_override"] = json!(false);
        assert!(lower(&program, None, &normal).is_err());
        let mut malformed = search.clone();
        malformed["effects"][0]["count"]["other"] = json!(1);
        assert!(lower(&program, None, &malformed).is_err());
        malformed = search.clone();
        malformed["effects"][0]["searching_player"]["index"] = json!(1);
        assert!(lower(&program, None, &malformed).is_err());
        program.abilities[0].effects[0]["card"] = json!("$target.1");
        assert!(lower(&program, None, &search).is_err());
        program.abilities[0].effects.clear();
        program.abilities[0].target_schema = Some(json!({"modes":{
            "mode_1":{"effects":[{"op":"draw"},search]},
            "mode_2":{"effects":[destroy,search]}
        }}));
        assert!(lower(&program, Some(0), &search).is_err());
        assert!(lower(&program, Some(1), &search).is_ok());
    }

    #[test]
    fn sacrificed_land_keeps_two_search_actors_and_entry_modes_separate() {
        use np_card_program::artifacts::CardType;
        let info = json!({"index":0,"kind":"target_controller_information","schema_version":1});
        let basic = json!({"op":"search", "count":{"minimum":1,"maximum":1},
            "destination":"battlefield", "selector":{"supertypes":["basic"],"types":["land"]},
            "shuffle_after":true, "zone":"library"});
        let mut affected = basic.clone();
        affected["searching_player"] = info.clone();
        let (record, mut program) = make_spell_ctx_data(vec![
            json!({"op":"destroy","card":"$target.0"}),
            json!({"op":"offer_optional_effect","player":info,"effects":[affected]}),
            json!({"op":"offer_optional_effect","player":"$controller","effects":[basic]}),
        ]);
        let ab = &mut program.abilities[0];
        ab.event = "activate".into();
        ab.active_zone = "battlefield".into();
        ab.cost_schema = Some(json!({"tap_source":true,"sacrifice_source":true}));
        ab.capability_dependencies = ["resolution.target_controller_information",
            "activation.source_zone_change.fixed","permanent.destroy.effect",
            "effect.choice.optional_fixed","library.search.fixed_to_battlefield",
            "trigger.event.normalized_zone_change"].into_iter().map(String::from).collect();
        let lower = |program: &CardProgram, index: usize| {
            let ab = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ab).unwrap().for_instruction(index);
            let target = TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
            }};
            lower_offer_optional_effect(&ctx, ab.effects[index].as_object().unwrap(), &[target], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(&program, 1).unwrap(), Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::TargetController { slot: 0 }
                && matches!(optional.body.as_slice(), [Operation::Library {
                    instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, normal_entry: true }
                }])));
        assert!(matches!(lower(&program, 2).unwrap(), Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::Controller));
        program.abilities[0].effects[2]["effects"][0]["shuffle_after"] = json!(false);
        assert!(lower(&program, 2).is_err());
        program.abilities[0].cost_schema = None;
        assert!(lower(&program, 1).is_err());
        program.abilities[0].event = "permanent.enter.self".into();
        program.abilities[0].effects.pop();
        program.abilities[0].effects[1]["effects"][0]["enters_tapped_override"] = json!(true);
        assert!(matches!(lower(&program, 1).unwrap(), Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(), [Operation::Library {
                instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, normal_entry: false }
            }])));
        program.abilities[0].effects[0]["card"] = json!("$target.1");
        assert!(lower(&program, 1).is_err());
    }

    #[test]
    fn death_optional_draw_requires_exact_previous_controller() {
        let mut node = json!({"op":"offer_draw","drawer":"$context.previous_controller",
            "player":"$context.previous_controller","count":1,
            "private":true,"event_optional_draw_version":2});
        let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
        let ability = &mut program.abilities[0];
        ability.event = "creature.dies".into();
        ability.active_zone = "battlefield".into();
        ability.event_condition = Some(json!({"field":"token","op":"in","value":[false,true]}));
        ability.capability_dependencies = vec!["resolution.event_player.optional_draw".into(),
            "zone.draw.library_to_hand".into()];
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let lower = |value: &Value| lower_offer_draw(&ctx, value.as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS);
        let op = lower(&node).unwrap();
        op.validate().unwrap();
        assert!(matches!(op, Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::ContextPlayer));
        node["drawer"] = json!("$controller");
        assert!(lower(&node).is_err());
    }

    #[test]
    fn optional_death_exile_keeps_reflexive_roles_deferred_and_closed() {
        let mut node = json!({
          "effects": [
            {
              "op": "exile",
              "reflexive_program": {
                "effects": [
                  {
                    "card": "$target.0",
                    "op": "return_graveyard_card_to_owner_hand"
                  }
                ],
                "kind": "reflexive_trigger_program",
                "mechanic_ids": [
                  "return-to-owner-hand",
                  "cr-115-targets"
                ],
                "schema_version": 2,
                "target_schema": {
                  "categories": [
                    "card"
                  ],
                  "count": 1,
                  "owner_relation": "you",
                  "types_any": [
                    "creature"
                  ],
                  "zones": [
                    "graveyard"
                  ]
                }
              },
              "schema_version": 1,
              "self_death_exile_reflexive": 2
            }
          ],
          "op": "offer_optional_effect",
          "player": "$controller"
        });
        let lower = |node: &Value| {
            let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            let ab = &mut program.abilities[0];
            ab.event = "creature.dies.self".into();
            ab.active_zone = "battlefield".into();
            ab.capability_dependencies = [
                "effect.choice.optional_fixed","trigger.reflexive.fixed_action_result",
                "trigger.event.normalized_zone_change","target.revalidate_resolution",
                "zone.change.destination_replacement","card.return.own_graveyard_to_owner_hand",
                "trigger.dies.optional_exile_self_reflexive_return_creature","target.ability_source.current_or_lki",
                "permanent.exile.effect","target.cardinality.any_number",
                "resolution.effect.fixed_homogeneous_target_set","target.set.one_per_player",
            ].into_iter().map(String::from).collect();
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_offer_optional_effect(&ctx, node.as_object().unwrap(), &[], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        let op = lower(&node).unwrap();
        op.validate().unwrap();
        assert!(op.target_slot().is_none());
        node["effects"][0]["reflexive_program"]["target_schema"]["owner_relation"] = json!("any");
        assert!(lower(&node).is_err());
        let mut grouped = json!({
          "effects": [
            {
              "op": "exile",
              "reflexive_program": {
                "effects": [
                  {
                    "announced_target_count": true,
                    "cards": "$targets",
                    "maximum_targets": {
                      "kind": "selected_target_count",
                      "schema_version": 1
                    },
                    "op": "exile_permanent_targets"
                  }
                ],
                "kind": "reflexive_trigger_program",
                "mechanic_ids": [
                  "exile",
                  "cr-115-targets",
                  "fixed-homogeneous-target-set",
                  "any-number-target-set",
                  "fixed-per-player-target-set"
                ],
                "schema_version": 2,
                "target_schema": {
                  "categories": [
                    "permanent"
                  ],
                  "controller_relation": "opponent",
                  "count_parameter": {
                    "parameter": "any_number",
                    "schema_version": 2,
                    "selection": "up_to"
                  },
                  "distinct_controllers": true,
                  "retain_controller": true,
                  "types_any": [
                    "creature"
                  ],
                  "zones": [
                    "battlefield"
                  ]
                }
              },
              "schema_version": 1,
              "self_death_exile_reflexive": 1
            }
          ],
          "op": "offer_optional_effect",
          "player": "$controller"
        });
        lower(&grouped).unwrap().validate().unwrap();
        grouped["effects"][0]["reflexive_program"]["target_schema"]["retain_controller"] = json!(false);
        assert!(lower(&grouped).is_err());
    }

    #[test]
    fn conditional_counter_never_substitutes_an_announced_spell_for_a_targeting_event() {
        let node = json!({"op":"counter_unless_pay","schema_version":6,"stack":"$context.stack",
            "cost":{"GENERIC":2,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0}});
        let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
        program.abilities[0].event = "object.became_target".into();
        program.abilities[0].active_zone = "battlefield".into();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_counter_unless_pay(&ctx, node.as_object().unwrap(), &[], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS).is_err());
        assert!(lower_counter_unless_pay(&ctx, node.as_object().unwrap(),
            &[TargetRequirement::StackSpell { exclude_self:true, predicate:None }], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS).is_err());
    }

    #[test]
    fn hand_counter_payment_needs_a_discard_source_and_an_announced_stack_slot() {
        let node = json!({"op":"counter_unless_pay","schema_version":2,"stack":"$target.0",
            "player":"$target.current_controller.0",
            "cost":{"GENERIC":3,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0}});
        let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
        let ab = &mut program.abilities[0];
        ab.event = "activate".into();
        ab.active_zone = "hand".into();
        ab.cost_schema = Some(json!({"discard_source":true}));
        ab.capability_dependencies = ["activation.source_zone_change.fixed","stack.counter.effect",
            "stack.counter.controller_payment","target.revalidate_resolution"]
            .into_iter().map(String::from).collect();
        let lower = |program: &CardProgram, exclude_self| {
            let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0])
                .unwrap().for_instruction(0);
            lower_counter_unless_pay(&ctx, node.as_object().unwrap(),
                &[TargetRequirement::StackSpellOrAbility { exclude_self, predicate: None }], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(&program, true).unwrap(),
            Operation::CounterUnlessPaid { target: 0, price } if price.generic == 3));
        assert!(lower(&program, false).is_err());
        program.abilities[0].cost_schema = None;
        assert!(lower(&program, true).is_err());
    }

    #[test]
    fn event_payment_separates_opponent_cost_from_controller_draw() {
        let payment = json!({
            "beneficiary": "$controller",
            "cost": {
                "B": 0,
                "C": 0,
                "G": 0,
                "GENERIC": 1,
                "R": 0,
                "U": 0,
                "W": 0
            },
            "declined_effects": [
                {
                    "count": 1,
                    "drawer": "$controller",
                    "op": "offer_draw",
                    "player": "$controller",
                    "private": true
                }
            ],
            "effects": [],
            "op": "offer_optional_mana_payment",
            "opponent_event_mana_payment_version": 1,
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 1,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "schema_version": 2
            },
            "player": "$context.controller",
            "schema_version": 2
        });
        let lower = |node: Value, version: u16, event: &str| {
            let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            let ability = &mut program.abilities[0];
            ability.event = event.into();
            ability.active_zone = "battlefield".into();
            ability.event_condition = Some(json!({"field":"controller","op":"ne","value":"$source.controller"}));
            ability.capability_dependencies = vec![
                "effect.choice.opponent_event_fixed_mana_payment".into(),
                "effect.choice.optional_fixed_mana_payment".into(),
                "zone.draw.library_to_hand".into(),
            ];
            let ctx = LoweringContext::new(&record, &program, version)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_optional_mana_payment(&ctx, node.as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        let op = lower(payment.clone(), 6, "spell.cast").unwrap();
        op.validate().unwrap();
        let Operation::OfferOptionalManaPayment { payer, price, then_body, else_body } = op else {
            panic!("expected payment")
        };
        assert_eq!(payer, RecipientRef::ContextPlayer);
        assert_eq!(price.generic, 1);
        assert!(then_body.is_empty());
        assert!(matches!(else_body.as_slice(), [Operation::OptionalControlled { optional }]
            if optional.actor == RecipientRef::Controller
                && optional.body == [Operation::Draw { amount: 1 }]));
        assert!(lower(payment.clone(), 5, "spell.cast").is_err());
        assert!(lower(payment.clone(), 6, "card.drawn").is_err());
        for (pointer, bad) in [
            ("/beneficiary", json!("$context.controller")),
            ("/player", json!("$controller")),
            ("/payment/requirements/GENERIC", json!(2)),
            ("/payment/predicate", json!({})),
            ("/declined_effects/0/private", json!(false)),
            ("/opponent_event_mana_payment_version", json!(2)),
        ] {
            let mut node = payment.clone();
            *node.pointer_mut(pointer).unwrap() = bad;
            assert!(lower(node, 6, "spell.cast").is_err(), "{pointer}");
        }
    }


    #[test]
    #[ignore = "requires unextracted np-lowering::helpers::require_announced_x hook"]
    fn doubled_counter_payment_reads_the_chosen_spells_paid_x() {
        use np_card_program::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
        let mut node = json!({"op":"counter_unless_pay","schema_version":2,
            "player":"$target.current_controller.0","stack":"$target.0",
            "cost":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,
                "GENERIC":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2}}});
        let lower = |node: &Value, modal: bool| {
            let (mut record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            record.mana_cost = Some("{X}{U}".into());
            let ability = &mut program.abilities[0];
            ability.capability_dependencies = [
                "stack.counter.effect","stack.counter.controller_payment","target.revalidate_resolution",
                "quantity_expression.declared_effect_amount",
            ].into_iter().map(String::from).collect();
            let mut ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            ctx.current_mode = modal.then_some(1);
            lower_counter_unless_pay(&ctx, node.as_object().unwrap(),
                &[TargetRequirement::StackSpell { exclude_self:true, predicate:None }], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert_eq!(lower(&node, true).unwrap(), Operation::CounterUnlessPaidAmount {
            target: 0, result: None,
            amount: AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                arithmetic: AmountArithmetic { multiplier: 2, ..Default::default() },
            },
        });
        assert!(lower(&node, false).is_err());
        node["cost"]["GENERIC"]["coefficient"] = json!(3);
        assert!(lower(&node, true).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::helpers::require_announced_x hook"]
    fn conditional_counter_requires_exact_x_controller_and_result_timing() {
        use np_card_program::artifacts::instruction::CounterPaymentResult;
        let x = json!({"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1});
        let mut node = json!({"op":"counter_unless_pay","schema_version":4,
            "player":"$target.current_controller.0","stack":"$target.0","counter_destination":"exile",
            "cost":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":x}});
        let lower = |node: &Value, mana: &str, version| {
            let (mut record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            record.mana_cost = Some(mana.into());
            program.abilities[0].capability_dependencies = [
                "stack.counter.effect","stack.counter.controller_payment","target.revalidate_resolution",
                "stack.counter.destination_replacement","quantity_expression.declared_effect_amount",
                "stack.counter.payment_followup","library.surveil.fixed_controller","life.change.effect",
                "damage.amount.positive","damage.result.player_life","damage.source.stack_current_or_lki",
            ].into_iter().map(String::from).collect();
            let ctx = LoweringContext::new(&record, &program, version)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_counter_unless_pay(&ctx, node.as_object().unwrap(),
                &[TargetRequirement::StackSpell { exclude_self:true, predicate:None }], &mut vec![], &crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(&node, "{X}{U}", 6).unwrap(), Operation::CounterUnlessPaidAmount {
            result: Some(CounterPaymentResult::Exile), ..
        }));
        assert!(lower(&node, "{U}", 6).is_err());
        assert!(lower(&node, "{X}{U}", 5).is_err());
        node["cost"]["GENERIC"] = json!(3);
        assert!(lower(&node, "{U}", 6).is_ok());
        node["schema_version"] = json!(5);
        node["counter_payment_followup"] = json!({"when":"paid","mechanic_ids":["surveil"],
            "effect":{"op":"surveil","player":"$controller","count":2}});
        assert!(lower(&node, "{U}", 6).is_err());
        node.as_object_mut().unwrap().remove("counter_destination");
        assert!(matches!(lower(&node, "{U}", 6).unwrap(), Operation::CounterUnlessPaidAmount {
            result: Some(CounterPaymentResult::Paid { .. }), ..
        }));
        node["counter_payment_followup"]["when"] = json!("always");
        assert!(lower(&node, "{U}", 6).is_err());
        node["cost"]["GENERIC"] = x.clone();
        for follow in [
            json!({"when":"always","mechanic_ids":["cr-119-life"],
                "effect":{"op":"life","player":"$controller","delta":x}}),
            json!({"when":"always","mechanic_ids":["cr-120-damage","cr-115-targets"],
                "effect":{"op":"damage","source":"$source","target":"$target.current_controller.0","amount":x}}),
        ] {
            node["counter_payment_followup"] = follow;
            assert!(matches!(lower(&node, "{X}{U}", 6).unwrap(), Operation::CounterUnlessPaidAmount {
                result: Some(CounterPaymentResult::Always { .. }), ..
            }));
            node["counter_payment_followup"]["when"] = json!("paid");
            assert!(lower(&node, "{X}{U}", 6).is_err());
        }
    }

    #[test]
    fn recover_payment_validates_owner_zone_price_and_both_destinations() {
        let mana = json!({"W":0,"U":0,"B":1,"R":0,"G":0,"C":0,"GENERIC":2});
        let fixed = json!({
            "op":"offer_optional_mana_payment","schema_version":12,"player":"$controller",
            "cost":mana,"recover":{"kind":"recover_fixed_mana","schema_version":1,
                "payment":{"amount":1,"kind":"mana","predicate":null,
                    "requirements":mana,"schema_version":2}}
        });
        let half = json!({
            "op":"offer_optional_mana_payment","schema_version":12,"player":"$controller",
            "recover":{"kind":"recover_half_current_life","schema_version":2,
                "payment":{"kind":"half_current_payer_life","schema_version":1,
                    "quantity":{"kind":"half_quantity","divisor":2,"rounding":"up","schema_version":1}}}
        });
        let lower = |node: &Value, zone: &str, owner: &str, schema| {
            let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            let ability = &mut program.abilities[0];
            ability.active_zone = zone.into();
            ability.event = "creature.dies".into();
            ability.destination = None;
            ability.event_condition = Some(json!({"field":"owner","op":"eq","value":owner}));
            ability.capability_dependencies = [
                "keyword.recover.fixed_mana", "keyword.recover.half_current_life",
                "cost.life.half_current_resolution", "effect.choice.optional_fixed_mana_payment",
                "trigger.event.normalized_zone_change", "zone.move.recover_source",
                "zone.change.destination_replacement",
            ].into_iter().map(String::from).collect();
            let ctx = LoweringContext::new(&record, &program, schema)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_optional_mana_payment(&ctx, node.as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
        };
        for node in [&fixed, &half] {
            let op = lower(node, "graveyard", "$source.owner", 6).unwrap();
            op.validate().unwrap();
            let (paid, declined) = match op {
                Operation::OfferOptionalManaPayment { price, then_body, else_body, .. } => {
                    assert_eq!(node, &fixed);
                    assert_eq!(price.generic, 2);
                    (then_body, else_body)
                }
                Operation::OfferOptionalPayment {
                    cost: OptionalPaymentCost::PayHalfCurrentLifeRoundedUp,
                    mandatory: false, then_body, else_body, ..
                } => {
                    assert_eq!(node, &half);
                    (then_body, else_body)
                }
                _ => panic!("unexpected recover payment"),
            };
            assert_eq!(paid, [Operation::MoveSourceToOwnerZone { destination: Zone::Hand, position: None }]);
            assert_eq!(declined, [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]);
            assert!(lower(node, "graveyard", "$source.owner", 5).is_err());
            assert!(lower(node, "battlefield", "$source.owner", 6).is_err());
            assert!(lower(node, "graveyard", "$source.controller", 6).is_err());
        }
        let mut wrong_price = fixed;
        wrong_price["cost"]["B"] = json!(0);
        assert!(lower(&wrong_price, "graveyard", "$source.owner", 6).is_err());
        let mut wrong_rounding = half;
        wrong_rounding["recover"]["payment"]["quantity"]["rounding"] = json!("down");
        assert!(lower(&wrong_rounding, "graveyard", "$source.owner", 6).is_err());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_derivatives hook"]
    fn event_payment_binds_drawer_caster_and_attacking_creature_controller() {
        let opponent = json!({"field":"controller","op":"ne","value":"$source.controller"});
        let creature = json!({"field":"types","op":"contains_any","value":["creature"]});
        let treasure = json!({
            "op":"create_token", "controller":"$controller", "quantity":1, "name":"Treasure Token",
            "characteristics":{
                "activated_ability_profile":"tap_sac_any_color_mana_v1",
                "display_text":"{T}, Sacrifice this token: Add one mana of any color.",
                "literal_token_name_version":1, "type_line":"Token Artifact — Treasure"
            }
        });
        let ogre = json!({
            "op":"create_token", "controller":"$controller", "quantity":1, "name":"Ogre Token",
            "characteristics":{
                "colors":["R"], "literal_token_name_version":1, "power":"3", "toughness":"3",
                "type_line":"Token Creature — Ogre"
            }
        });
        for (event, player, cost, condition, effect, cap) in [
            ("card.drawn", "$context.player", 2,
                json!({"field":"player","op":"ne","value":"$source.controller"}),
                treasure, "token.creation.fixed_definition"),
            ("spell.cast", "$context.controller", 2, json!({"all":[opponent,creature]}),
                json!({"op":"lose_life","amount":2,"player":"$context.controller"}),
                "life.change.effect"),
            ("spell.cast", "$context.controller", 4, json!({"all":[opponent,{"not":creature}]}),
                json!({"op":"offer_draw","drawer":"$controller","player":"$controller",
                    "count":1,"private":true}), "zone.draw.library_to_hand"),
            ("creature.attacks", "$event.attack_creature_controller", 3,
                json!({"all":[opponent,{"field":"defending_player","op":"eq","value":"$source.controller"}]}),
                ogre, "token.creation.fixed_definition"),
        ] {
            let (version, expected) = if event == "creature.attacks" {
                (3, RecipientRef::OccurrenceController)
            } else {
                (1, RecipientRef::ContextPlayer)
            };
            let mana = json!({"B":0,"C":0,"G":0,"GENERIC":cost,"R":0,"U":0,"W":0});
            let node = json!({
                "op":"offer_optional_mana_payment", "player":player, "beneficiary":"$controller",
                "cost":mana, "payment":{"requirements":mana,"kind":"mana","amount":1,
                    "schema_version":2,"predicate":null},
                "opponent_event_mana_payment_version":version, "schema_version":2,
                "effects":[], "declined_effects":[effect]
            });
            let mut caps = vec!["effect.choice.opponent_event_fixed_mana_payment",
                "effect.choice.optional_fixed_mana_payment", cap];
            if event == "card.drawn" {
                // Smothering Tithe's capture declares the Treasure's mana ability separately.
                caps.push("mana.activated.fixed_output");
            }
            let (record, mut program) = make_spell_ctx_data(vec![node.clone()]);
            let ability = &mut program.abilities[0];
            ability.event = event.into();
            ability.active_zone = "battlefield".into();
            ability.event_condition = Some(condition);
            ability.capability_dependencies = caps.iter().map(|cap| (*cap).into()).collect();
            let lower = |program: &CardProgram| {
                let ctx = LoweringContext::new(&record, program, 6)
                    .for_ability(&program.abilities[0])
                    .unwrap()
                    .for_instruction(0);
                lower_optional_mana_payment(&ctx, node.as_object().unwrap(), &[], &mut Vec::new(), &crate::hooks::test_stubs::STUB_HOOKS)
            };
            let op = lower(&program).unwrap();
            op.validate().unwrap();
            let Operation::OfferOptionalManaPayment {
                payer,
                then_body,
                else_body,
                ..
            } = op
            else {
                panic!("expected an optional payment")
            };
            assert_eq!(payer, expected);
            assert!(then_body.is_empty());
            assert_eq!(else_body.len(), 1);
            if event == "card.drawn" {
                assert!(else_body[0].token_definition().is_some());
                let mut missing_mana_capability = program.clone();
                missing_mana_capability.abilities[0].capability_dependencies
                    .retain(|capability| capability != "mana.activated.fixed_output");
                assert_eq!(
                    lower(&missing_mana_capability).unwrap_err().message,
                    "Treasure result lacks its exact typed token mana activation"
                );
            }
            program.abilities[0].event_condition = None;
            assert!(lower(&program).is_err());
        }
    }
}
