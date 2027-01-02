//! Mill lowering and filtered-milled selector helpers
//! extracted verbatim from w9_scry_surveil_mill.rs.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::{
    CardType, LibraryInstruction, MillFollowup, MillPlayer, TokenDefinition,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, as_u16, err, exact_keys, str_field};
use crate::top_order::{as_positive_u16, parse_count_or_dynamic_gap, require_library_event_zone};

fn mill_then_graveyard_land_shrink_node() -> Value {
    serde_json::json!({
        "op": "p2_b7_42_drown_in_filth", "p2_b7_42_version": 1, "player": "$controller"
    })
}

/// Recover the mandatory creature role omitted from the legacy spell node.
pub fn mill_then_graveyard_land_shrink(ctx: &LoweringContext<'_>) -> bool {
    ctx.schema_version >= 6 && np_lowering_input::context::is_spell_source(ctx)
        && ctx.current_ability.is_some_and(|ability| {
            ability.target_schema.is_none() && ability.modes.is_empty()
                && ability.effects == [mill_then_graveyard_land_shrink_node()]
                && ability.has_capability("spell.drown_in_filth.target_creature_mill_four_shrink_per_land_in_graveyard")
        })
        && ctx.face.filter(|face| !face.oracle_text.is_empty())
            .map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str())
            .lines().any(|line| line ==
                "Choose target creature. Mill four cards, then that creature gets -1/-1 until end of turn for each land card in your graveyard.")
}

pub fn lower_mill_then_graveyard_land_shrink(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement],
) -> LoweringResult<Option<[Operation; 2]>> {
    use np_card_program::artifacts::quantity::{
        AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction, ZoneScope,
    };
    if effect.get("op").and_then(Value::as_str) != Some("p2_b7_42_drown_in_filth") {
        return Ok(None);
    }
    if !mill_then_graveyard_land_shrink(ctx) || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || targets != [TargetRequirement::Creature] || *effect != mill_then_graveyard_land_shrink_node()
    {
        return Err(err("mill and graveyard land shrink need the exact creature role and controller's graveyard"));
    }
    let shrink = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::PublicQuery { quantity: QueryQuantity {
            domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], types_all: vec![CardType::Land],
                ..Default::default() },
            reduction: QueryReduction::Count,
        }, read: ObjectRead::Current }),
        arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() },
    };
    Ok(Some([
        Operation::Library { instruction: LibraryInstruction::Mill { count: 4, player: MillPlayer::Controller } },
        Operation::ModifyTargetDynamic {
            target: 0, power: shrink.clone(), toughness: shrink, keywords: vec![], up_to: None, condition: None,
        },
    ]))
}

fn is_player_target_list(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets.first(),
        Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
    )
}

fn is_non_player_target_slot0(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets.first(),
        Some(req)
            if !matches!(
                req,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::TargetController
            )
    )
}

fn is_attack_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ab| {
        matches!(
            ab.event.as_str(),
            "creature.attacks" | "trigger.attack" | "self.attacks"
        )
    })
}

fn is_damage_dealt_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| matches!(ab.event.as_str(), "damage.dealt" | "damage.dealt.self"))
}

fn parse_mill_player_slot_ref(
    raw: &str,
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
) -> Option<u8> {
    if let Some(rest) = raw.strip_prefix("$target.") {
        let idx: usize = rest.parse().ok()?;
        return matches!(
            targets.get(idx),
            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        )
        .then(|| u8::try_from(idx).ok())
        .flatten();
    }
    let rest = raw.strip_prefix("$target_group.")?;
    let (group_id, member_str) = rest.split_once('.')?;
    if group_id.is_empty() || member_str != "0" {
        return None;
    }
    let groups = ctx
        .current_ability?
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
    let single_mandatory = match (
        group_obj.get("count").and_then(Value::as_u64),
        group_obj.get("min").and_then(Value::as_u64),
        group_obj.get("max").and_then(Value::as_u64),
    ) {
        (Some(1), None, None) | (None, Some(1), Some(1)) => true,
        _ => false,
    };
    if !single_mandatory {
        return None;
    }
    matches!(
        targets.get(idx),
        Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
    )
    .then(|| u8::try_from(idx).ok())
    .flatten()
}

pub fn lower_enter_or_attack_land_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    lower_trigger: &dyn Fn(
        &LoweringContext<'_>,
        &np_lowering_input::input::AbilityIR,
    ) -> LoweringResult<Option<np_card_program::artifacts::AbilityKind>>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{AttackSubject, SubjectRelation, Timing, ZoneTiming};
    let ability = np_lower_inst_helpers::helpers::require_ability(ctx)?;
    let exact = serde_json::json!({"op":"mill","player":"$controller","count":3,
        "followup":{"kind":"required_owned_land_after_mill","schema_version":1}});
    let admitted = matches!(lower_trigger(ctx, ability)?,
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subscriptions) })
            if matches!(subscriptions.as_slice(), [entry, attack]
                if matches!(entry.timing, Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                })
                && matches!(attack.timing, Timing::Attack { subject: AttackSubject::Source, .. })));
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || exact.as_object() != Some(map) || ability.effects != [exact]
        || !admitted
        || !["zone.mill.fixed", "zone.mill.required_land_from_current_owned_graveyard",
            "zone.reanimate.fixed_target", "zone.change.destination_replacement",
            "trigger.subscription.fixed_multi_event"].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("mill and land return requires the exact self-entry and self-attack subscription"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::MillAndFollowup {
            count: 3, player: MillPlayer::Controller,
            followup: MillFollowup::ReturnFromOwnGraveyard {
                minimum: 1, maximum: 1, tapped: true, predicate: lower_filtered_milled_selector("land")?,
            },
        },
    })
}

pub fn lower_tap_subject_mill(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = np_lower_inst_helpers::helpers::require_ability(ctx)?;
    let attached = ability.event == "permanent.tap";
    let condition = if attached {
        serde_json::json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"})
    } else {
        serde_json::json!({"all":[]})
    };
    let count = if attached { 3 } else { 1 };
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || !ability.modes.is_empty() || ctx.has_instruction_children() || ability.active_zone != "battlefield"
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ability.event_condition.as_ref() != Some(&condition)
        || !["resolution.target_controller_information", "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "zone.mill.fixed"].iter().all(|cap| ctx.has_capability(cap))
        || (attached && !np_lower_attachments::attachments::is_aura_face(ctx))
        || !np_lowering_input::context::exact_keys(map, &["op", "player", "count"])
        || str_field(map, "op") != Some("mill") || map["count"].as_u64() != Some(u64::from(count))
    {
        return Err(err("tap-subject mill requires one pinned public tap and controller result"));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::Mill { count, player: MillPlayer::TapSubjectController },
    })
}

pub fn lower_blocked_defending_mill(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = np_lower_inst_helpers::helpers::require_ability(ctx)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || !ability.modes.is_empty() || ctx.has_instruction_children()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ability.event_condition.as_ref() != Some(&serde_json::json!({
            "field":"card","op":"eq","value":"$source.ref"
        }))
        || !["trigger.effect.fixed_event", "trigger.event.normalized_public_action",
            "zone.mill.event_recipient", "zone.mill.fixed"].iter().all(|cap| ctx.has_capability(cap))
        || !np_lowering_input::context::exact_keys(map, &["op", "player", "count"])
        || str_field(map, "op") != Some("mill")
    {
        return Err(err("blocked defending mill requires the source's actual combat occurrence"));
    }
    let count = as_positive_u16(&map["count"]).ok_or_else(|| err("invalid blocking mill count"))?;
    Ok(Operation::Library {
        instruction: LibraryInstruction::Mill { count, player: MillPlayer::DefendingPlayer },
    })
}

pub fn lower_enchanted_player_turn_graveyard_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("enchanted-player mill lacks its end-step source"))?;
    let condition = serde_json::json!({"all":[{"field":"step","op":"eq","value":"end_step"}]});
    let node = serde_json::json!({
        "op":"mill","player":"$source.enchanted_player","count":0,"enchanted_player_graveyard_mill_version":1
    });
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&condition)
        || ability.target_schema.as_ref().is_some_and(|target| !target.is_null())
        || node.as_object() != Some(map)
        || !matches!(ability.effects.as_slice(), [only] if *only == node)
        || ![
            "condition.history.fixed_public_query", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "zone.mill.enchanted_player_turn_graveyard_arrivals", "zone.mill.fixed",
        ].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("enchanted-player mill requires its exact all-player end step and graveyard-arrival query"));
    }
    Ok(Operation::Library { instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals })
}

pub fn lower_mill_target_group(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    target_groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("target-group mill requires schema version 6+"));
    }
    require_library_event_zone(ctx, "mill")?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    if target_groups.len() != 1
        || !matches!(
            target_groups[0].requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        )
    {
        return Err(err(
            "target-group mill requires exactly one player target group",
        ));
    }
    if !exact_keys(map, &["op", "players", "count"])
        || str_field(map, "players") != Some("$targets")
    {
        return Err(err(
            "mill shape or target binding is outside the closed LibraryInstruction contract",
        ));
    }
    if let Some(count) = as_positive_u16(&map["count"]) {
        let instruction = LibraryInstruction::Mill {
            count,
            player: MillPlayer::TargetGroup { group: 0 },
        };
        instruction
            .clone()
            .validate()
            .map_err(|e| err(format!("invalid target-group Mill instruction: {e}")))?;
        return Ok(Operation::Library { instruction });
    }
    if let Some(count_map) = map["count"].as_object() {
        if exact_keys(count_map, &["kind", "schema_version"])
            && str_field(count_map, "kind") == Some("mill_selected_player_graveyard_count")
            && as_u16(&count_map["schema_version"]) == Some(1)
        {
            let instruction = LibraryInstruction::MillTargetGroupEachGraveyard { group: 0 };
            instruction
                .clone()
                .validate()
                .map_err(|e| err(format!("invalid MillTargetGroupEachGraveyard instruction: {e}")))?;
            return Ok(Operation::Library { instruction });
        }
    }
    Err(err(
        "mill shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

fn lower_filtered_milled_selector(selector: &str) -> LoweringResult<ObjectPredicate> {
    let graveyard = vec![Zone::Graveyard];
    let predicate = match selector {
        "permanent" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![
                CardType::Land,
                CardType::Creature,
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Planeswalker,
                CardType::Battle,
            ],
            ..ObjectPredicate::default()
        },
        "artifact" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
        "creature" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        "land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
        "creature or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Creature, CardType::Land],
            ..ObjectPredicate::default()
        },
        "artifact or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact, CardType::Land],
            ..ObjectPredicate::default()
        },
        "instant or sorcery" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Instant, CardType::Sorcery],
            ..ObjectPredicate::default()
        },
        "artifact, creature, or land" => ObjectPredicate {
            zones: graveyard,
            types_any: vec![CardType::Artifact, CardType::Creature, CardType::Land],
            ..ObjectPredicate::default()
        },
        "instant, sorcery, or faerie" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_any: vec![CardType::Instant, CardType::Sorcery],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["faerie".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        "hero or enchantment" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_any: vec![CardType::Enchantment],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["hero".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        "artifact creature or vehicle" => ObjectPredicate {
            zones: graveyard.clone(),
            any_of: vec![
                ObjectPredicate {
                    zones: graveyard.clone(),
                    types_all: vec![CardType::Artifact, CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: graveyard,
                    subtypes_any: vec!["vehicle".to_owned()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        },
        other => {
            return Err(err(format!(
                "mill followup `filtered_public_mill_to_hand` selector `{other}` is outside the closed MillFollowup contract"
            )));
        }
    };
    predicate
        .validate()
        .map_err(|e| err(format!("invalid mill followup predicate: {e}")))?;
    Ok(predicate)
}

/// Lower `mill` to [`Operation::Library`] with [`LibraryInstruction::Mill`] or
/// [`LibraryInstruction::MillAndFollowup`].
///
/// Controller-, all-active-, and opponents-scoped mill intentionally do not
/// require `targets.is_empty()` so multi-clause spells like *Winds of Rebuke*
/// ("Return target nonland permanent... Each player mills two cards.") lower
/// cleanly. Only `MillPlayer::Target { slot: 0 }` requires a single player
/// target requirement.
pub fn lower_mill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_fixed_token: &dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
    parse_reflexive_program_v4: &dyn Fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("mill requires schema version 4+"));
    }
    require_library_event_zone(ctx, "mill")?;
    if !ctx.has_capability("zone.mill.fixed") {
        return Err(err("mill lacks zone.mill.fixed capability"));
    }
    if map.contains_key("followup") {
        if ctx.schema_version >= 6 {
            if exact_keys(map, &["op", "player", "count", "followup"])
                && str_field(map, "player") == Some("$controller")
            {
                if let (Some(count), Some(followup_map)) = (
                    as_positive_u16(&map["count"]),
                    map["followup"].as_object(),
                ) {
                    let followup = if exact_keys(followup_map, &["kind", "schema_version"]) {
                        match (
                            str_field(followup_map, "kind"),
                            as_u16(&followup_map["schema_version"]),
                        ) {
                            (Some("choose_up_to_two_creature_or_land_to_hand"), Some(1)) => {
                                Some(MillFollowup::FilteredMilledToHand {
                                    minimum: 0,
                                    maximum: 2,
                                    predicate: lower_filtered_milled_selector("creature or land")?,
                                })
                            }
                            (Some("play_committed_public_milled_cards_this_turn"), Some(1)) => {
                                Some(MillFollowup::PlayMilledThisTurn)
                            }
                            (Some("all_adventure_to_hand"), Some(1)) => {
                                Some(MillFollowup::AllAdventureMilledToHand)
                            }
                            (Some("choose_one_permanent_to_battlefield"), Some(1)) => {
                                Some(MillFollowup::FilteredMilledToBattlefield {
                                    minimum: 1,
                                    maximum: 1,
                                    tapped: false,
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Graveyard],
                                        types_any: vec![
                                            CardType::Creature,
                                            CardType::Enchantment,
                                            CardType::Land,
                                        ],
                                        ..ObjectPredicate::default()
                                    },
                                })
                            }
                            (Some("require_one_creature_to_hand"), Some(3)) => {
                                Some(MillFollowup::FilteredMilledToHand {
                                    minimum: 1,
                                    maximum: 1,
                                    predicate: lower_filtered_milled_selector("creature")?,
                                })
                            }
                            (Some("required_owned_creature_after_mill"), Some(1)) => {
                                Some(MillFollowup::ReturnFromOwnGraveyard {
                                    minimum: 1,
                                    maximum: 1,
                                    tapped: true,
                                    predicate: lower_filtered_milled_selector("creature")?,
                                })
                            }
                            (Some("optional_owned_land_after_mill"), Some(1)) => {
                                Some(MillFollowup::ReturnFromOwnGraveyard {
                                    minimum: 0,
                                    maximum: 1,
                                    tapped: true,
                                    predicate: lower_filtered_milled_selector("land")?,
                                })
                            }
                            (Some("choose_one_milled_land_to_hand_with_town_life"), Some(1)) => {
                                Some(MillFollowup::FilteredMilledToHandTownLife { life_gain: 2 })
                            }
                            _ => None,
                        }
                    } else if exact_keys(followup_map, &["kind", "schema_version", "token"])
                        && str_field(followup_map, "kind") == Some("public_creature_card_tokens")
                        && as_u16(&followup_map["schema_version"]) == Some(1)
                    {
                        let token_def = lower_fixed_token(ctx, &followup_map["token"])?;
                        let token = np_lower_tokens::tokens::register_token(derivatives, token_def);
                        Some(MillFollowup::TokenPerMilledCreature { token })
                    } else if exact_keys(
                        followup_map,
                        &["kind", "reflexive_program", "schema_version"],
                    ) && str_field(followup_map, "kind") == Some("mill_land_return_reflexive")
                        && as_u16(&followup_map["schema_version"]) == Some(1)
                    {
                        if let Some(prog_map) = followup_map["reflexive_program"].as_object() {
                            let trigger = parse_reflexive_program_v4(
                                    ctx,
                                    prog_map,
                                    targets,
                                    derivatives,
                                )?;
                            Some(MillFollowup::ReflexiveWhenMilled {
                                trigger: Box::new(trigger),
                            })
                        } else {
                            None
                        }
                    } else {
                        None
                    };
                    if let Some(followup) = followup {
                        let instruction = LibraryInstruction::MillAndFollowup {
                            count,
                            player: MillPlayer::Controller,
                            followup,
                        };
                        instruction
                            .clone()
                            .validate()
                            .map_err(|e| err(format!("invalid MillAndFollowup instruction: {e}")))?;
                        return Ok(Operation::Library { instruction });
                    }
                }
            }
            let spec = crate::mill_mill_draw_life::parse_mill_spec(ctx.schema_version, map)
                .map_err(|e| {
                    err(format!(
                        "mill with `followup` is unrepresented on LibraryInstruction::Mill (missing committed-mill followup variant; v6 spec validation: {e})"
                    ))
                })?;
            if let (
                crate::mill_mill_draw_life::MillTargetSpec::Controller,
                crate::mill_mill_draw_life::MillCountSpec::Fixed(count),
                Some(followup_spec),
            ) = (spec.target, spec.count, spec.followup)
            {
                let followup = match followup_spec {
                    crate::mill_mill_draw_life::MillFollowupSpec::FilteredPublicMillToHand {
                        count: fu_count,
                        minimum,
                        maximum,
                        selector,
                        schema_version: 4,
                    } => {
                        if fu_count != count {
                            return Err(err(format!(
                                "mill followup `filtered_public_mill_to_hand` count ({fu_count}) must match mill count ({count})"
                            )));
                        }
                        let predicate = lower_filtered_milled_selector(&selector)?;
                        Some(MillFollowup::FilteredMilledToHand {
                            minimum,
                            maximum,
                            predicate,
                        })
                    }
                    crate::mill_mill_draw_life::MillFollowupSpec::PublicPermanentRecovery {
                        public_permanent_recovery_version: 1,
                    } => Some(MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: lower_filtered_milled_selector("permanent")?,
                    }),
                    crate::mill_mill_draw_life::MillFollowupSpec::AttackChooseOneLandToHand {
                        schema_version: 2,
                    } if is_attack_trigger_event(ctx) => Some(MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: lower_filtered_milled_selector("land")?,
                    }),
                    _ => None,
                };
                if let Some(followup) = followup {
                    let instruction = LibraryInstruction::MillAndFollowup {
                        count,
                        player: MillPlayer::Controller,
                        followup,
                    };
                    instruction
                        .clone()
                        .validate()
                        .map_err(|e| err(format!("invalid MillAndFollowup instruction: {e}")))?;
                    return Ok(Operation::Library { instruction });
                }
            }
        }
        return Err(err(
            "mill with `followup` is unrepresented on LibraryInstruction::Mill (missing committed-mill followup variant)",
        ));
    }
    if map.contains_key("players") {
        if ctx.schema_version >= 6 {
            let _ = crate::mill_mill_draw_life::parse_mill_spec(ctx.schema_version, map)
                .map_err(|e| {
                    err(format!(
                        "mill with `players` (multi-target `$targets`) is unrepresented: MillPlayer only supports Controller, Target {{ slot: 0 }}, AllActive, and Opponents ({e})"
                    ))
                })?;
        }
        return Err(err(
            "mill with `players` (multi-target `$targets`) is unrepresented: MillPlayer only supports Controller, Target { slot: 0 }, AllActive, and Opponents",
        ));
    }
    if ctx.schema_version >= 6 && map.get("count").is_some_and(Value::is_object) {
        let _ = crate::mill_mill_draw_life::parse_mill_spec(ctx.schema_version, map).map_err(
            |e| {
                err(format!(
                    "`mill` dynamic count is unrepresented: `LibraryInstruction::Mill` has a fixed u16 count ({e})"
                ))
            },
        )?;
        let player = if exact_keys(map, &["op", "player", "count"]) {
            match str_field(map, "player") {
                Some("$controller") => Some(MillPlayer::Controller),
                Some("$target.0") if is_player_target_list(targets) => {
                    Some(MillPlayer::Target { slot: 0 })
                }
                Some("$context.player") => Some(MillPlayer::EventRecipient),
                Some("$context.target") if is_damage_dealt_trigger_event(ctx) => {
                    Some(MillPlayer::EventRecipient)
                }
                Some("$target.current_controller.0") if is_non_player_target_slot0(targets) => {
                    Some(MillPlayer::TargetCurrentController { slot: 0 })
                }
                Some("$context.defending_player") if is_attack_trigger_event(ctx) => {
                    Some(MillPlayer::DefendingPlayer)
                }
                _ => None,
            }
        } else if exact_keys(map, &["op", "scope", "count"]) {
            match str_field(map, "scope") {
                Some("all_active_players") => Some(MillPlayer::AllActive),
                Some("controller_opponents") => Some(MillPlayer::Opponents),
                _ => None,
            }
        } else {
            None
        };
        if let Some(player) = player {
            if let Ok(amount) = np_lower_queries::quantities::lower_amount(&map["count"], ctx.schema_version) {
                let instruction = LibraryInstruction::MillAmount { amount, player };
                instruction
                    .clone()
                    .validate()
                    .map_err(|e| err(format!("invalid MillAmount instruction: {e}")))?;
                return Ok(Operation::Library { instruction });
            }
        }
    }
    let count = parse_count_or_dynamic_gap(map, "mill", "LibraryInstruction::Mill")?;
    if exact_keys(map, &["op", "player", "count"]) {
        if ctx.schema_version >= 6 {
            if let Some(player_map) = map["player"].as_object() {
                if exact_keys(player_map, &["kind", "schema_version"])
                    && str_field(player_map, "kind") == Some("occurrence_controller_information")
                    && as_u16(&player_map["schema_version"]) == Some(1)
                    && is_attack_trigger_event(ctx)
                {
                    return Ok(Operation::Library {
                        instruction: LibraryInstruction::Mill {
                            count,
                            player: MillPlayer::AttackingCreatureController,
                        },
                    });
                }
            }
        }
        match str_field(map, "player") {
            Some("$controller") => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Controller,
                    },
                });
            }
            Some("$target.0") if ctx.schema_version >= 6 && is_player_target_list(targets) => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::Target { slot: 0 },
                    },
                });
            }
            Some("$context.player") if ctx.schema_version >= 6 => {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::EventRecipient,
                    },
                });
            }
            Some("$context.target")
                if ctx.schema_version >= 6 && is_damage_dealt_trigger_event(ctx) =>
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::EventRecipient,
                    },
                });
            }
            Some("$target.current_controller.0") if ctx.schema_version >= 6 => {
                if !is_non_player_target_slot0(targets) {
                    return Err(err("mill TargetCurrentController0 requires a non-player target at slot 0"));
                }
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::TargetCurrentController { slot: 0 },
                    },
                });
            }
            Some("$context.defending_player")
                if ctx.schema_version >= 6 && is_attack_trigger_event(ctx) =>
            {
                return Ok(Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count,
                        player: MillPlayer::DefendingPlayer,
                    },
                });
            }
            Some(player)
                if ctx.schema_version >= 6
                    && (player.starts_with("$target_group.") || player.starts_with("$target.")) =>
            {
                if let Some(slot) = parse_mill_player_slot_ref(player, ctx, targets) {
                    return Ok(Operation::Library {
                        instruction: LibraryInstruction::Mill {
                            count,
                            player: MillPlayer::Target { slot },
                        },
                    });
                }
                return Err(err(
                    "mill target binding is outside the closed LibraryInstruction::Mill contract",
                ));
            }
            Some(player) if player.starts_with("$target_group.") => {
                return Err(err(
                    "mill targeting `$target_group.*` is unrepresented: MillPlayer only supports Target { slot: 0 }",
                ));
            }
            _ => {
                if ctx.schema_version >= 6 {
                    let spec =
                        crate::mill_mill_draw_life::parse_mill_spec(ctx.schema_version, map)?;
                    return Err(err(format!(
                        "mill target binding (`{:?}`) is outside the closed LibraryInstruction::Mill contract",
                        spec.target
                    )));
                }
                return Err(err(
                    "mill shape or target binding is outside the closed LibraryInstruction contract",
                ));
            }
        }
    }
    if ctx.schema_version >= 6 && exact_keys(map, &["op", "scope", "count"]) {
        let player = match str_field(map, "scope") {
            Some("all_active_players") => MillPlayer::AllActive,
            Some("controller_opponents") => MillPlayer::Opponents,
            _ => {
                return Err(err(
                    "mill shape or target binding is outside the closed LibraryInstruction contract",
                ));
            }
        };
        return Ok(Operation::Library {
            instruction: LibraryInstruction::Mill { count, player },
        });
    }
    Err(err(
        "mill shape or target binding is outside the closed LibraryInstruction contract",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::top_order::tests::make_ctx_data;
    use serde_json::json;

    fn lower_mill(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_mill(
            ctx,
            map,
            targets,
            derivatives,
            &|_ctx, _raw| Err(err("lower_fixed_token hook not configured in unit test")),
            &|_ctx, _map, _targets, _derivs| {
                Err(err("parse_reflexive_program_v4 hook not configured in unit test"))
            },
        )
    }

    #[test]
    fn mill_on_source_untap_accepts_fixed_opponents_and_rejects_unbound_receipt() {
        let effect = json!({"op":"mill","scope":"controller_opponents","count":1});
        let (record, mut program) = make_ctx_data(
            "permanent.untap", "battlefield", vec!["zone.mill.fixed"], vec![effect.clone()],
        );
        let ability = &mut program.abilities[0];
        ability.coverage.push("current_ability_fragment_required".into());
        ability.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        let lower = |program: &np_lowering_input::input::CardProgram, version| {
            let base = LoweringContext::new(&record, program, version);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_mill(&ctx, effect.as_object().unwrap(), &[], &mut vec![])
        };
        assert_eq!(lower(&program, 6).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Mill { count: 1, player: MillPlayer::Opponents },
        });
        assert!(lower(&program, 5).is_err());
        program.abilities[0].event_condition = Some(json!({"all":[]}));
        assert!(lower(&program, 6).is_err());
    }

    #[test]
    fn mill_allows_targeted_spell_with_all_active_scope_and_rejects_followup() {
        let eff = json!({ "op": "mill", "scope": "all_active_players", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![eff.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill(
                &ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::AllActive,
                },
            }
        );

        let target_mill = json!({ "op": "mill", "player": "$target.0", "count": 3 });
        assert_eq!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 3,
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
        assert!(lower_mill(&ctx, target_mill.as_object().unwrap(), &[], &mut derivs).is_err());

        let followup = json!({
            "op": "mill",
            "player": "$controller",
            "count": 1,
            "followup": { "kind": "play_committed_public_milled_cards_this_turn" }
        });
        assert!(
            lower_mill(&ctx, followup.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("followup")
        );
    }

    #[test]
    fn mill_lowers_filtered_public_mill_to_hand_and_rejects_extra_fields() {
        let perm = json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": {
                "kind": "filtered_public_mill_to_hand",
                "count": 4,
                "minimum": 0,
                "maximum": 1,
                "selector": "permanent",
                "schema_version": 4
            }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![perm.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_mill(&ctx, perm.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 4,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![
                                CardType::Land,
                                CardType::Creature,
                                CardType::Artifact,
                                CardType::Enchantment,
                                CardType::Planeswalker,
                                CardType::Battle,
                            ],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        for (count, min, max, selector) in [
            (4, 1, 1, "instant, sorcery, or faerie"),
            (3, 0, 1, "artifact creature or vehicle"),
            (4, 0, 1, "hero or enchantment"),
            (4, 0, 2, "land"),
        ] {
            let eff = json!({
                "op": "mill",
                "player": "$controller",
                "count": count,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": count,
                    "minimum": min,
                    "maximum": max,
                    "selector": selector,
                    "schema_version": 4
                }
            });
            assert!(lower_mill(&ctx, eff.as_object().unwrap(), &[], &mut derivs).is_ok());
        }

        // Reject mismatched count, unknown selector, and extra fields.
        for bad in [
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 3,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "permanent",
                    "schema_version": 4
                }
            }),
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 4,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "legendary creature",
                    "schema_version": 4
                }
            }),
            json!({
                "op": "mill",
                "player": "$controller",
                "count": 4,
                "followup": {
                    "kind": "filtered_public_mill_to_hand",
                    "count": 4,
                    "minimum": 0,
                    "maximum": 1,
                    "selector": "permanent",
                    "schema_version": 4,
                    "destination": "battlefield"
                }
            }),
        ] {
            assert!(lower_mill(&ctx, bad.as_object().unwrap(), &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn widened_damage_received_became_target_and_mill_target_slot0() {
        let mut derivs = Vec::new();
        let mill3 = json!({ "op": "mill", "player": "$controller", "count": 3 });
        for event in [
            "damage.received",
            "combat.damage.received",
            "object.became_target",
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                vec!["zone.mill.fixed"],
                vec![mill3.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_mill(&ctx, mill3.as_object().unwrap(), &[], &mut derivs).unwrap(),
                Operation::Library {
                    instruction: LibraryInstruction::Mill {
                        count: 3,
                        player: MillPlayer::Controller,
                    },
                },
                "expected ({event}, battlefield) to admit mill 3"
            );
        }

        // Targeted mill matches effects/admission.rs: slot 0 must be Player | OpponentPlayer
        // (allows multi-target spells, rejects TargetController).
        let target_mill = json!({ "op": "mill", "player": "$target.0", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![target_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer, TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
        assert!(
            lower_mill(
                &ctx,
                target_mill.as_object().unwrap(),
                &[TargetRequirement::TargetController],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn v6_mill_event_recipient_target_current_controller_and_defending_player() {
        let mut derivs = Vec::new();

        // EventRecipient ($context.player): e.g. Sword of Body and Mind, Shriekgeist, Merfolk Windrobber
        let event_mill = json!({ "op": "mill", "player": "$context.player", "count": 2 });
        let (rec, prog) = make_ctx_data(
            "damage.dealt.self",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![event_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, event_mill.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::EventRecipient,
                },
            }
        );

        // TargetCurrentController { slot: 0 } ($target.current_controller.0):
        // e.g. Countermand, Didn't Say Please, Psychic Strike, Thought Collapse
        let tcc_mill =
            json!({ "op": "mill", "player": "$target.current_controller.0", "count": 4 });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![tcc_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(
                &ctx,
                tcc_mill.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 4,
                    player: MillPlayer::TargetCurrentController { slot: 0 },
                },
            }
        );
        // Reject player target and empty targets for TargetCurrentController
        assert!(
            lower_mill(
                &ctx,
                tcc_mill.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
        assert_eq!(
            lower_mill(&ctx, tcc_mill.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message,
            "mill TargetCurrentController0 requires a non-player target at slot 0"
        );

        // DefendingPlayer ($context.defending_player): e.g. Nemesis of Reason
        let def_mill = json!({ "op": "mill", "player": "$context.defending_player", "count": 10 });
        let (rec, prog) = make_ctx_data(
            "creature.attacks",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![def_mill.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, def_mill.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 10,
                    player: MillPlayer::DefendingPlayer,
                },
            }
        );
        // Reject non-attack event for DefendingPlayer
        let (rec_bad, prog_bad) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![def_mill.clone()],
        );
        let base_bad = LoweringContext::new(&rec_bad, &prog_bad, 6);
        let ctx_bad = base_bad
            .for_ability(&prog_bad.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_mill(&ctx_bad, def_mill.as_object().unwrap(), &[], &mut derivs).is_err());
    }

    #[test]
    fn v6_mill_lossless_followups_and_dynamic_context_amount_gap() {
        let mut derivs = Vec::new();

        // Smuggler's Surprise: choose_up_to_two_creature_or_land_to_hand
        let smugglers = json!({
            "op": "mill",
            "player": "$controller",
            "count": 4,
            "followup": {
                "kind": "choose_up_to_two_creature_or_land_to_hand",
                "schema_version": 1
            }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            vec!["zone.mill.fixed"],
            vec![smugglers.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&ctx, smugglers.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 4,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 2,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Creature, CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Bristlebud Farmer: public_permanent_recovery_version: 1
        let bristle = json!({
            "op": "mill",
            "player": "$controller",
            "count": 3,
            "followup": { "public_permanent_recovery_version": 1 }
        });
        assert_eq!(
            lower_mill(&ctx, bristle.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 3,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![
                                CardType::Land,
                                CardType::Creature,
                                CardType::Artifact,
                                CardType::Enchantment,
                                CardType::Planeswalker,
                                CardType::Battle,
                            ],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Six: attack_choose_one_land_to_hand (accepted on creature.attacks, rejected on resolve)
        let six = json!({
            "op": "mill",
            "player": "$controller",
            "count": 3,
            "followup": { "kind": "attack_choose_one_land_to_hand", "schema_version": 2 }
        });
        assert!(lower_mill(&ctx, six.as_object().unwrap(), &[], &mut derivs).is_err());
        let (arec, aprog) = make_ctx_data(
            "creature.attacks",
            "battlefield",
            vec!["zone.mill.fixed"],
            vec![six.clone()],
        );
        let abase = LoweringContext::new(&arec, &aprog, 6);
        let actx = abase
            .for_ability(&aprog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_mill(&actx, six.as_object().unwrap(), &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::MillAndFollowup {
                    count: 3,
                    player: MillPlayer::Controller,
                    followup: MillFollowup::FilteredMilledToHand {
                        minimum: 0,
                        maximum: 1,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                },
            }
        );

        // Dynamic "$context.amount" string fails closed with dynamic count diagnostic.
        let dyn_str = json!({
            "op": "mill",
            "player": "$controller",
            "count": "$context.amount"
        });
        assert!(
            lower_mill(&ctx, dyn_str.as_object().unwrap(), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("dynamic count")
        );
    }

    #[test]
    fn lower_mill_routes_schema_v6_dynamic_counts_to_mill_amount() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec!["zone.mill.fixed"], vec![]);
        let v5_base = LoweringContext::new(&rec, &prog, 5);
        let v5_ctx = v5_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let target_x = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        assert!(
            lower_mill(
                &v5_ctx,
                target_x.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
        let lowered_target_x = lower_mill(
            &v6_ctx,
            target_x.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("v6 cast_x mill targeting player lowers to MillAmount");
        assert!(matches!(
            lowered_target_x,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::Target { slot: 0 },
                    ..
                },
            }
        ));

        let all_x = json!({
            "op": "mill",
            "scope": "all_active_players",
            "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        });
        let lowered_all_x = lower_mill(&v6_ctx, all_x.as_object().unwrap(), &[], &mut derivs)
            .expect("v6 cast_x mill all_active_players lowers to MillAmount");
        assert!(matches!(
            lowered_all_x,
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    player: MillPlayer::AllActive,
                    ..
                },
            }
        ));

        let half = json!({
            "op": "mill",
            "player": "$target.0",
            "count": { "kind": "half_quantity", "divisor": 2, "rounding": "up", "schema_version": 1 }
        });
        assert_eq!(
            lower_mill(
                &v6_ctx,
                half.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .expect("v6 half_quantity mill lowers to MillAmount"),
            Operation::Library {
                instruction: LibraryInstruction::MillAmount {
                    amount: np_card_program::artifacts::quantity::AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: np_card_program::artifacts::quantity::RoundingMode::Up,
                    },
                    player: MillPlayer::Target { slot: 0 },
                },
            }
        );
    }
}

#[cfg(test)]
#[test]
fn mill_land_shrink_keeps_the_live_graveyard_query_and_exact_creature_role() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryReduction, ZoneScope};

    let record = CardRecord::default();
    let program = CardProgram { faces: vec![FaceIR {
        oracle_text: "Choose target creature. Mill four cards, then that creature gets -1/-1 until end of turn for each land card in your graveyard.".into(),
        ..Default::default()
    }], ..Default::default() };
    let node = mill_then_graveyard_land_shrink_node();
    let ability = AbilityIR {
        event: "resolve".into(), active_zone: "stack".into(), effects: vec![node.clone()],
        capability_dependencies: vec!["spell.drown_in_filth.target_creature_mill_four_shrink_per_land_in_graveyard".into()],
        ..Default::default()
    };
    let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
    ctx.current_ability = Some(&ability);
    let operations = lower_mill_then_graveyard_land_shrink(&ctx, &node, &[TargetRequirement::Creature])
        .unwrap().unwrap();
    assert!(matches!(&operations[0],
        Operation::Library { instruction: LibraryInstruction::Mill { count:4, player: MillPlayer::Controller } }));
    assert!(matches!(&operations[1], Operation::ModifyTargetDynamic {
        target:0, power: AmountExpr::Adjusted { expr, arithmetic }, ..
    } if arithmetic.multiplier == -1 && matches!(expr.as_ref(),
        AmountExpr::PublicQuery { quantity, read:ObjectRead::Current }
            if quantity.domain == (QueryDomain::Graveyard { scope:ZoneScope::Controller })
                && quantity.reduction == QueryReduction::Count
                && quantity.predicate.types_all == [CardType::Land])));
    assert!(lower_mill_then_graveyard_land_shrink(&ctx, &node, &[TargetRequirement::AnyTarget]).is_err());
    let mut wrong = node;
    wrong["p2_b7_42_version"] = serde_json::json!(2);
    assert!(lower_mill_then_graveyard_land_shrink(&ctx, &wrong, &[TargetRequirement::Creature]).is_err());
}
