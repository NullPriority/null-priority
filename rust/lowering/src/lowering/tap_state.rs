//! Lower plain closed 4-key `set_public_tap_state` effect nodes into
//! `Operation::SetPublicTapState`.
//!
//! Admits only `{"op": "set_public_tap_state", "source": "$source", "set": {...}, "tapped": bool}`
//! under schema-v6+, where `set` has exact keys
//! `("controller_relation", "exclude_source", "query", "target_controller")`.
//! Extra-combat riders (`extra_combat_after_untap`) and versioned snapshot/duration/mana riders
//! fail closed.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope, Operation,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err};
use super::predicates::lower_object_predicate_ext;

const EFFECT_KEYS: &[&str] = &["op", "source", "set", "tapped"];
const SET_KEYS: &[&str] = &[
    "controller_relation",
    "exclude_source",
    "query",
    "target_controller",
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected key {key:?} in {label}")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key {key:?} in {label}")));
        }
    }
    Ok(())
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn lower_defending_creature_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, ControllerSeatBinding};
    use serde_json::json;
    let ability = ctx.current_ability.ok_or_else(|| err("defending creature untap needs its attacker"))?;
    require_exact_keys(map, &["op", "source", "set", "tapped", "defending_player_untap_set_version"], "defending creature untap")?;
    let set = map["set"].as_object().ok_or_else(|| err("defending creature untap needs its cohort"))?;
    require_exact_keys(set, SET_KEYS, "defending creature untap set")?;
    if ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("fixed-typed-effect-source-attacks-trigger-v1")
        || ability.event_condition.as_ref() != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !ability.has_capability("permanent.tap_state.fixed_set")
        || !ability.has_capability("trigger.event.normalized_self_attack")
        || !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || map["op"] != "set_public_tap_state" || map["source"] != "$source" || map["tapped"] != false
        || map["defending_player_untap_set_version"].as_u64() != Some(1)
        || set["controller_relation"] != "target_player" || set["exclude_source"] != false
        || set["target_controller"] != "$context.defending_player"
    {
        return Err(err("defending creature untap requires its exact self attack and defender"));
    }
    let mut predicate = lower_object_predicate_ext(
        &set["query"], None, None, None, ctx.schema_version, true, true, true,
    )?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }) {
        return Err(err("defending creature untap cannot change the creature cohort"));
    }
    predicate.controller_seat = Some(ControllerSeatBinding::DefendingPlayer);
    Ok(Operation::SetPublicTapState { predicate, tapped: false, exclude_source: false, target_player: None })
}

fn lower_paid_attack_combat(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
    use serde_json::json;

    let ability = ctx.current_ability.ok_or_else(|| err("paid attack combat needs the source ability"))?;
    require_exact_keys(map, &["op", "tapped", "extra_combat_after_untap"], "paid attack combat")?;
    let expected_payment = json!({
        "op":"offer_optional_mana_payment","player":"$controller",
        "cost":{"W":0,"U":0,"B":0,"R":2,"G":0,"C":0,"GENERIC":5},
        "effects":[Value::Object(map.clone())]
    });
    if ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("fixed-typed-effect-source-attacks-trigger-v1")
        || ability.event_condition.as_ref() != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        || ability.effects.as_slice() != [expected_payment]
        || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || !matches!(ctx.instruction_path().as_ref().map(|path| path.children()),
            Some([child]) if child.branch == InstructionBranch::Then && child.slot == 0)
        || !ability.has_capability("effect.choice.optional_fixed_mana_payment")
        || !ability.has_capability("turn.phase.extra_combat_after_paid_attacker_untap")
        || !ability.has_capability("trigger.event.normalized_self_attack")
        || map["op"] != "set_public_tap_state" || map["tapped"] != false
        || map["extra_combat_after_untap"] != json!({"schema_version":4,"attacking_creatures":true})
    {
        return Err(err("paid attack combat requires the exact controller payment and attacking cohort"));
    }
    Ok(Operation::ScheduleExtraCombat {
        plan: ExtraCombatPlan {
            untap: ExtraCombatUntapScope::AttackingCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
            rider: ExtraCombatRider::None,
        },
    })
}

fn lower_limited_modified_attack_combat(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::AbilityKind;
    use serde_json::json;
    let ability = ctx.current_ability.ok_or_else(|| err("extra combat requires its attack trigger"))?;
    if !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || !ability.modes.is_empty() || ability.active_zone != "battlefield"
        || !["turn.phase.extra_combat_after_limited_modified_attack", "turn.phase.extra_combat_after_current",
            "trigger.event.qualified_attack_batch", "trigger.usage.once_per_turn", "permanent.tap_state.fixed_set"]
            .iter().all(|cap| ctx.has_capability(cap))
        || Value::Object(map.clone()) != json!({
            "op":"set_public_tap_state", "tapped":false,
            "extra_combat_after_untap":{"controlled_modified_creatures":true, "schema_version":13},
        })
        || !matches!(
            super::triggers::combat::lower_v6_attack_subscription(ctx.schema_version, ability)?,
            Some(AbilityKind::Triggered { event }) if ExtraCombatPlan::is_limited_modified_attack(&event)
        )
    {
        return Err(err("modified creature untap requires its closed limited attack declaration"));
    }
    Ok(Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
        untap: ExtraCombatUntapScope::ControlledModifiedCreatures,
        phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
        rider: ExtraCombatRider::None,
    }})
}

fn lower_extra_combat_after_untap(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &["op", "tapped", "extra_combat_after_untap"],
        "set_public_tap_state(extra_combat_after_untap)",
    )?;
    if req_str(map, "op", "set_public_tap_state")? != "set_public_tap_state" {
        return Err(err("set_public_tap_state op mismatch"));
    }
    if req_bool(map, "tapped", "set_public_tap_state")? {
        return Err(err(
            "set_public_tap_state with extra_combat_after_untap requires tapped: false",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "set_public_tap_state with extra_combat_after_untap requires empty targets",
        ));
    }
    let followup = map
        .get("extra_combat_after_untap")
        .and_then(Value::as_object)
        .ok_or_else(|| err("extra_combat_after_untap must be an object"))?;
    let schema_version = followup
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("extra_combat_after_untap.schema_version must be an integer"))?;

    let require_true_flag = |field: &str| -> LoweringResult<()> {
        require_exact_keys(
            followup,
            &["schema_version", field],
            "extra_combat_after_untap",
        )?;
        if !req_bool(followup, field, "extra_combat_after_untap")? {
            return Err(err(format!("extra_combat_after_untap.{field} must be true")));
        }
        Ok(())
    };

    let plan = match schema_version {
        1 => {
            require_true_flag("controlled_creatures")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        2 => {
            require_exact_keys(
                followup,
                &["schema_version", "exclude_source_card"],
                "extra_combat_after_untap",
            )?;
            if req_str(followup, "exclude_source_card", "extra_combat_after_untap")?
                != "$source.zone_object"
            {
                return Err(err(
                    "extra_combat_after_untap.exclude_source_card must be \"$source.zone_object\"",
                ));
            }
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        3 => {
            require_true_flag("own_combat_only")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn,
                rider: ExtraCombatRider::None,
            }
        }
        5 => {
            require_true_flag("controlled_creatures_main_pair")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterMain,
                rider: ExtraCombatRider::None,
            }
        }
        7 => {
            require_true_flag("attacking_creatures_with_keywords")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
            }
        }
        9 => {
            require_true_flag("first_combat_attacking_creatures_first_strike")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
            }
        }
        10 => {
            require_true_flag("power_damage_controlled_untap_and_first_own_combat")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            }
        }
        11 => {
            require_exact_keys(
                followup,
                &["schema_version", "controlled_samurai", "source_card"],
                "extra_combat_after_untap",
            )?;
            if !req_bool(followup, "controlled_samurai", "extra_combat_after_untap")? {
                return Err(err(
                    "extra_combat_after_untap.controlled_samurai must be true",
                ));
            }
            if req_str(followup, "source_card", "extra_combat_after_untap")?
                != "$source.zone_object"
            {
                return Err(err(
                    "extra_combat_after_untap.source_card must be \"$source.zone_object\"",
                ));
            }
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        12 => {
            require_true_flag("first_combat_equipped_all_attackers")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            }
        }
        14 => {
            require_true_flag("goad_attackers")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::GoadAttackingCreatures,
            }
        }
        15 => {
            require_true_flag("controlled_keywords_main_pair")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::None,
                phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
            }
        }
        other => {
            return Err(err(format!(
                "set_public_tap_state extra_combat_after_untap schema_version {other} is not supported"
            )));
        }
    };
    Ok(Operation::ScheduleExtraCombat { plan })
}

/// Lower closed `untap` `extra_combat_after_untap` riders (schema-v8: Genji Glove)
/// into `Operation::ScheduleExtraCombat`.
pub(crate) fn lower_untap_extra_combat_after_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::attachments::source_source_attachment::{
        AttachmentRelation, AttachmentRequiredCardType, parse_source_attachment_ref,
    };

    require_exact_keys(
        map,
        &["op", "extra_combat_after_untap"],
        "untap(extra_combat_after_untap)",
    )?;
    if req_str(map, "op", "untap")? != "untap" {
        return Err(err("untap op mismatch"));
    }
    let followup = map
        .get("extra_combat_after_untap")
        .and_then(Value::as_object)
        .ok_or_else(|| err("extra_combat_after_untap must be an object"))?;
    let schema_version = followup
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("extra_combat_after_untap.schema_version must be an integer"))?;

    match schema_version {
        1 | 2 => {
            use _np_rules_native::game::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
            let ability = ctx.current_ability.ok_or_else(|| err("untap requires its resolving ability"))?;
            if !ability.has_capability("permanent.untap.effect")
                || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            {
                return Err(err("extra combat needs the exact untap clause"));
            }
            let (untap, phase_mode) = if schema_version == 1 {
                require_exact_keys(followup, &["schema_version","source_card"], "extra combat source untap")?;
                let filter = crate::lowering::triggers::combat::damage::lower_damage_dealt_filter(ctx, ability)?;
                if followup["source_card"] != "$source.zone_object" || !targets.is_empty()
                    || !ability.has_capability("turn.phase.extra_combat_after_current")
                    || ability.event != "damage.dealt.self"
                    || filter != Some(DamageDealtFilter {
                        combat_only: Some(true), source_relation: DamageSourceRelation::Source,
                        recipient: DamageRecipientFilter::Player, ..DamageDealtFilter::default()
                    })
                {
                    return Err(err("extra combat needs source combat damage to a player"));
                }
                (ExtraCombatUntapScope::Source, ExtraCombatPhaseMode::OneCombatAfterCurrent)
            } else {
                require_exact_keys(followup, &["schema_version","target_card"], "extra combat creature untap")?;
                if followup["target_card"] != "$target.0"
                    || !crate::lowering::targets::is_creature_target_list(targets)
                    || ability.event != "resolve" || ability.active_zone != "stack"
                    || !ability.has_capability("target.revalidate_resolution")
                    || !ability.has_capability("turn.phase.extra_combat_and_main_after_main")
                {
                    return Err(err("extra combat and main needs one resolving creature target"));
                }
                (ExtraCombatUntapScope::TargetCreature, ExtraCombatPhaseMode::CombatAndMainAfterMain)
            };
            Ok(Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan { untap, phase_mode, rider: ExtraCombatRider::None }
            })
        }
        8 if targets.is_empty() => {
            require_exact_keys(
                followup,
                &["schema_version", "first_combat_equipped_attacker"],
                "extra_combat_after_untap",
            )?;
            let attached =
                parse_source_attachment_ref(&followup["first_combat_equipped_attacker"])?;
            if attached.envelope_version != 1
                || attached.relation != AttachmentRelation::EquippedObject
                || attached.required_card_type != AttachmentRequiredCardType::Creature
                || attached.required_color.is_some()
            {
                return Err(err(
                    "extra_combat_after_untap.first_combat_equipped_attacker must be a v1 equipped creature source_attachment",
                ));
            }
            Ok(Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::EquippedCreature,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                },
            })
        }
        other => Err(err(format!(
            "untap extra_combat_after_untap schema_version {other} is not supported"
        ))),
    }
}

/// Lower a plain closed 4-key `set_public_tap_state` effect node into
/// `Operation::SetPublicTapState`.
pub(super) fn lower_set_public_tap_state(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("set_public_tap_state requires schema-v6"));
    }

    if let Some(operation) = crate::lowering::triggers::combat::player_attacked::attached_player_attack_reward(
        ctx, map, targets,
    ) {
        return Ok(operation);
    }

    if ctx.current_ability.is_some_and(|ability| {
        crate::lowering::triggers::combat::player_hit_results::combat_lands_body(ctx,ability)
    }) {
        if !targets.is_empty() || ctx.instruction_child_depth!=0 || ctx.current_mode.is_some() {
            return Err(err("combat hit land clauses cannot declare extra targets"));
        }
        let ability=ctx.current_ability.unwrap();
        let index=ctx.current_instruction_index.filter(|&index|
            ability.effects.get(index).and_then(Value::as_object)==Some(map))
            .ok_or_else(||err("combat hit land operation changed its clause order"))?;
        return Ok(_np_rules_native::game::artifacts::instruction::Operation::combat_hit_land_tap_body()[index].clone());
    }
    if let Some(while_tapped) = map.get("while_source_remains_tapped") {
        use _np_rules_native::game::artifacts::CardType;
        let invalid = || err("tap cohort while tapped requires the exact untargeted artifact activation");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let text = super::cast_permissions::verified_front_text(ctx, ability, "Tapped artifact cohort")?;
        let printed = super::cast_permissions::source_span(ability)
            .and_then(|(start, end, line)| (line == 1).then_some((start, end)))
            .and_then(|(start, end)| super::cast_permissions::char_slice(text, start, end));
        if while_tapped.as_bool() != Some(true) || !targets.is_empty()
            || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ctx.current_instruction_index != Some(0)
            || !ctx.is_current_face(ability) || ability.event != "activate" || ability.active_zone != "battlefield"
            || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
            || !ability.has_capability("permanent.tap_state.fixed_set")
            || !ability.has_capability("untap.step.while_source_remains_tapped")
            || printed != Some(concat!("{2}, {T}: Tap all other artifacts. ",
                "They don't untap during their controllers' untap steps for as long as this artifact remains tapped."))
            || printed != Some(text)
        {
            return Err(invalid());
        }
        let mut ordinary = map.clone();
        ordinary.remove("while_source_remains_tapped");
        let Operation::SetPublicTapState { predicate, tapped: true,
            exclude_source: true, target_player: None }
            = lower_set_public_tap_state(ctx, &ordinary, targets, _derivatives)?
        else {
            return Err(invalid());
        };
        // Lowering the ordinary set already includes its source exclusion
        // in the typed query. Keep it on the predicate used for the snapshot.
        if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact], exclude_source: true, ..ObjectPredicate::default() })
        {
            return Err(invalid());
        }
        return Ok(Operation::TapSelectionWhileSourceRemainsTapped { predicate });
    }
    if map.contains_key("extra_combat_after_untap") {
        if map["extra_combat_after_untap"]["schema_version"].as_u64() == Some(6) {
            if !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
                || ctx.current_instruction_index != Some(0) || !ctx.current_ability.is_some_and(|ability| {
                    ability.effects.first().and_then(Value::as_object) == Some(map)
                        && super::triggers::combat::is_first_most_life_attack_combat(ctx.schema_version, ability)
                })
            {
                return Err(err("extra combat requires the original first attack at a highest-life player"));
            }
            return Ok(Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }});
        }
        if map["extra_combat_after_untap"]["schema_version"].as_u64() == Some(4) {
            return lower_paid_attack_combat(ctx, map, targets);
        }
        if map["extra_combat_after_untap"]["schema_version"].as_u64() == Some(13) {
            return lower_limited_modified_attack_combat(ctx, map, targets);
        }
        return lower_extra_combat_after_untap(map, targets);
    }
    const EMPTY_MANA: &str = "target_unspent_mana_version";
    if let Some(version) = map.get(EMPTY_MANA) {
        let exact_source = ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve"
                && ability.active_zone == "stack"
                && ability.has_capability("permanent.tap_state.fixed_set")
                && ability.has_capability("target.revalidate_resolution")
                && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        });
        if version.as_u64() != Some(1)
            || !exact_source
            || ctx.has_instruction_children()
            || ctx.current_mode.is_some()
            || !matches!(targets, [TargetRequirement::Player])
        {
            return Err(err("set_public_tap_state rider target_unspent_mana_version requires its exact v1 targeted spell"));
        }
        let mut base = map.clone();
        base.remove(EMPTY_MANA);
        let ordinary = lower_set_public_tap_state(ctx, &base, targets, _derivatives)?;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![_np_rules_native::game::artifacts::CardType::Land],
            ..ObjectPredicate::default()
        };
        if ordinary != (Operation::SetPublicTapState {
            predicate: expected, tapped: true, exclude_source: false, target_player: Some(0),
        }) {
            return Err(err("target_unspent_mana_version needs all lands of the same target player"));
        }
        return Ok(Operation::TapTargetPlayerLandsAndEmptyMana { target: 0 });
    }
    if map.contains_key("defending_player_untap_set_version") {
        return lower_defending_creature_untap(ctx, map, targets);
    }
    const SNAPSHOT_RIDERS: &[&str] = &[
        "target_player_creature_untap_snapshot_version",
        "target_opponent_nonland_untap_snapshot_version",
        "untargeted_controller_untap_snapshot_version",
    ];
    if let Some(rider) = SNAPSHOT_RIDERS.iter().find(|rider| map.contains_key(**rider)) {
        use _np_rules_native::game::artifacts::{CardType, ManaColor};
        let ability = ctx.current_ability.ok_or_else(|| err("tap snapshot needs its resolving ability"))?;
        let mut ordinary = map.clone();
        let version = ordinary.remove(*rider);
        if version.as_ref().and_then(Value::as_u64) != Some(1)
            || !ability.has_capability("permanent.tap_state.fixed_set")
            || !ability.has_capability("untap.step.prohibit_next_controller")
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        {
            return Err(err("tap snapshot needs its exact v1 resolving clause"));
        }
        let Operation::SetPublicTapState {
            predicate, tapped: true, exclude_source: false, target_player,
        } = lower_set_public_tap_state(ctx, &ordinary, targets, _derivatives)?
        else { return Err(err("tap snapshot requires a positive tap with its full cohort")); };
        let mut expected = ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() };
        let use_target_player_untap = match (*rider, targets, target_player) {
            ("target_player_creature_untap_snapshot_version", [TargetRequirement::Player], Some(0))
                if ability.event == "resolve" && ability.active_zone == "stack"
                    && ability.has_capability("target.revalidate_resolution") => {
                expected.types_all = vec![CardType::Creature];
                true
            }
            ("target_opponent_nonland_untap_snapshot_version", [TargetRequirement::OpponentPlayer], Some(0))
                if crate::lowering::saga::parse_saga_chapter_event(&ability.event).is_ok()
                    && ability.active_zone == "battlefield"
                    && ability.has_capability("counter.producer.saga_lore")
                    && ability.has_capability("permanent.tap_state.opponent_nonland_untap_snapshot")
                    && ability.has_capability("target.revalidate_resolution") => {
                expected.types_none = vec![CardType::Land];
                false
            }
            ("untargeted_controller_untap_snapshot_version", [], None)
                if ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
                    && ability.has_capability("trigger.condition.source_entry_cast_hand")
                    && ability.event_condition.as_ref() == Some(&serde_json::json!({
                        "field":"source_entry_cast_by_controller", "op":"eq", "origin":"hand", "value":true
                    })) => {
                expected.types_all = vec![CardType::Creature];
                expected.colors_none = vec![ManaColor::Blue];
                false
            }
            _ => return Err(err("tap snapshot lost its typed source or target role")),
        };
        if predicate != expected {
            return Err(err("tap snapshot predicate differs from its admitted cohort"));
        }
        return Ok(Operation::TapPublicSetAndProhibitUntap {
            predicate, target_player, use_target_player_untap,
        });
    }
    for key in map.keys() {
        if key.ends_with("_version") || key == "while_source_remains_tapped" {
            return Err(err(format!(
                "set_public_tap_state rider {key:?} is not supported"
            )));
        }
    }
    require_exact_keys(map, EFFECT_KEYS, "set_public_tap_state")?;

    if req_str(map, "op", "set_public_tap_state")? != "set_public_tap_state" {
        return Err(err("set_public_tap_state op mismatch"));
    }
    if req_str(map, "source", "set_public_tap_state")? != "$source" {
        return Err(err("set_public_tap_state source must be \"$source\""));
    }
    let tapped = req_bool(map, "tapped", "set_public_tap_state")?;

    let set_map = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("set_public_tap_state.set must be an object"))?;
    require_exact_keys(set_map, SET_KEYS, "set_public_tap_state.set")?;

    let exclude_source = req_bool(set_map, "exclude_source", "set_public_tap_state.set")?;
    let relation = req_str(set_map, "controller_relation", "set_public_tap_state.set")?;
    let target_controller = set_map.get("target_controller").ok_or_else(|| {
        err("missing required key \"target_controller\" in set_public_tap_state.set")
    })?;

    let (controller, target_player) = match relation {
        "actor" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"actor\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"actor\" requires empty targets",
                ));
            }
            (ControllerRelation::ContextController, None)
        }
        "opponents" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"opponents\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"opponents\" requires empty targets",
                ));
            }
            (ControllerRelation::Opponent, None)
        }
        "any" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"any\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"any\" requires empty targets",
                ));
            }
            (ControllerRelation::Any, None)
        }
        "target_player" => {
            if target_controller.as_str() != Some("$target.0") {
                return Err(err(
                    "set_public_tap_state controller_relation \"target_player\" requires target_controller \"$target.0\"",
                ));
            }
            if !matches!(
                targets,
                [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
            ) {
                return Err(err(
                    "set_public_tap_state controller_relation \"target_player\" requires exactly one Player or OpponentPlayer target",
                ));
            }
            (ControllerRelation::Any, Some(0))
        }
        other => {
            return Err(err(format!(
                "unsupported set_public_tap_state controller_relation {other:?}"
            )));
        }
    };

    let query_val = set_map
        .get("query")
        .ok_or_else(|| err("missing required key \"query\" in set_public_tap_state.set"))?;
    let query_map = query_val
        .as_object()
        .ok_or_else(|| err("set_public_tap_state.set.query must be an object"))?;

    let is_battlefield_only = query_map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some("battlefield"));
    if !is_battlefield_only {
        return Err(err(
            "set_public_tap_state.set.query.zones must be [\"battlefield\"]",
        ));
    }
    if let Some(flag) = query_map.get("include_phased_out") {
        if flag.as_bool() != Some(false) {
            return Err(err(
                "set_public_tap_state.set.query.include_phased_out must be false",
            ));
        }
    }

    let predicate = lower_object_predicate_ext(
        query_val,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    if predicate.zones != [Zone::Battlefield] || predicate.include_phased_out {
        return Err(err(
            "set_public_tap_state query must target non-phased-out battlefield permanents",
        ));
    }

    Ok(Operation::SetPublicTapState {
        predicate,
        tapped,
        exclude_source,
        target_player,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;

    fn make_record() -> (CardRecord, CardProgram) {
        (
            CardRecord {
                oracle_id: "oracle-1".into(),
                ..CardRecord::default()
            },
            CardProgram::default(),
        )
    }

    fn lower(
        schema_version: u16,
        value: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        lower_set_public_tap_state(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn attached_attack_untap_accepts_captured_empty_filters_and_rejects_changed_cohorts() {
        use crate::lowering::input::AbilityIR;
        let (record, program) = make_record();
        let mut ability = AbilityIR {
            event: "combat.player_attacked".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(json!({
                "field":"source_attached_player","op":"eq","value":"$context.defender",
            })),
            capability_dependencies: [
                "permanent.tap_state.fixed_set", "trigger.effect.enchanted_player_attack_untap",
                "trigger.effect.fixed_event", "trigger.event.direct_player_attack",
                "trigger.event.normalized_public_action", "trigger.placement.apnap",
            ].into_iter().map(str::to_owned).collect(),
            effects: vec![
                json!({"op":"set_public_tap_state","source":"$source","tapped":false,
                    "set":{"controller_relation":"actor","exclude_source":false,"target_controller":null,
                        "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                            "excluded_types":["land"],"include_phased_out":false,"keywords_all":[],
                            "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                            "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]}}}),
                json!({"op":"set_public_tap_state","enchanted_player_attack_untap_version":1}),
            ],
            ..AbilityIR::default()
        };
        let lower_clause = |ability: &AbilityIR, index| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(index);
            ctx.current_ability = Some(ability);
            lower_set_public_tap_state(&ctx, ability.effects[index].as_object().unwrap(), &[], &mut vec![])
        };
        let expected = Operation::attached_player_attack_untap_body();
        for (index, op) in expected.iter().enumerate() {
            assert_eq!(&lower_clause(&ability, index).unwrap(), op);
        }

        // The preceding producers may also serialize an empty subtype filter.
        ability.effects[0]["set"]["query"]["subtypes_any"] = json!([]);
        assert_eq!(lower_clause(&ability, 1).unwrap(), expected[1]);
        for (key, filter) in [
            ("keywords_all", json!(["flying"])),
            ("subtypes_any", json!(["food"])),
            ("excluded_types", json!(["land", "creature"])),
            ("keywords_all", json!(null)),
        ] {
            let mut changed = ability.clone();
            changed.effects[0]["set"]["query"][key] = filter;
            assert!(lower_clause(&changed, 1).is_err(), "{key}");
        }
        ability.effects.swap(0, 1);
        assert!(lower_clause(&ability, 0).is_err());
    }

    #[test]
    fn targeted_land_tap_and_mana_loss_requires_the_same_exact_player() {
        use crate::lowering::input::AbilityIR;
        let (record, program) = make_record();
        for (version, kind, target, admitted) in [
            (1, "land", TargetRequirement::Player, true),
            (2, "land", TargetRequirement::Player, false),
            (1, "creature", TargetRequirement::Player, false),
            (1, "land", TargetRequirement::OpponentPlayer, false),
        ] {
            let mut node = plain_effect("target_player", false, json!("$target.0"), &[kind], true);
            node["target_unspent_mana_version"] = json!(version);
            let ability = AbilityIR {
                event: "resolve".into(), active_zone: "stack".into(), effects: vec![node.clone()],
                capability_dependencies: vec![
                    "permanent.tap_state.fixed_set".into(), "target.revalidate_resolution".into(),
                ],
                ..AbilityIR::default()
            };
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(&ability);
            let result = lower_set_public_tap_state(
                &ctx, node.as_object().unwrap(), &[target], &mut Vec::new(),
            );
            assert_eq!(result.is_ok(), admitted);
            if let Ok(operation) = result {
                assert_eq!(operation, Operation::TapTargetPlayerLandsAndEmptyMana { target: 0 });
                operation.validate().unwrap();
            }
        }
    }

    fn plain_effect(
        relation: &str,
        exclude_source: bool,
        target_controller: Value,
        types_all: &[&str],
        tapped: bool,
    ) -> Value {
        json!({
            "op": "set_public_tap_state",
            "source": "$source",
            "tapped": tapped,
            "set": {
                "controller_relation": relation,
                "exclude_source": exclude_source,
                "target_controller": target_controller,
                "query": {
                    "zones": ["battlefield"],
                    "include_phased_out": false,
                    "types_all": types_all,
                }
            }
        })
    }

    #[test]
    fn defender_untap_requires_the_untargeted_defending_player_reference() {
        use crate::lowering::input::AbilityIR;
        use _np_rules_native::game::artifacts::ControllerSeatBinding;
        let (record, program) = make_record();
        let mut ability = AbilityIR {
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
            provenance: json!({"template_id":"fixed-typed-effect-source-attacks-trigger-v1"}),
            effects: vec![json!({"op":"set_public_tap_state","source":"$source","tapped":false,
                "defending_player_untap_set_version":1,"set":{"controller_relation":"target_player",
                "target_controller":"$context.defending_player","exclude_source":false,
                "query":{"zones":["battlefield"],"types_all":["creature"]}}
            })],
            capability_dependencies: ["permanent.tap_state.fixed_set","trigger.event.normalized_self_attack"]
                .map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_set_public_tap_state(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![])
        };
        assert!(matches!(lower(&ability).unwrap(), Operation::SetPublicTapState { predicate, tapped: false, target_player: None, .. }
            if predicate.controller_seat == Some(ControllerSeatBinding::DefendingPlayer)));
        ability.effects[0]["set"]["target_controller"] = json!("$context.player");
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn paid_attack_combat_untaps_current_attackers_only_under_the_paid_branch() {
        use crate::lowering::input::AbilityIR;
        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
        let (record, program) = make_record();
        let mut ability = AbilityIR {
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
            provenance: json!({"template_id":"fixed-typed-effect-source-attacks-trigger-v1"}),
            effects: vec![json!({"op":"offer_optional_mana_payment","player":"$controller",
                "cost":{"W":0,"U":0,"B":0,"R":2,"G":0,"C":0,"GENERIC":5},
                "effects":[{"op":"set_public_tap_state","tapped":false,
                    "extra_combat_after_untap":{"schema_version":4,"attacking_creatures":true}}]
            })],
            capability_dependencies: ["effect.choice.optional_fixed_mana_payment",
                "turn.phase.extra_combat_after_paid_attacker_untap","trigger.event.normalized_self_attack"
            ].map(str::to_owned).to_vec(),
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, branch| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0).with_instruction_child(branch, 0);
            ctx.current_ability = Some(ability);
            lower_paid_attack_combat(&ctx, ability.effects[0]["effects"][0].as_object().unwrap(), &[])
        };
        assert_eq!(lower(&ability, InstructionBranch::Then).unwrap(), Operation::ScheduleExtraCombat {
            plan: ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            },
        });
        assert!(lower(&ability, InstructionBranch::Else).is_err());
        ability.effects[0]["cost"]["GENERIC"] = json!(4);
        assert!(lower(&ability, InstructionBranch::Then).is_err());
    }

    #[test]
    fn extra_combat_untap_preserves_the_exact_source_or_creature_target() {
        use crate::lowering::input::AbilityIR;
        let (record, program) = make_record();
        for targeted in [false, true] {
            let mut raw = json!({"op":"untap","extra_combat_after_untap":{
                "schema_version": if targeted { 2 } else { 1 }
            }});
            let field = if targeted { "target_card" } else { "source_card" };
            raw["extra_combat_after_untap"][field] = json!(if targeted { "$target.0" } else { "$source.zone_object" });
            let mut ability = AbilityIR {
                event: if targeted { "resolve" } else { "damage.dealt.self" }.into(),
                active_zone: if targeted { "stack" } else { "battlefield" }.into(),
                effects: vec![raw.clone()],
                event_condition: (!targeted).then(|| json!({"all":[
                    {"field":"target_kind","op":"eq","value":"player"},
                    {"field":"combat","op":"truthy","value":true},
                    {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
                ]})),
                capability_dependencies: [
                    "permanent.untap.effect", "target.revalidate_resolution",
                    "turn.phase.extra_combat_after_current", "turn.phase.extra_combat_and_main_after_main",
                ].into_iter().map(str::to_owned).collect(),
                ..AbilityIR::default()
            };
            let targets: Vec<_> = targeted.then_some(TargetRequirement::Creature).into_iter().collect();
            let lower = |ability: &AbilityIR| {
                let mut ctx = LoweringContext::new(&record, &program, 6);
                ctx.current_ability = Some(ability);
                lower_untap_extra_combat_after_untap(&ctx, ability.effects[0].as_object().unwrap(), &targets)
            };
            assert_eq!(lower(&ability).unwrap(), Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: if targeted { ExtraCombatUntapScope::TargetCreature } else { ExtraCombatUntapScope::Source },
                    phase_mode: if targeted { ExtraCombatPhaseMode::CombatAndMainAfterMain }
                        else { ExtraCombatPhaseMode::OneCombatAfterCurrent },
                    rider: ExtraCombatRider::None,
                },
            });
            ability.effects[0]["extra_combat_after_untap"][field] = json!("$target.1");
            assert!(lower(&ability).is_err());
        }
    }

    #[test]
    fn tap_snapshots_require_exact_cohorts_and_seat_roles() {
        use crate::lowering::input::AbilityIR;
        let (record, program) = make_record();
        let creature_key = "target_player_creature_untap_snapshot_version";
        let nonland_key = "target_opponent_nonland_untap_snapshot_version";
        let nonblue_key = "untargeted_controller_untap_snapshot_version";
        for (event, zone, rider, target, types, target_bound) in [
            ("resolve", "stack", creature_key, Some(TargetRequirement::Player), vec!["creature"], true),
            ("saga.chapter.2", "battlefield", nonland_key, Some(TargetRequirement::OpponentPlayer), vec![], false),
            ("permanent.enter.self", "battlefield", nonblue_key, None, vec!["creature"], false),
        ] {
            let mut effect = if target.is_some() {
                plain_effect("target_player", false, json!("$target.0"), &types, true)
            } else {
                plain_effect("any", false, Value::Null, &types, true)
            };
            if rider == nonland_key {
                effect["set"]["query"]["excluded_types"] = json!(["land"]);
            }
            if rider == nonblue_key {
                effect["set"]["query"]["colors_none"] = json!(["U"]);
            }
            effect[rider] = json!(1);
            let mut ability = AbilityIR {
                event: event.into(), active_zone: zone.into(), effects: vec![effect.clone()],
                capability_dependencies: [
                    "permanent.tap_state.fixed_set", "untap.step.prohibit_next_controller",
                    "target.revalidate_resolution", "counter.producer.saga_lore",
                    "permanent.tap_state.opponent_nonland_untap_snapshot",
                    "trigger.condition.source_entry_cast_hand",
                ].into_iter().map(str::to_owned).collect(),
                event_condition: (rider == nonblue_key).then(|| json!({
                    "field":"source_entry_cast_by_controller", "op":"eq", "origin":"hand", "value":true
                })),
                ..AbilityIR::default()
            };
            let targets: Vec<_> = target.into_iter().collect();
            let lower = |ability: &AbilityIR| {
                let mut ctx = LoweringContext::new(&record, &program, 6);
                ctx.current_ability = Some(ability);
                lower_set_public_tap_state(&ctx, ability.effects[0].as_object().unwrap(), &targets, &mut vec![])
            };
            assert!(matches!(lower(&ability).unwrap(),
                Operation::TapPublicSetAndProhibitUntap { use_target_player_untap, .. }
                    if use_target_player_untap == target_bound));
            ability.effects[0]["tapped"] = json!(false);
            assert!(lower(&ability).is_err());
            ability.effects[0]["tapped"] = json!(true);
            ability.effects[0][rider] = json!(2);
            assert!(lower(&ability).is_err());
        }
    }

    #[test]
    fn lowers_actor_untap_lands() {
        let op = lower(
            6,
            plain_effect("actor", false, Value::Null, &["land"], false),
            &[],
        )
        .expect("actor untap lands should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(!tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.types_all, vec![CardType::Land]);
                assert!(!predicate.exclude_source);
                assert!(!predicate.include_phased_out);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_opponents_tap_creatures() {
        let op = lower(
            6,
            plain_effect("opponents", false, Value::Null, &["creature"], true),
            &[],
        )
        .expect("opponents tap creatures should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::Opponent);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_any_tap_creatures_exclude_source() {
        let op = lower(
            6,
            plain_effect("any", true, Value::Null, &["creature"], true),
            &[],
        )
        .expect("any tap creatures with exclude_source should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert!(predicate.exclude_source);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_player_tap_lands() {
        let op = lower(
            6,
            plain_effect("target_player", false, json!("$target.0"), &["land"], true),
            &[TargetRequirement::Player],
        )
        .expect("target_player tap lands should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, Some(0));
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert_eq!(predicate.types_all, vec![CardType::Land]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_opponent_tap_creatures() {
        let op = lower(
            6,
            plain_effect(
                "target_player",
                false,
                json!("$target.0"),
                &["creature"],
                true,
            ),
            &[TargetRequirement::OpponentPlayer],
        )
        .expect("target_player with OpponentPlayer target should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, Some(0));
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn rejects_schema_below_v6() {
        assert!(
            lower(
                5,
                plain_effect("actor", false, Value::Null, &["land"], false),
                &[]
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_extra_combat_and_versioned_snapshot_riders() {
        let extra_combat = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": true
        });
        assert!(lower(6, extra_combat, &[]).is_err());

        for rider in [
            "while_source_remains_tapped",
            "target_unspent_mana_version",
            "untargeted_controller_untap_snapshot_version",
            "target_opponent_nonland_untap_snapshot_version",
            "combat_player_land_tap_version",
            "target_player_creature_untap_snapshot_version",
            "defending_player_untap_set_version",
            "mana_tapped_player_land_tap_version",
            "enchanted_player_attack_untap_version",
        ] {
            let mut val = plain_effect("actor", false, Value::Null, &["land"], false);
            val.as_object_mut().unwrap().insert(rider.into(), json!(1));
            assert!(lower(6, val, &[]).is_err(), "should reject rider {rider}");
        }
    }


    #[test]
    fn lowers_closed_extra_combat_after_untap_variants() {
        let cases = [
            (
                1,
                "controlled_creatures",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::None,
            ),
            (
                3,
                "own_combat_only",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn,
                ExtraCombatRider::None,
            ),
            (
                5,
                "controlled_creatures_main_pair",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::CombatAndMainAfterMain,
                ExtraCombatRider::None,
            ),
            (
                7,
                "attacking_creatures_with_keywords",
                ExtraCombatUntapScope::AttackingCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
            ),
            (
                10,
                "power_damage_controlled_untap_and_first_own_combat",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                ExtraCombatRider::None,
            ),
            (
                14,
                "goad_attackers",
                ExtraCombatUntapScope::AttackingCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::GoadAttackingCreatures,
            ),
            (
                15,
                "controlled_keywords_main_pair",
                ExtraCombatUntapScope::None,
                ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
            ),
        ];
        for (version, field, untap, phase_mode, rider) in cases {
            let mut followup = serde_json::Map::new();
            followup.insert("schema_version".into(), json!(version));
            followup.insert(field.into(), json!(true));
            let val = json!({
                "op": "set_public_tap_state",
                "tapped": false,
                "extra_combat_after_untap": Value::Object(followup),
            });
            let op = lower(6, val, &[]).unwrap_or_else(|e| panic!("v{version}: {}", e.message));
            assert_eq!(
                op,
                Operation::ScheduleExtraCombat {
                    plan: ExtraCombatPlan {
                        untap,
                        phase_mode,
                        rider,
                    }
                }
            );
        }
        // Unknown version fails closed.
        let unknown = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": { "schema_version": 99, "controlled_creatures": true }
        });
        assert!(lower(6, unknown, &[]).is_err());
    }

    #[test]
    fn lowers_w9_extra_combat_after_untap_variants_and_fails_closed() {
        // v2: Combat Celebrant
        let v2 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 2,
                "exclude_source_card": "$source.zone_object"
            }
        });
        assert_eq!(
            lower(6, v2, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // v9: Karlach, Fury of Avernus
        let v9 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 9,
                "first_combat_attacking_creatures_first_strike": true
            }
        });
        assert_eq!(
            lower(6, v9, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::AttackingCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
                }
            }
        );

        // v11: Godo, Bandit Warlord
        let v11 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": true,
                "source_card": "$source.zone_object"
            }
        });
        assert_eq!(
            lower(6, v11, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // v12: Hexplate Wallbreaker
        let v12 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 12,
                "first_combat_equipped_all_attackers": true
            }
        });
        assert_eq!(
            lower(6, v12, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::AttackingCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, 6);
        // v8: Genji Glove (op: "untap")
        let v8 = json!({
            "op": "untap",
            "extra_combat_after_untap": {
                "schema_version": 8,
                "first_combat_equipped_attacker": {
                    "kind": "source_attachment",
                    "relation": "equipped_object",
                    "required_card_type": "creature",
                    "schema_version": 1
                }
            }
        });
        assert_eq!(
            lower_untap_extra_combat_after_untap(&ctx, v8.as_object().unwrap(), &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::EquippedCreature,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // Fail-closed checks: v8 rejected under set_public_tap_state, bad refs/flags/targets rejected.
        assert!(lower(6, v8.clone(), &[]).is_err());
        assert!(
            lower_untap_extra_combat_after_untap(
                &ctx,
                v8.as_object().unwrap(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        let mut v8_enchanted = v8.clone();
        v8_enchanted["extra_combat_after_untap"]["first_combat_equipped_attacker"]["relation"] =
            json!("enchanted_object");
        assert!(
            lower_untap_extra_combat_after_untap(&ctx, v8_enchanted.as_object().unwrap(), &[]).is_err()
        );
        let mut v8_extra_key = v8;
        v8_extra_key
            .as_object_mut()
            .unwrap()
            .insert("tapped".into(), json!(false));
        assert!(
            lower_untap_extra_combat_after_untap(&ctx, v8_extra_key.as_object().unwrap(), &[]).is_err()
        );
        let bad_v2_source = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 2,
                "exclude_source_card": "$target.0"
            }
        });
        assert!(lower(6, bad_v2_source, &[]).is_err());
        let bad_v11_flag = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": false,
                "source_card": "$source.zone_object"
            }
        });
        assert!(lower(6, bad_v11_flag, &[]).is_err());
        let bad_v11_source = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": true,
                "source_card": "$source.ref"
            }
        });
        assert!(lower(6, bad_v11_source, &[]).is_err());
    }

    #[test]
    fn rejects_invalid_source_zones_phasing_and_targets() {
        let mut bad_source = plain_effect("actor", false, Value::Null, &["land"], false);
        bad_source
            .as_object_mut()
            .unwrap()
            .insert("source".into(), json!("$target.0"));
        assert!(lower(6, bad_source, &[]).is_err());

        let mut bad_zone = plain_effect("actor", false, Value::Null, &["land"], false);
        bad_zone["set"]["query"]["zones"] = json!(["graveyard"]);
        assert!(lower(6, bad_zone, &[]).is_err());

        let mut phased = plain_effect("actor", false, Value::Null, &["land"], false);
        phased["set"]["query"]["include_phased_out"] = json!(true);
        assert!(lower(6, phased, &[]).is_err());

        // Non-target_player with non-empty targets or non-null target_controller.
        assert!(
            lower(
                6,
                plain_effect("actor", false, Value::Null, &["land"], false),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect("opponents", false, json!("$target.0"), &["creature"], true),
                &[],
            )
            .is_err()
        );

        // target_player missing target or wrong target_controller.
        assert!(
            lower(
                6,
                plain_effect("target_player", false, json!("$target.0"), &["land"], true),
                &[],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect("target_player", false, Value::Null, &["land"], true),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect(
                    "target_player",
                    false,
                    json!("$target.0"),
                    &["creature"],
                    true
                ),
                &[TargetRequirement::PermanentOrPlayer],
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_unknown_controller_relation_and_extra_set_key() {
        assert!(
            lower(
                6,
                plain_effect("self", false, Value::Null, &["land"], false),
                &[],
            )
            .is_err()
        );

        let mut extra_set_key = plain_effect("actor", false, Value::Null, &["land"], false);
        extra_set_key["set"]
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(lower(6, extra_set_key, &[]).is_err());
    }
}


#[cfg(test)]
mod tapped_artifact_cohort {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn bounded_tapped_cohort_accepts_hash_only_face_and_rejects_shifted_span() {
        let text = concat!("{2}, {T}: Tap all other artifacts. ",
            "They don't untap during their controllers' untap steps for as long as this artifact remains tapped.");
        let pin = ring::digest::digest(&ring::digest::SHA256, text.as_bytes())
            .as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        let effect = json!({
            "op":"set_public_tap_state","source":"$source","tapped":true,"while_source_remains_tapped":true,
            "set":{"controller_relation":"any","exclude_source":true,"target_controller":null,
                "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":["artifact"],"types_any":[],"zones":["battlefield"]}}
        });
        let record = CardRecord { oracle_id:"fixture".into(), layout:"normal".into(), type_line:"Artifact".into(),
            oracle_text:text.into(), ..Default::default() };
        let mut program = CardProgram { oracle_id:record.oracle_id.clone(), oracle_source_hash:pin.clone(),
            faces:vec![FaceIR {face_id:"front".into(), type_line:"Artifact".into(), oracle_text_hash:Some(pin),
                ..Default::default() }],
            abilities:vec![AbilityIR {face_id:Some("front".into()), event:"activate".into(), active_zone:"battlefield".into(),
                capability_dependencies:vec!["permanent.tap_state.fixed_set".into(),"untap.step.while_source_remains_tapped".into()],
                effects:vec![effect.clone()], provenance:json!({"source_span":{"line":1,"start":0,"end":text.len()}}),
                ..Default::default() }],
            ..Default::default()
        };
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record,program,6).for_ability(ability).unwrap().for_instruction(0);
            lower_set_public_tap_state(&ctx,ability.effects[0].as_object().unwrap(),&[],&mut vec![])
        };
        assert!(matches!(lower(&program).unwrap(), Operation::TapSelectionWhileSourceRemainsTapped { predicate }
            if predicate.exclude_source && predicate.types_all == [_np_rules_native::game::artifacts::CardType::Artifact]));
        program.abilities[0].effects[0]["set"]["exclude_source"] = json!(false);
        assert!(lower(&program).is_err());
        program.abilities[0].effects[0] = effect;
        program.abilities[0].provenance["source_span"]["start"] = json!(1);
        assert!(lower(&program).is_err());
        program.abilities[0].provenance["source_span"]["start"] = json!(0);
        program.faces[0].oracle_text_hash = Some("0".repeat(64));
        assert!(lower(&program).is_err());
    }
}
