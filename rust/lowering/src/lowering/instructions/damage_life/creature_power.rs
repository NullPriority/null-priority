//! Creature power damage lowerers (creature_power_damage, ight, ite).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, PowerDamageParticipantRef};
use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::instructions::helpers::is_event_zone;
use crate::lowering::targets::is_creature_target_list;

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

pub(super) fn lower_tapped_creature_power_to_its_controller(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use crate::lowering::context::is_spell_source;
    let err_frame = || err("creature-to-controller damage needs the original untapped creature and exact tap prelude");
    let ability = ctx.current_ability.ok_or_else(err_frame)?;
    let raw = serde_json::json!({"op":"creature_power_damage","kind":"bite",
        "source":"$target.0","source_lki":null,
        "target":{"kind":"target_controller_information","schema_version":1,"index":0},
        "target_must_be_creature":false
    });
    let tap = serde_json::json!({"op":"tap","card":"$target.0"});
    let expected = ObjectPredicate { zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
        tapped: Some(false), ..Default::default() };
    if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(1)
        || raw.as_object() != Some(map) || ability.effects != [tap, raw]
        || !matches!(targets, [TargetRequirement::Object { predicate }] if
            *predicate == expected || *predicate == (ObjectPredicate {
                types_any: vec![], types_all: vec![CardType::Creature], ..expected.clone()
            }))
        || !["damage.creature_power.prepared_sequence","damage.creature_power.fixed_interaction",
            "damage.amount.positive","damage.result.player_life","permanent.tap.effect",
            "resolution.target_controller_information","state_query.permanent.public_state_predicate",
            "target.revalidate_resolution"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err_frame());
    }
    Ok(Operation::CreaturePowerDamageBy {
        source: PowerDamageParticipantRef::Target { slot: 0 },
        recipient: PowerDamageParticipantRef::ControllerOfTarget { slot: 0 },
        mode: CreatureDamageMode::OneSided,
    })
}

pub(super) fn lower_source_power_to_opponents_on_combat_or_spell_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
    use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
    use _np_rules_native::game::events::{BlockSubject, Timing};
    use crate::lowering::triggers::combat::attack_or_target;
    let ability = ctx.current_ability.ok_or_else(|| err("opponent damage requires its source trigger"))?;
    if !targets.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || attack_or_target::attacks_blocks_spell_target_damage().as_object() != Some(map)
        || !["damage.amount.positive", "damage.creature_power.fixed_interaction",
            "damage.creature_power.source_opponents", "damage.source.stack_current_or_lki",
            "damage.result.player_life"].iter().all(|cap| ctx.has_capability(cap))
        || !attack_or_target::lower_self_attack_or_spell_target(ctx.schema_version, ability)?
            .is_some_and(|event| matches!(event.subscriptions(),
                [_, block, _] if matches!(block.timing, Timing::Block { subject: BlockSubject::Source })))
    {
        return Err(err("opponent damage requires its exact source attack, block or spell-target trigger"));
    }
    Ok(Operation::DamageBatch { batch: DamageBatch {
        amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
        recipients: vec![RecipientRef::Opponents],
    }})
}

pub(super) fn lower_source_power_damage_to_opposing_caster(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
    use _np_rules_native::game::artifacts::RecipientRef;

    let expected = serde_json::json!({
        "op":"creature_power_damage","kind":"bite","source":"$source",
        "source_lki":"$context.creature_power_damage_source_lki",
        "target":"$context.player","target_must_be_creature":false,
    });
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !crate::lowering::context::is_event_zone(ctx, "spell.cast", "battlefield")
        || !targets.is_empty() || expected.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.target_schema.is_none()
                && ability.event_condition == Some(serde_json::json!({"all":[
                    {"field":"controller","op":"ne","value":"$source.controller"},
                    {"not":{"field":"types","op":"contains_any","value":["creature"]}}
                ]}))
                && ability.effects.as_slice() == std::slice::from_ref(&expected)
        })
        || ![
            "damage.amount.positive", "damage.creature_power.fixed_interaction", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "resolution.event_player.fixed_damage",
            "resolution.event_player.fixed_result", "trigger.event.normalized_spell_cast",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("source power damage requires the exact trigger for an opponent's noncreature cast"));
    }
    Ok(Operation::DamageToAmount {
        amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
        recipient: RecipientRef::ContextPlayer,
    })
}

pub(crate) fn lower_enchanted_fight(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use super::creature_power_power_damage_ext::{
        CreaturePowerDamageExtSpec, PowerDamageKind, PowerDamageSourceRef, PowerDamageTargetRef,
        TargetedPowerDamageSpec, parse_creature_power_damage_ext_v6,
    };
    use _np_rules_native::game::artifacts::{ControllerRelation, action_targets::{TargetCount, TargetGroupId}};
    let parsed = parse_creature_power_damage_ext_v6(ctx.schema_version, map)?;
    if !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !ctx.face.map_or(ctx.record.type_line.as_str(), |face| face.type_line.as_str())
            .split_whitespace().any(|word| word == "Aura")
        || ctx.current_mode.is_some()
        || !matches!(parsed, CreaturePowerDamageExtSpec::Targeted(TargetedPowerDamageSpec {
            kind: PowerDamageKind::Fight, schema_version: None, source: PowerDamageSourceRef::SourceAttachment(_),
            source_lki: None, target: PowerDamageTargetRef::Target0, target_must_be_creature: true,
            recipient_is_original_source: false,
        }))
        || ![
            "damage.amount.positive", "damage.creature_power.fixed_interaction", "damage.result.multitype_permanent",
            "target.revalidate_resolution", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("enchanted fight requires a single Aura entry trigger and its enchanted creature"));
    }
    let opponent_creature = |req: &TargetRequirement| {
        is_creature_target_list(std::slice::from_ref(req))
            && matches!(req, TargetRequirement::Object { predicate }
                if predicate.controller == ControllerRelation::Opponent)
    };
    let target = match (targets, groups) {
        ([req], []) if opponent_creature(req) => Some(0),
        ([], [group]) if group.id == TargetGroupId(0) && group.count == TargetCount::up_to(1)
            && group.division.is_none() && group.division_spec.is_none() && opponent_creature(&group.requirement)
            && !ctx.has_instruction_children() => None,
        _ => return Err(err("enchanted fight requires exactly one opposed creature role, with its authored cardinality")),
    };
    Ok(Operation::FightWithEnchantedCreature { target })
}

pub(super) fn lower_creature_cohort_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::ControllerRelation;
    use super::creature_power_power_damage_ext::{
        CreaturePowerDamageExtSpec, parse_creature_power_damage_ext_v6,
    };
    if !crate::lowering::context::is_spell_source(ctx) || ctx.has_instruction_children()
        || !ctx.has_capability("damage.amount.positive")
        || !ctx.has_capability("damage.result.player_life")
    {
        return Err(err("creature cohort damage requires its resolving spell"));
    }
    match parse_creature_power_damage_ext_v6(ctx.schema_version, map)? {
        CreaturePowerDamageExtSpec::TargetPowerCreaturesAndOpponents { .. }
            if ctx.current_mode.is_none()
                && is_creature_target_list(targets)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.controller == ControllerRelation::ContextController)
                && ctx.has_capability("damage.creature_power.targeted_creatures_and_opponents")
                && ctx.has_capability("damage.batch.fixed_set")
                && ctx.has_capability("target.revalidate_resolution")
                && ctx.has_capability("damage.result.multitype_permanent") =>
            Ok(Operation::TargetPowerToOtherCreaturesAndOpponents { target: 0 }),
        CreaturePowerDamageExtSpec::ControllerSet { amount, .. } if targets.is_empty()
            && ctx.has_capability("damage.creature_controller.simultaneous_fixed_set") =>
            Ok(Operation::CreatureCohortDamageToControllers { amount }),
        _ => Err(err("creature cohort damage received invalid source or recipient roles")),
    }
}

/// The cohort deals each hit to its own source using pre-commit characteristics.
pub(super) fn lower_simultaneous_creature_self_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::context::is_spell_source;
    super::creature_power_power_damage_ext::parse_creature_power_damage_ext_v6(ctx.schema_version, map)?;
    if !is_spell_source(ctx) || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(|ability| {
            ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
        })
        || ![
            "damage.amount.positive",
            "damage.creature_power.simultaneous_self_set",
            "damage.result.multitype_permanent",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("self damage cohort requires one untargeted resolving spell"));
    }
    Ok(Operation::CreaturePowerDamageBy {
        source: PowerDamageParticipantRef::EachCreature,
        recipient: PowerDamageParticipantRef::Itself,
        mode: CreatureDamageMode::OneSided,
    })
}

/// Use the event subject's current power or its exact battlefield departure.
pub(in crate::lowering::instructions) fn lower_optional_blocked_attacker_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::recipient::{OptionalControlled, RecipientRef};
    use crate::lowering::targets::is_creature_target_list;
    let Some([damage]) = map.get("effects").and_then(Value::as_array).map(Vec::as_slice) else {
        return Ok(None);
    };
    if damage.get("skip_combat_assignment_this_turn") != Some(&Value::Bool(true)) {
        return Ok(None);
    }
    let fail = || err("optional blocked-attacker damage requires its declared creature and target");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !is_creature_target_list(targets)
        || ability.active_zone != "battlefield" || ability.event != "creature.becomes_blocked"
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || !matches!(ability.event_condition.as_ref(), Some(condition) if
            *condition == serde_json::json!({"field":"card","op":"eq","value":"$source.ref"})
            || *condition == serde_json::json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"})
                && ctx.has_capability("attachment.reference.current_or_lki"))
        || !["combat.damage.participation.strike_steps","damage.amount.positive",
            "damage.creature_power.fixed_interaction","damage.result.multitype_permanent",
            "damage.source.event_object_current_or_lki","damage.source.stack_current_or_lki",
            "effect.choice.optional_fixed","resolution.event_object.fixed_result","target.revalidate_resolution",
            "trigger.effect.fixed_event","trigger.event.normalized_public_action","trigger.placement.apnap"]
            .iter().all(|cap| ctx.has_capability(cap))
        || Some(map) != serde_json::json!({
            "op":"offer_optional_effect","player":"$controller","effects":[{
                "kind":"bite","op":"creature_power_damage","schema_version":3,"skip_combat_assignment_this_turn":true,
                "source":"$context.card","source_lki":"$context.occurrence_power_damage_lki",
                "target":"$target.0","target_must_be_creature":true,
            }]
        }).as_object()
    {
        return Err(fail());
    }
    Ok(Some(Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller,
        body: vec![Operation::DamageFromBlockedAttacker { target: 0 },
            Operation::SuppressOccurrenceCombatDamage],
    }}))
}

pub(super) fn lower_occurrence_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use super::creature_power_power_damage_ext::{
        CreaturePowerDamageExtSpec, PowerDamageKind, PowerDamageSourceLki, PowerDamageSourceRef,
        PowerDamageTargetRef, TargetedPowerDamageSpec, parse_creature_power_damage_ext_v6,
    };
    use _np_rules_native::game::artifacts::quantity::{
        AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
    };

    let parsed = parse_creature_power_damage_ext_v6(ctx.schema_version, map)?;
    let Some(ability) = ctx.current_ability else {
        return Err(err("occurrence power damage requires its triggering ability"));
    };
    if let Some(operation) = super::death_power::lower(ctx, ability, map, targets)? {
        return Ok(operation);
    }
    if ability.active_zone != "battlefield" || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || !matches!(parsed, CreaturePowerDamageExtSpec::Targeted(TargetedPowerDamageSpec {
            kind: PowerDamageKind::Bite, schema_version: Some(3),
            source: PowerDamageSourceRef::ContextCard,
            source_lki: Some(PowerDamageSourceLki::OccurrencePowerDamageLki),
            target: PowerDamageTargetRef::Target0, target_must_be_creature: false,
            recipient_is_original_source: false,
        }))
        || ![
            "damage.amount.positive", "damage.creature_power.fixed_interaction",
            "damage.result.multitype_permanent", "damage.result.player_life",
            "damage.source.stack_current_or_lki", "resolution.event_object.fixed_result",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("occurrence power damage requires its exact per-object zone trigger"));
    }
    match (ability.event.as_str(), targets) {
        ("creature.enter" | "permanent.enter", [TargetRequirement::AnyTarget])
            if ctx.has_capability("target.public.player_or_damageable_permanent") => {}
        ("creature.dies", [TargetRequirement::PlayerOrPlaneswalker])
            if ctx.has_capability("target.revalidate_resolution") => {}
        _ => return Err(err("occurrence power damage received an unsupported target or event")),
    }
    Ok(Operation::DamageFromOccurrence {
        target: 0,
        amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::CurrentOrDeparture,
        }),
    })
}

/// Standalone `fight` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: "fight"`).
pub(crate) fn lower_fight(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `fight` opcode is unsupported; use `creature_power_damage` with `kind: \"fight\"`",
    ))
}

/// Standalone `bite` opcode — fails closed (canonical corpus uses
/// `creature_power_damage` with `kind: \"bite\"`; riders `source_lki`,
/// `recipient_is_original_source`, and `power_multiplier` are also unlowered).
pub(crate) fn lower_bite(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "standalone `bite` opcode is unsupported; use `creature_power_damage` with `kind: \"bite\"`",
    ))
}

/// Lower solo `creature_power_damage` (`source: "$source"`, `target: "$target.0"`)
/// into [`Operation::CreaturePowerDamageBy`].
///
/// Corpus audit (`corpus_enriched_jsonl`): 43 solo shapes share exact 6-key form
/// `{"op": "creature_power_damage", "kind": "fight"|"bite", "source": "$source",
/// "source_lki": "$context.creature_power_damage_source_lki", "target": "$target.0",
/// "target_must_be_creature": true|false}`:
/// - 21 `fight` (`target_must_be_creature: true`) -> `CreatureDamageMode::Fight`
/// - 13 `bite` (`target_must_be_creature: true`) -> `CreatureDamageMode::OneSided`
/// - 9 `bite` (`target_must_be_creature: false`) -> `CreatureDamageMode::OneSided`
///
/// Requires schema v6+ and exactly 1 target requirement (creature when
/// `target_must_be_creature` is `true`, battlefield object or a verified any-target activation when `false`).
/// Extra riders (`power_multiplier`, `recipient_is_original_source`,
/// `skip_combat_assignment_this_turn`, etc.) fail closed.
pub(crate) fn lower_creature_power_damage_solo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "solo creature_power_damage requires schema version 6+",
        ));
    }
    require_exact_keys(
        "creature_power_damage",
        map,
        &[
            "op",
            "kind",
            "source",
            "source_lki",
            "target",
            "target_must_be_creature",
        ],
    )?;
    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "solo creature_power_damage requires `source: \"$source\"`",
        ));
    }
    if str_field(map, "target") != Some("$target.0") {
        return Err(err(
            "solo creature_power_damage requires `target: \"$target.0\"`",
        ));
    }
    let lki_ok = match map.get("source_lki") {
        Some(Value::Null) => true,
        Some(Value::String(s)) => s == "$context.creature_power_damage_source_lki",
        _ => false,
    };
    if !lki_ok {
        return Err(err(
            "solo creature_power_damage `source_lki` must be null or \"$context.creature_power_damage_source_lki\"",
        ));
    }
    let target_must_be_creature = map
        .get("target_must_be_creature")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            err("solo creature_power_damage `target_must_be_creature` must be a boolean")
        })?;
    let mode = match str_field(map, "kind") {
        Some("fight") => {
            if !target_must_be_creature {
                return Err(err(
                    "solo fight creature_power_damage requires `target_must_be_creature: true`",
                ));
            }
            CreatureDamageMode::Fight
        }
        Some("bite") => CreatureDamageMode::OneSided,
        other => {
            return Err(err(format!(
                "solo creature_power_damage unsupported `kind`: {other:?}"
            )));
        }
    };
    if target_must_be_creature {
        if !is_creature_target_list(targets) {
            return Err(err(
                "solo creature_power_damage requires exactly 1 creature target requirement",
            ));
        }
    } else if matches!(targets, [TargetRequirement::AnyTarget]) {
        if map["source_lki"].as_str() != Some("$context.creature_power_damage_source_lki")
            || ctx.current_ability.is_none_or(|ab| {
                ab.event != "activate" || ab.active_zone != "battlefield"
            })
            || ![
                "damage.amount.positive",
                "damage.creature_power.fixed_interaction",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "target.revalidate_resolution",
            ]
            .iter()
            .all(|cap| ctx.has_capability(cap))
        {
            return Err(err(
                "any-target power damage requires a battlefield activation with source LKI and damage capabilities",
            ));
        }
    } else if targets.len() != 1 || !targets[0].is_battlefield_object() {
        return Err(err(
            "solo bite creature_power_damage with `target_must_be_creature: false` requires exactly 1 permanent target requirement",
        ));
    }
    Ok(Operation::CreaturePowerDamageBy {
        source: PowerDamageParticipantRef::Source,
        recipient: PowerDamageParticipantRef::Target { slot: 0 },
        mode,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let type_line = if event == "resolve" {
            "Sorcery"
        } else {
            "Creature"
        }
        .to_string();
        let record = CardRecord {
            oracle_id: "card-w9".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{W}".to_string()),
            oracle_text: String::new(),
            oracle_text_hash: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            colors: Vec::new(),
            color_indicator: None,
            keywords: Vec::new(),
            produced_mana: Vec::new(),
            layout: None,
            side: None,
        };
        let program = CardProgram {
            oracle_id: "card-w9".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    type Handler = fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>;

    fn run_handler(
        handler: Handler,
        schema_version: u16,
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn enchanted_fight_preserves_its_opposed_role_and_optional_announcement() {
        use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use _np_rules_native::game::state::Zone;
        let effect = json!({"op":"creature_power_damage","kind":"fight","source":{
            "kind":"source_attachment","relation":"enchanted_object","required_card_type":"creature",
            "schema_version":1},"source_lki":null,"target":"$target.0","target_must_be_creature":true});
        let (mut record, mut program) = make_ctx_data("permanent.enter.self","battlefield",vec![effect.clone()]);
        record.type_line = "Enchantment — Aura".into();
        program.faces[0].type_line = record.type_line.clone();
        program.abilities[0].capability_dependencies = [
            "damage.amount.positive", "damage.creature_power.fixed_interaction", "damage.result.multitype_permanent",
            "target.revalidate_resolution", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let opposed = TargetRequirement::Object { predicate: ObjectPredicate {
            zones:vec![Zone::Battlefield],types_any:vec![CardType::Creature],
            controller:ControllerRelation::Opponent,..Default::default()
        }};
        assert_eq!(lower_enchanted_fight(&ctx,effect.as_object().unwrap(),std::slice::from_ref(&opposed),&[]).unwrap(),
            Operation::FightWithEnchantedCreature { target:Some(0) });
        let group=TargetGroup::new(TargetGroupId(0),opposed,TargetCount::up_to(1));
        assert_eq!(lower_enchanted_fight(&ctx,effect.as_object().unwrap(),&[],&[group]).unwrap(),
            Operation::FightWithEnchantedCreature { target:None });
        assert!(lower_enchanted_fight(&ctx,effect.as_object().unwrap(),&[TargetRequirement::Creature],&[]).is_err());
        let mut wrong=effect;
        wrong["source"]["relation"]=json!("equipped_object");
        assert!(lower_enchanted_fight(&ctx,wrong.as_object().unwrap(),&[],&[]).is_err());
    }

    #[test]
    fn creature_cohort_damage_binds_distinct_spell_recipient_roles() {
        use _np_rules_native::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use _np_rules_native::game::state::Zone;
        let sweep = json!({"kind":"target_power_creatures_and_opponents","op":"creature_power_damage",
            "schema_version":8,"source":"$target.0"});
        let (record, mut program) = make_ctx_data("resolve","stack",vec![sweep.clone()]);
        program.abilities[0].capability_dependencies = [
            "damage.amount.positive","damage.result.player_life",
            "damage.creature_power.targeted_creatures_and_opponents","damage.batch.fixed_set",
            "target.revalidate_resolution","damage.result.multitype_permanent",
            "damage.creature_controller.simultaneous_fixed_set",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record,&program,6).for_ability(&program.abilities[0]).unwrap();
        let controlled = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        }};
        assert_eq!(lower_creature_cohort_damage(&ctx,sweep.as_object().unwrap(),&[controlled]).unwrap(),
            Operation::TargetPowerToOtherCreaturesAndOpponents { target: 0 });
        assert!(lower_creature_cohort_damage(&ctx,sweep.as_object().unwrap(),&[TargetRequirement::Creature]).is_err());
        let each = json!({"kind":"controller_set","op":"creature_power_damage","schema_version":6,"amount":1});
        assert_eq!(lower_creature_cohort_damage(&ctx,each.as_object().unwrap(),&[]).unwrap(),
            Operation::CreatureCohortDamageToControllers { amount: 1 });
        assert!(lower_creature_cohort_damage(&ctx,each.as_object().unwrap(),&[TargetRequirement::Player]).is_err());
    }

    #[test]
    fn simultaneous_creature_self_damage_requires_the_exact_untargeted_spell() {
        let effect = json!({"op":"creature_power_damage","kind":"self_set","schema_version":5});
        let (record, mut program) = make_ctx_data("resolve", "stack", vec![effect.clone()]);
        program.abilities[0].capability_dependencies = [
            "damage.amount.positive",
            "damage.creature_power.simultaneous_self_set",
            "damage.result.multitype_permanent",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let lower = |value: &Value, targets: &[TargetRequirement]| {
            super::super::lower_creature_power_damage(
                &ctx, value.as_object().unwrap(), targets, &mut Vec::new(),
            )
        };
        assert_eq!(lower(&effect, &[]).unwrap(), Operation::CreaturePowerDamageBy {
            source: PowerDamageParticipantRef::EachCreature,
            recipient: PowerDamageParticipantRef::Itself,
            mode: CreatureDamageMode::OneSided,
        });
        assert!(lower(&effect, &[TargetRequirement::Creature]).is_err());
        let mut altered = effect.clone();
        altered["schema_version"] = json!(6);
        assert!(lower(&altered, &[]).is_err());
        altered["schema_version"] = json!(5);
        altered["source"] = json!("$source");
        assert!(lower(&altered, &[]).is_err());
    }

    #[test]
    fn occurrence_power_damage_seals_zone_role_and_target_category() {
        use _np_rules_native::game::artifacts::quantity::{
            AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
        };
        let effect = json!({"op":"creature_power_damage","schema_version":3,"kind":"bite",
            "source":"$context.card","source_lki":"$context.occurrence_power_damage_lki",
            "target":"$target.0","target_must_be_creature":false});
        for (event, target, wrong) in [
            ("creature.enter", TargetRequirement::AnyTarget, TargetRequirement::PlayerOrPlaneswalker),
            ("creature.dies", TargetRequirement::PlayerOrPlaneswalker, TargetRequirement::AnyTarget),
        ] {
            let (record, mut program) = make_ctx_data(event, "battlefield", vec![effect.clone()]);
            program.abilities[0].capability_dependencies = [
                "damage.amount.positive", "damage.creature_power.fixed_interaction",
                "damage.result.multitype_permanent", "damage.result.player_life",
                "damage.source.stack_current_or_lki", "resolution.event_object.fixed_result",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "target.public.player_or_damageable_permanent", "target.revalidate_resolution",
            ].into_iter().map(str::to_owned).collect();
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let lower = |node: &Value, targets: &[TargetRequirement]| {
                super::super::lower_creature_power_damage(
                    &ctx, node.as_object().unwrap(), targets, &mut Vec::new(),
                )
            };
            assert_eq!(lower(&effect, std::slice::from_ref(&target)).unwrap(),
                Operation::DamageFromOccurrence {
                    target: 0,
                    amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    }),
                });
            assert!(lower(&effect, &[wrong]).is_err());
            let mut bad = effect.clone();
            bad["source_lki"] = json!("$context.creature_power_damage_source_lki");
            assert!(lower(&bad, &[target]).is_err());
        }
    }

    #[test]
    fn lower_creature_power_damage_solo_fight_and_bite_v6() {
        let fight = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "fight",
                "source": "$source",
                "source_lki": "$context.creature_power_damage_source_lki",
                "target": "$target.0",
                "target_must_be_creature": true
            }),
            &[TargetRequirement::Creature],
        )
        .expect("solo fight should lower on v6");
        assert_eq!(
            fight,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::Fight,
            }
        );

        let bite_creature = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "bite",
                "source": "$source",
                "source_lki": "$context.creature_power_damage_source_lki",
                "target": "$target.0",
                "target_must_be_creature": true
            }),
            &[TargetRequirement::Creature],
        )
        .expect("solo bite creature-only should lower on v6");
        assert_eq!(
            bite_creature,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );

        let bite_any = run_handler(
            lower_creature_power_damage_solo,
            6,
            "permanent.enter.self",
            "battlefield",
            json!({
                "op": "creature_power_damage",
                "kind": "bite",
                "source": "$source",
                "source_lki": null,
                "target": "$target.0",
                "target_must_be_creature": false
            }),
            &[TargetRequirement::Planeswalker],
        )
        .expect("solo bite non-creature permanent should lower on v6");
        assert_eq!(
            bite_any,
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );
    }

    #[test]
    fn any_target_power_damage_requires_activation_lki_and_player_capability() {
        let effect = json!({
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$source",
            "source_lki": "$context.creature_power_damage_source_lki",
            "target": "$target.0",
            "target_must_be_creature": false
        });
        let (record, mut program) = make_ctx_data("activate", "battlefield", vec![effect.clone()]);
        program.abilities[0].capability_dependencies = vec![
            "damage.amount.positive".into(),
            "damage.creature_power.fixed_interaction".into(),
            "damage.result.multitype_permanent".into(),
            "target.revalidate_resolution".into(),
            "damage.result.player_life".into(),
        ];
        let lower = |program: &CardProgram, effect: &Value| {
            let base = LoweringContext::new(&record, program, 6);
            let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_creature_power_damage_solo(
                &ctx,
                effect.as_object().unwrap(),
                &[TargetRequirement::AnyTarget],
                &mut Vec::new(),
            )
        };
        assert_eq!(
            lower(&program, &effect).unwrap(),
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::Target { slot: 0 },
                mode: CreatureDamageMode::OneSided,
            }
        );
        let mut missing_lki = effect.clone();
        missing_lki["source_lki"] = Value::Null;
        assert!(lower(&program, &missing_lki).is_err());
        program.abilities[0].event = "permanent.enter.self".into();
        assert!(lower(&program, &effect).is_err());
        program.abilities[0].event = "activate".into();
        program.abilities[0].capability_dependencies.pop();
        assert!(lower(&program, &effect).is_err());
    }

    #[test]
    fn lower_creature_power_damage_solo_rejects_bad_schema_and_riders() {
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                5,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "fight",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": true
                }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "fight",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": false
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
        assert!(
            run_handler(
                lower_creature_power_damage_solo,
                6,
                "permanent.enter.self",
                "battlefield",
                json!({
                    "op": "creature_power_damage",
                    "kind": "bite",
                    "source": "$source",
                    "source_lki": "$context.creature_power_damage_source_lki",
                    "target": "$target.0",
                    "target_must_be_creature": true,
                    "power_multiplier": 2
                }),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }
}
