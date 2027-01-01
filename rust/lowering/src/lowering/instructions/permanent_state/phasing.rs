//! Verbatim split of `phase_out_permanent` lowering from `w9_exact_copy_phase_ops.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

pub(crate) fn lower_phase_out_group(
    ctx: &LoweringContext<'_>,
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
    effect: &Value,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::TargetGroup;
    let Some(ab) = ctx.current_ability else { return Err(err("phase group lacks an ability")); };
    let other_creatures = match (ab.event.as_str(), ab.active_zone.as_str()) {
        ("resolve", "stack") => false,
        ("permanent.enter.self", "battlefield") => true,
        _ => return Err(err("unsupported phase group source")),
    };
    if ctx.schema_version != 6 || ab.effects.as_slice() != std::slice::from_ref(effect)
        || groups != [TargetGroup::controlled_phase_out_group(other_creatures)]
        || (!other_creatures && !ab.has_capability("target.permanent.characteristic_predicate"))
        || !["target.cardinality.any_number", "target.revalidate_resolution",
            "permanent.phasing.any_number_target_set", "permanent.phasing.fixed_phase_out",
            "untap.phasing.keyword"]
            .iter().all(|cap| ab.has_capability(cap))
        || effect != &serde_json::json!({
            "op":"phase_out_permanent", "subject":"target_set", "schema_version":3,
            "announced_target_count":true, "cards":"$targets",
            "maximum_targets":{"kind":"selected_target_count","schema_version":1}
        })
    {
        return Err(err("phase-out requires the exact controlled any-number target group"));
    }
    Ok(Operation::PhaseOutTargets {})
}

fn lower_controlled_land_phase_out(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const CLAUSE: &str = "At the beginning of your upkeep, all lands you control phase out.";
    const REMINDER: &str = " (They phase in before you untap during your next untap step.)";
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(err("controlled land phasing requires a verified ability and face"));
    };
    let line = ability.source_line().ok_or_else(|| err("controlled land phasing is missing its source line"))?;
    let printed = line.checked_sub(1)
        .and_then(|index| ctx.record.oracle_text.lines().nth(index as usize));
    let event_condition = serde_json::json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"upkeep"}
    ]});
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(ability)
        || ability.ability_id != format!("trigger:front:n{line}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || !printed.is_some_and(|printed| printed == CLAUSE || printed.strip_suffix(REMINDER) == Some(CLAUSE))
        || ability.event != "step.begin"
        || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&event_condition)
        || ability.trigger_limit.is_some()
        || !ability.modes.is_empty()
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || !["permanent.phasing.fixed_phase_out", "untap.phasing.keyword",
            "trigger.effect.fixed_event", "trigger.placement.apnap"]
            .into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("controlled land phasing requires its exact untargeted controller-upkeep clause"));
    }
    Ok(Operation::PhaseOutControlledLands)
}

fn lower_counted_creature_phase_hold(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const PRINTED: &str = concat!(
        "When this enchantment enters, untap all creatures, then those creatures phase out ",
        "until this enchantment leaves the battlefield. Put a time counter on this enchantment ",
        "for each creature that phased out this way."
    );
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(err("counted creature phasing requires a verified entry ability and face"));
    };
    let line = ability.source_line().ok_or_else(|| err("counted creature phasing is missing its source line"))?;
    let printed = line.checked_sub(1)
        .and_then(|index| ctx.record.oracle_text.lines().nth(index as usize));
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(ability)
        || ability.ability_id != format!("trigger:front:n{line}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || printed != Some(PRINTED)
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.cost_schema.is_some()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ![
            "counter.placement.quantity_replacement",
            "counter.producer.fixed_effect",
            "permanent.phasing.fixed_phase_out",
            "permanent.phasing.untap_creature_set_until_battlefield_departure",
            "permanent.phasing.until_battlefield_departure",
            "permanent.tap_state.fixed_set",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "untap.phasing.keyword",
        ].into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("counted creature phasing requires its exact untargeted entry clause"));
    }
    Ok(Operation::UntapAndHoldCreaturesWithTimeCounters)
}

fn lower_saga_control_phase_hold(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const PRINTED: &str = concat!(
        "I, II — Another target nonland permanent phases out. ",
        "It can't phase in for as long as you control this Saga."
    );
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(err("Saga control phasing requires a verified ability and face"));
    };
    let chapter_suffix = match ability.event.as_str() {
        "saga.chapter.1" => "",
        "saga.chapter.2" => ":chapter:2",
        _ => return Err(err("Saga control phasing requires its printed chapter")),
    };
    let line = ability.source_line().ok_or_else(|| err("Saga control phasing is missing its source line"))?;
    let printed = line.checked_sub(1)
        .and_then(|index| ctx.record.oracle_text.lines().nth(index as usize));
    let target_schema = serde_json::json!({
        "categories":["permanent"],"count":1,"source_exclusion":true,
        "types_none":["land"],"zones":["battlefield"]
    });
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(ability)
        || ability.ability_id != format!("trigger:front:n{line}{chapter_suffix}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || printed != Some(PRINTED)
        || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || !ability.modes.is_empty()
        || ability.target_schema.as_ref() != Some(&target_schema)
        || crate::lowering::targets::lower_targets(ctx, &target_schema)?.as_slice() != targets
        || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ![
            "counter.producer.saga_lore",
            "permanent.phasing.fixed_phase_out",
            "permanent.phasing.source_control_phase_in_restriction",
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
            "trigger.placement.apnap",
            "untap.phasing.keyword",
        ].into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("Saga control phasing requires its exact source and nonland target"));
    }
    Ok(Operation::PhaseOutTargetWhileSourceControlled)
}

fn lower_equipped_creature_phase_out(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    const MATERIAL: &str = "{1}{W}: Equipped creature phases out.";
    const REMINDER: &str = concat!(
        " (Treat it and anything attached to it as though they don't exist until ",
        "its controller's next turn.)"
    );
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(err("equipped phasing requires a verified ability and face"));
    };
    let line = ability.source_line().ok_or_else(|| err("equipped phasing is missing its source line"))?;
    let printed = line.checked_sub(1)
        .and_then(|index| ctx.record.oracle_text.lines().nth(index as usize))
        .map(|line| line.split_once(" — ").map_or(line, |(_, body)| body));
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(ability)
        || !face.type_line.split_once('—').is_some_and(|(types, subtypes)| {
            types.split_whitespace().any(|item| item.eq_ignore_ascii_case("artifact"))
                && subtypes.split_whitespace().any(|item| item.eq_ignore_ascii_case("equipment"))
        })
        || ability.ability_id != format!("ability:ab{line}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || !printed.is_some_and(|printed| printed == MATERIAL || printed.strip_suffix(REMINDER) == Some(MATERIAL))
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || !ability.modes.is_empty()
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ![
            "attachment.reference.current_or_lki",
            "object.reference.source_attachment_information",
            "permanent.phasing.fixed_phase_out",
            "untap.phasing.keyword",
        ].into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("equipped phasing requires the printed Equipment activation"));
    }
    Ok(Operation::PhaseOutEquippedCreature)
}

fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

fn require_target_slot(
    targets: &[TargetRequirement],
    index: usize,
    label: &str,
) -> LoweringResult<()> {
    if index >= targets.len() {
        return Err(err(format!(
            "{label} references `$target.{index}` but only {} target(s) declared",
            targets.len()
        )));
    }
    Ok(())
}

/// Closed validator + fail-closed handler for `phase_out_permanent` (34 corpus rows).
///
/// Covers all 13 mined `subject` values (`source`, `target`, `target_set`,
/// `equipped_creature`, `controlled_permanent_set`, `controlled_land_set`,
/// `spell_target_occurrence`, `untap_and_count_held_creatures`,
/// `target_under_source_control_duration`,
/// `target_until_battlefield_departure`,
/// `target_until_battlefield_departure_untapped`,
/// `target_player_nonland_set`, `target_player_creature_set`).
pub(crate) fn lower_phase_out_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "phase_out_permanent")?;
    let label = "phase_out_permanent";

    let subject = str_field(map, "subject")
        .ok_or_else(|| err("phase_out_permanent missing required string field `subject`"))?;
    let sv = u64_field(map, "schema_version")
        .ok_or_else(|| err("phase_out_permanent missing required integer `schema_version`"))?;

    let spec = match (subject, sv) {
        ("source", 1) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            if !targets.is_empty() {
                return Err(err(
                    "phase_out_permanent `source` does not accept announced targets",
                ));
            }
            let op = Operation::PhaseOutSource;
            op.validate().map_err(|e| err(e.to_string()))?;
            return Ok(op);
        }
        ("controlled_permanent_set", 5) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::ControlledPermanents, duration: UntilControllerNextUntap }"
        }
        ("controlled_land_set", 4) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            return lower_controlled_land_phase_out(ctx, map, targets);
        }
        ("spell_target_occurrence", 9) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            "Operation::PhaseOutPermanent { subject: PhaseSubject::EventSpellTargetOccurrence, duration: UntilControllerNextUntap }"
        }
        ("untap_and_count_held_creatures", 11) => {
            require_exact_keys(map, &["op", "schema_version", "subject"], label)?;
            return lower_counted_creature_phase_hold(ctx, map, targets);
        }
        ("target", 1) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            if targets.len() == 1 && targets[0].is_battlefield_object() {
                return Ok(Operation::PhaseOutPermanent { target: 0 });
            }
            return Err(err(
                "phase_out_permanent `target` lowering requires exactly one battlefield permanent target",
            ));
        }
        ("target_under_source_control_duration", 6) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            return lower_saga_control_phase_hold(ctx, map, targets);
        }
        ("target_until_battlefield_departure", 10) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::Target(0), duration: UntilSourceLeavesBattlefield }"
        }
        ("target_until_battlefield_departure_untapped", 15) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "card") != Some("$target.0") {
                return Err(err("phase_out_permanent `card` must be `$target.0`"));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::Target(0), duration: UntilSourceLeavesBattlefieldUntapped }"
        }
        ("equipped_creature", 14) => {
            require_exact_keys(map, &["op", "card", "schema_version", "subject"], label)?;
            let card = map.get("card").and_then(Value::as_object).ok_or_else(|| {
                err("phase_out_permanent equipped_creature `card` must be an object")
            })?;
            require_exact_keys(
                card,
                &["kind", "relation", "required_card_type", "schema_version"],
                "phase_out_permanent.card",
            )?;
            if str_field(card, "kind") != Some("source_attachment")
                || str_field(card, "relation") != Some("equipped_object")
                || str_field(card, "required_card_type") != Some("creature")
                || u64_field(card, "schema_version") != Some(2)
            {
                return Err(err(
                    "phase_out_permanent equipped_creature `card` does not match closed schema v2",
                ));
            }
            return lower_equipped_creature_phase_out(ctx, map, targets);
        }
        ("target_set", 2 | 3) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "maximum_targets",
                    "announced_target_count",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || bool_field(map, "announced_target_count") != Some(true)
            {
                return Err(err(
                    "phase_out_permanent target_set v2/v3 requires cards=`$targets` and announced_target_count=true",
                ));
            }
            let max_t = map
                .get("maximum_targets")
                .and_then(Value::as_object)
                .ok_or_else(|| {
                    err("phase_out_permanent target_set v2/v3 `maximum_targets` must be object")
                })?;
            if sv == 2 {
                require_exact_keys(
                    max_t,
                    &["coefficient", "kind", "schema_version"],
                    "phase_out_permanent.maximum_targets",
                )?;
                if str_field(max_t, "kind") != Some("cast_x_effect_amount")
                    || u64_field(max_t, "coefficient") != Some(1)
                    || u64_field(max_t, "schema_version") != Some(1)
                {
                    return Err(err(
                        "phase_out_permanent target_set v2 `maximum_targets` must be { kind: \"cast_x_effect_amount\", coefficient: 1, schema_version: 1 }",
                    ));
                }
            } else {
                require_exact_keys(
                    max_t,
                    &["kind", "schema_version"],
                    "phase_out_permanent.maximum_targets",
                )?;
                if str_field(max_t, "kind") != Some("selected_target_count")
                    || u64_field(max_t, "schema_version") != Some(1)
                {
                    return Err(err(
                        "phase_out_permanent target_set v3 `maximum_targets` must be { kind: \"selected_target_count\", schema_version: 1 }",
                    ));
                }
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: false }, duration: UntilControllerNextUntap }"
        }
        ("target_set", 8) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "maximum_targets",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || u64_field(map, "maximum_targets") != Some(1)
            {
                return Err(err(
                    "phase_out_permanent target_set v8 requires cards=`$targets` and maximum_targets=1",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: false }, duration: UntilControllerNextUntap }"
        }
        ("target_set", 16) => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "cards",
                    "include_source",
                    "maximum_targets",
                    "schema_version",
                    "subject",
                ],
                label,
            )?;
            if str_field(map, "cards") != Some("$targets")
                || bool_field(map, "include_source") != Some(true)
                || u64_field(map, "maximum_targets") != Some(1)
            {
                return Err(err(
                    "phase_out_permanent target_set v16 requires cards=`$targets`, include_source=true, maximum_targets=1",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetSet { include_source: true }, duration: UntilControllerNextUntap }"
        }
        ("target_player_nonland_set", 12) => {
            require_exact_keys(
                map,
                &["op", "player", "source", "schema_version", "subject"],
                label,
            )?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "player") != Some("$target.0")
                || str_field(map, "source") != Some("$stack")
            {
                return Err(err(
                    "phase_out_permanent target_player_nonland_set requires player=`$target.0`, source=`$stack`",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetPlayerNonlands(0), duration: UntilControllerNextUntap }"
        }
        ("target_player_creature_set", 13) => {
            require_exact_keys(map, &["op", "player", "schema_version", "subject"], label)?;
            require_target_slot(targets, 0, label)?;
            if str_field(map, "player") != Some("$target.0") {
                return Err(err(
                    "phase_out_permanent target_player_creature_set requires player=`$target.0`",
                ));
            }
            "Operation::PhaseOutPermanent { subject: PhaseSubject::TargetPlayerCreatures(0), duration: UntilControllerNextUntap }"
        }
        (other_subject, other_sv) => {
            return Err(err(format!(
                "phase_out_permanent unsupported (subject=`{other_subject}`, schema_version={other_sv})"
            )));
        }
    };

    Err(err(format!(
        "phase_out_permanent missing artifact variant: {spec}"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::tokens::copy_overrides_exact_copy_phase_ops::lower_offer_temporary_occurrence_copy;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(event: &str, active_zone: &str, effect: Value) -> (CardRecord, CardProgram) {
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            ..Default::default()
        };
        let ability = AbilityIR {
            key: "a0".to_string(),
            ability_id: "a0".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![effect],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            faces: vec![face],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn assert_missing_variant(res: LoweringResult<Operation>, expected_substr: &str) {
        let msg = res.expect_err("expected fail-closed error").message;
        assert!(
            msg.contains("missing artifact variant") && msg.contains(expected_substr),
            "expected missing artifact variant containing `{expected_substr}`, got `{msg}`"
        );
    }

    #[test]
    fn phase_out_permanent_validates_subjects_and_rejects_unknown_version() {
        let src = json!({ "op": "phase_out_permanent", "schema_version": 1, "subject": "source" });
        let (rec, prog) = make_ctx_data("activate", "battlefield", src.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        // Clean single-target battlefield permanent lowers to Operation::PhaseOutPermanent
        let target_op = json!({
            "op": "phase_out_permanent",
            "card": "$target.0",
            "schema_version": 1,
            "subject": "target"
        });
        assert_eq!(
            lower_phase_out_permanent(&ctx, as_map(&target_op), &targets, &mut derivs).unwrap(),
            Operation::PhaseOutPermanent { target: 0 }
        );
        // Non-permanent or multi-target shapes fail closed
        assert!(
            lower_phase_out_permanent(
                &ctx,
                as_map(&target_op),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_phase_out_permanent(
                &ctx,
                as_map(&target_op),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Source phase-out lowers to Operation::PhaseOutSource with no targets.
        assert_eq!(
            lower_phase_out_permanent(&ctx, as_map(&src), &[], &mut derivs).unwrap(),
            Operation::PhaseOutSource
        );
        assert!(lower_phase_out_permanent(&ctx, as_map(&src), &targets, &mut derivs).is_err());

        for (sample, needle) in [
            (
                json!({
                    "op": "phase_out_permanent",
                    "cards": "$targets",
                    "include_source": true,
                    "maximum_targets": 1,
                    "schema_version": 16,
                    "subject": "target_set"
                }),
                "include_source: true",
            ),
        ] {
            assert_missing_variant(
                lower_phase_out_permanent(&ctx, as_map(&sample), &targets, &mut derivs),
                needle,
            );
        }

        let bad = json!({ "op": "phase_out_permanent", "schema_version": 99, "subject": "source" });
        let msg = lower_phase_out_permanent(&ctx, as_map(&bad), &targets, &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"));
    }

    #[test]
    fn controlled_land_phasing_binds_the_printed_controller_upkeep() {
        let effect = json!({"op":"phase_out_permanent","subject":"controlled_land_set",
            "schema_version":4});
        let (mut rec, mut prog) = make_ctx_data("step.begin", "battlefield", effect.clone());
        rec.oracle_text = "At the beginning of your upkeep, all lands you control phase out.".into();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        let ability = &mut prog.abilities[0];
        ability.ability_id = "trigger:front:n1".into();
        ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
        ability.provenance = json!({"source_span":{"line":1}});
        ability.event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]}));
        ability.capability_dependencies = [
            "permanent.phasing.fixed_phase_out", "untap.phasing.keyword",
            "trigger.effect.fixed_event", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();

        let lower = |p: &CardProgram, r: &CardRecord, op: &Value, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(r, p, 6).for_ability(&p.abilities[0]).unwrap()
                .for_instruction(0);
            lower_phase_out_permanent(&ctx, as_map(op), targets, &mut Vec::new())
        };
        let op = lower(&prog, &rec, &effect, &[]).unwrap();
        assert_eq!(op, Operation::PhaseOutControlledLands);
        assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
        assert!(lower(&prog, &rec, &effect, &[TargetRequirement::Creature]).is_err());

        let mut wrong_text = rec.clone();
        wrong_text.oracle_text = rec.oracle_text.replace("you control", "target opponent controls");
        let mut modified = prog.clone();
        modified.faces[0].oracle_text = wrong_text.oracle_text.clone();
        assert!(lower(&modified, &wrong_text, &effect, &[]).is_err());

        let mut wrong_step = prog.clone();
        wrong_step.abilities[0].event_condition.as_mut().unwrap()["all"][1]["value"] = json!("draw");
        assert!(lower(&wrong_step, &rec, &effect, &[]).is_err());

        let mut malformed = effect.clone();
        malformed["destination"] = json!("exile");
        assert!(lower(&prog, &rec, &malformed, &[]).is_err());
    }

    #[test]
    fn counted_creature_phase_hold_rejects_other_sources_and_malformed_operand() {
        let effect = json!({"op":"phase_out_permanent","subject":"untap_and_count_held_creatures","schema_version":11});
        let (mut rec, mut prog) = make_ctx_data("permanent.enter.self", "battlefield", effect.clone());
        rec.oracle_text = concat!(
            "When this enchantment enters, untap all creatures, then those creatures phase out ",
            "until this enchantment leaves the battlefield. Put a time counter on this enchantment ",
            "for each creature that phased out this way."
        ).into();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        let ability = &mut prog.abilities[0];
        ability.ability_id = "trigger:front:n1".into();
        ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
        ability.provenance = json!({"source_span":{"line":1}});
        ability.capability_dependencies = [
            "counter.placement.quantity_replacement", "counter.producer.fixed_effect",
            "permanent.phasing.fixed_phase_out",
            "permanent.phasing.untap_creature_set_until_battlefield_departure",
            "permanent.phasing.until_battlefield_departure", "permanent.tap_state.fixed_set",
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "untap.phasing.keyword",
        ].into_iter().map(str::to_owned).collect();
        let lower = |p: &CardProgram, r: &CardRecord, op: &Value, targets: &[TargetRequirement]| {
            let ctx = LoweringContext::new(r, p, 6).for_ability(&p.abilities[0]).unwrap()
                .for_instruction(0);
            lower_phase_out_permanent(&ctx, as_map(op), targets, &mut Vec::new())
        };
        let op = lower(&prog, &rec, &effect, &[]).unwrap();
        assert_eq!(op, Operation::UntapAndHoldCreaturesWithTimeCounters);
        assert!(lower(&prog, &rec, &effect, &[TargetRequirement::Creature]).is_err());

        let mut altered = prog.clone();
        altered.abilities[0].capability_dependencies
            .retain(|cap| cap != "counter.placement.quantity_replacement");
        assert!(lower(&altered, &rec, &effect, &[]).is_err());

        let mut malformed = effect.clone();
        malformed["counter"] = json!("lore");
        assert!(lower(&prog, &rec, &malformed, &[]).is_err());
        rec.oracle_text = rec.oracle_text.replace("each creature", "each permanent");
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        assert!(lower(&prog, &rec, &effect, &[]).is_err());
    }

    #[test]
    fn saga_control_hold_requires_each_exact_chapter_and_other_nonland_target() {
        let effect = json!({"op":"phase_out_permanent","card":"$target.0",
            "subject":"target_under_source_control_duration","schema_version":6});
        let (mut rec, mut prog) = make_ctx_data("saga.chapter.1", "battlefield", effect.clone());
        rec.oracle_text = concat!(
            "I, II — Another target nonland permanent phases out. ",
            "It can't phase in for as long as you control this Saga."
        ).into();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        let ability = &mut prog.abilities[0];
        ability.provenance = json!({"source_span":{"line":1}});
        ability.target_schema = Some(json!({"categories":["permanent"],"count":1,
            "source_exclusion":true,"types_none":["land"],"zones":["battlefield"]}));
        ability.capability_dependencies = [
            "counter.producer.saga_lore", "permanent.phasing.fixed_phase_out",
            "permanent.phasing.source_control_phase_in_restriction",
            "target.permanent.characteristic_predicate", "target.revalidate_resolution",
            "trigger.placement.apnap", "untap.phasing.keyword",
        ].into_iter().map(str::to_owned).collect();
        let check = |p: &CardProgram| {
            let ctx = LoweringContext::new(&rec, p, 6).for_ability(&p.abilities[0]).unwrap()
                .for_instruction(0);
            let targets = crate::lowering::targets::lower_targets(&ctx, p.abilities[0].target_schema.as_ref().unwrap()).unwrap();
            lower_phase_out_permanent(&ctx, as_map(&effect), &targets, &mut Vec::new())
        };
        for (chapter, suffix) in [(1, ""), (2, ":chapter:2")] {
            let ability = &mut prog.abilities[0];
            ability.event = format!("saga.chapter.{chapter}");
            ability.ability_id = format!("trigger:front:n1{suffix}");
            ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
            assert_eq!(check(&prog).unwrap(), Operation::PhaseOutTargetWhileSourceControlled);
        }
        let mut wrong_chapter = prog.clone();
        wrong_chapter.abilities[0].event = "saga.chapter.3".into();
        assert!(check(&wrong_chapter).is_err());
        let mut wrong_target = prog.clone();
        wrong_target.abilities[0].target_schema.as_mut().unwrap()
            .as_object_mut().unwrap().remove("source_exclusion");
        assert!(check(&wrong_target).is_err());
    }

    #[test]
    fn equipped_phasing_requires_the_printed_equipment_and_exact_attachment_role() {
        let effect = json!({"op":"phase_out_permanent","subject":"equipped_creature","schema_version":14,
            "card":{"kind":"source_attachment","relation":"equipped_object","required_card_type":"creature","schema_version":2}});
        let (mut rec, mut prog) = make_ctx_data("activate", "battlefield", effect.clone());
        rec.oracle_text = "{1}{W}: Equipped creature phases out.".into();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        prog.faces[0].type_line = "Artifact — Equipment".into();
        let ability = &mut prog.abilities[0];
        ability.ability_id = "ability:ab1".into();
        ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
        ability.provenance = json!({"source_span":{"line":1}});
        ability.capability_dependencies = [
            "attachment.reference.current_or_lki", "object.reference.source_attachment_information",
            "permanent.phasing.fixed_phase_out", "untap.phasing.keyword",
        ].into_iter().map(str::to_owned).collect();

        let lower = |p: &CardProgram, op: &Value| {
            let ctx = LoweringContext::new(&rec, p, 6).for_ability(&p.abilities[0]).unwrap()
                .for_instruction(0);
            lower_phase_out_permanent(&ctx, as_map(op), &[], &mut Vec::new())
        };
        assert_eq!(lower(&prog, &effect).unwrap(), Operation::PhaseOutEquippedCreature);
        let mut wrong_equipment = prog.clone();
        wrong_equipment.faces[0].type_line = "Enchantment — Aura".into();
        assert!(lower(&wrong_equipment, &effect).is_err());
        let mut wrong_relation = effect.clone();
        wrong_relation["card"]["relation"] = json!("enchanted_object");
        assert!(lower(&prog, &wrong_relation).is_err());
        let mut wrong_version = effect.clone();
        wrong_version["card"]["schema_version"] = json!(1);
        assert!(lower(&prog, &wrong_version).is_err());
    }

    #[test]
    fn phase_out_any_number_checks_binding_and_exclusion() {
        use _np_rules_native::game::artifacts::action_targets::TargetGroup;
        let effect = json!({"op":"phase_out_permanent", "subject":"target_set", "schema_version":3,
            "announced_target_count":true, "cards":"$targets",
            "maximum_targets":{"kind":"selected_target_count","schema_version":1}});
        for (event, zone, other, schema) in [
            ("permanent.enter.self", "battlefield", true, json!({"categories": ["permanent"], "controller_relation": "you", "count_parameter": {"parameter": "any_number", "schema_version": 2, "selection": "up_to"}, "source_exclusion": true, "types_any": ["creature"], "zones": ["battlefield"]})),
            ("resolve", "stack", false, json!({"categories": ["permanent"], "controller_relation": "you", "count_parameter": {"parameter": "any_number", "schema_version": 2, "selection": "up_to"}, "types_none": ["land"], "zones": ["battlefield"]})),
        ] {
            let (rec, mut prog) = make_ctx_data(event, zone, effect.clone());
            prog.abilities[0].capability_dependencies = [
                "target.cardinality.any_number", "target.revalidate_resolution",
                "permanent.phasing.any_number_target_set",
                "permanent.phasing.fixed_phase_out", "untap.phasing.keyword",
            ].into_iter().map(str::to_owned).collect();
            if !other {
                prog.abilities[0].capability_dependencies.push("target.permanent.characteristic_predicate".into());
            }
            let ctx = LoweringContext::new(&rec,&prog,6).for_ability(&prog.abilities[0]).unwrap();
            let groups = crate::lowering::targets::lower_target_groups(&ctx,&schema).unwrap();
            assert_eq!(groups, [TargetGroup::controlled_phase_out_group(other)]);
            let op = lower_phase_out_group(&ctx, &groups, &effect).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
            assert!(lower_phase_out_group(&ctx, &[TargetGroup::controlled_phase_out_group(!other)], &effect).is_err());
        }
    }

    #[test]
    fn phase_out_target_set_and_offer_v2_validate_nested_schemas() {
        let march = json!({
            "op": "phase_out_permanent",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "schema_version": 2,
            "subject": "target_set"
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", march.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_missing_variant(
            lower_phase_out_permanent(&ctx, as_map(&march), &[], &mut derivs),
            "include_source: false",
        );

        let bad_march = json!({
            "op": "phase_out_permanent",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {
                "kind": "cast_x_effect_amount",
                "coefficient": 2,
                "schema_version": 1
            },
            "schema_version": 2,
            "subject": "target_set"
        });
        let msg = lower_phase_out_permanent(&ctx, as_map(&bad_march), &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(!msg.contains("missing artifact variant"), "got {msg}");

        let sarkhan = json!({
            "op": "offer_temporary_occurrence_copy",
            "player": "$controller",
            "receiver": "$source.zone_object",
            "schema_version": 2,
            "copy_exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "add_supertypes": ["legendary"],
                "colors": null,
                "creature_subtypes": null,
                "name": "Sarkhan, Soul Aflame",
                "power": null,
                "remove_legendary": false,
                "schema_version": 9,
                "toughness": null
            },
            "copy_spec": {
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": false,
                    "schema_version": 1,
                    "toughness": null
                },
                "keyword_duration": "zone_object",
                "origin": "event_object",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        assert_missing_variant(
            lower_offer_temporary_occurrence_copy(&ctx, as_map(&sarkhan), &[], &mut derivs),
            "has_exception: true",
        );
    }
}
