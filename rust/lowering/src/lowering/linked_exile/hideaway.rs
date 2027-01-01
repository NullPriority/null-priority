//! Hideaway and champion linked-exile validators split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{LinkedReturnDestination, Operation};
use _np_rules_native::game::state::{ChampionPairKey, ExileLinkLifetime};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate;

const OP_CHOOSE_CHAMPION_EXILE: &str = "choose_champion_exile";
const OP_RETURN_CHAMPION_EXILE: &str = "return_champion_exile";
const EVENT_CHAMPION_ENTER: &str = "permanent.enter.self";
const EVENT_CHAMPION_LEAVE: &str = "permanent.leave.self";

/// Typed, validated payload for `choose_champion_exile` (CR 702.72a).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ChampionEntrySpec {
    pub(crate) ability_pair: String,
    pub(crate) predicate: ObjectPredicate,
}

/// Typed, validated payload for `return_champion_exile` (CR 702.72a).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ChampionReturnSpec {
    pub(crate) ability_pair: String,
}


fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}


fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}


fn fail_missing(op: &str, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!("{op} missing artifact variant: {variant}")))
}


fn validate_champion_ability_context(
    ctx: &LoweringContext<'_>,
    expected_event: &str,
    label: &str,
) -> LoweringResult<()> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err(format!("{label} lacks its checked source ability")))?;
    if ability.active_zone != "battlefield" {
        return Err(err(format!(
            "{label} requires active_zone `battlefield`, got `{}`",
            ability.active_zone
        )));
    }
    if ability.event != expected_event {
        return Err(err(format!(
            "{label} requires event `{expected_event}`, got `{}`",
            ability.event
        )));
    }
    Ok(())
}


fn validate_champion_ability_pair(
    map: &Map<String, Value>,
    label: &str,
) -> LoweringResult<String> {
    let pair = str_field(map, "ability_pair")
        .ok_or_else(|| err(format!("{label} requires string `ability_pair`")))?;
    if pair.is_empty() || pair != pair.trim() {
        return Err(err(format!(
            "{label} requires trimmed non-empty `ability_pair`"
        )));
    }
    let suffix = pair
        .strip_prefix("champion:")
        .ok_or_else(|| err(format!("{label} `ability_pair` must start with `champion:`")))?;
    if suffix.is_empty() || suffix.chars().any(char::is_whitespace) {
        return Err(err(format!(
            "{label} `ability_pair` requires a non-empty whitespace-free suffix after `champion:`"
        )));
    }
    Ok(pair.to_string())
}


fn parse_champion_predicate(
    raw_predicate: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    let pred_map = raw_predicate
        .as_object()
        .ok_or_else(|| err("choose_champion_exile.spec `predicate` must be an object"))?;
    let zones_ok = match pred_map.get("zones").and_then(Value::as_array) {
        Some(zones) => {
            zones.len() == 1 && zones[0].as_str() == Some("battlefield")
        }
        None => false,
    };
    if !zones_ok {
        return Err(err(
            "choose_champion_exile.spec.predicate requires `zones: [\"battlefield\"]`",
        ));
    }
    if !matches!(pred_map.get("controller"), None | Some(Value::Null)) {
        return Err(err(
            "choose_champion_exile.spec.predicate does not accept explicit `controller` overrides",
        ));
    }
    if !matches!(pred_map.get("exclude_ref"), None | Some(Value::Null)) {
        return Err(err(
            "choose_champion_exile.spec.predicate does not accept explicit `exclude_ref` overrides",
        ));
    }

    let predicate = lower_object_predicate(
        raw_predicate,
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        true,
        schema_version,
        false,
        false,
    )?;
    if let Some(raw_subtypes) = pred_map.get("subtypes_any").and_then(Value::as_array) {
        if raw_subtypes.len() != predicate.subtypes_any.len() {
            return Err(err(
                "choose_champion_exile.spec.predicate `subtypes_any` must not repeat subtypes",
            ));
        }
    }
    let is_creature_only =
        predicate.types_all == [CardType::Creature] && predicate.subtypes_any.is_empty();
    let is_subtype_choice = predicate.types_all.is_empty()
        && (1..=2).contains(&predicate.subtypes_any.len())
        && predicate
            .subtypes_any
            .iter()
            .all(|subtype| !subtype.is_empty() && subtype == subtype.trim())
        && (predicate.subtypes_any.len() < 2
            || predicate.subtypes_any[0] != predicate.subtypes_any[1]);
    if !is_creature_only && !is_subtype_choice {
        return Err(err(
            "choose_champion_exile.spec.predicate must select `types_all: [\"creature\"]` or 1-2 distinct `subtypes_any`",
        ));
    }
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        exclude_source: true,
        types_all: predicate.types_all.clone(),
        subtypes_any: predicate.subtypes_any.clone(),
        ..ObjectPredicate::default()
    };
    if predicate != expected {
        return Err(err(
            "choose_champion_exile.spec.predicate has unsupported extra qualifiers",
        ));
    }
    Ok(predicate)
}


/// Parse and validate `choose_champion_exile` into a typed [`ChampionEntrySpec`].
pub(crate) fn parse_champion_entry_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ChampionEntrySpec> {
    require_v6(ctx, OP_CHOOSE_CHAMPION_EXILE)?;
    validate_champion_ability_context(ctx, EVENT_CHAMPION_ENTER, OP_CHOOSE_CHAMPION_EXILE)?;
    require_exact_keys(
        map,
        &["op", "ability_pair", "spec"],
        OP_CHOOSE_CHAMPION_EXILE,
    )?;
    if str_field(map, "op") != Some(OP_CHOOSE_CHAMPION_EXILE) {
        return Err(err(
            "choose_champion_exile requires `op: \"choose_champion_exile\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err("choose_champion_exile does not accept targets"));
    }
    let ability_pair = validate_champion_ability_pair(map, OP_CHOOSE_CHAMPION_EXILE)?;
    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("choose_champion_exile `spec` must be an object"))?;
    require_exact_keys(
        spec,
        &["predicate", "schema_version"],
        "choose_champion_exile.spec",
    )?;
    if u64_field(spec, "schema_version") != Some(1) {
        return Err(err(
            "choose_champion_exile.spec requires integer `schema_version: 1`",
        ));
    }
    let raw_predicate = spec
        .get("predicate")
        .ok_or_else(|| err("choose_champion_exile.spec missing `predicate`"))?;
    let predicate = parse_champion_predicate(raw_predicate, ctx.schema_version)?;
    Ok(ChampionEntrySpec {
        ability_pair,
        predicate,
    })
}


/// Parse and validate `return_champion_exile` into a typed [`ChampionReturnSpec`].
pub(crate) fn parse_champion_return_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ChampionReturnSpec> {
    require_v6(ctx, OP_RETURN_CHAMPION_EXILE)?;
    validate_champion_ability_context(ctx, EVENT_CHAMPION_LEAVE, OP_RETURN_CHAMPION_EXILE)?;
    require_exact_keys(map, &["op", "ability_pair"], OP_RETURN_CHAMPION_EXILE)?;
    if str_field(map, "op") != Some(OP_RETURN_CHAMPION_EXILE) {
        return Err(err(
            "return_champion_exile requires `op: \"return_champion_exile\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err("return_champion_exile does not accept targets"));
    }
    let ability_pair = validate_champion_ability_pair(map, OP_RETURN_CHAMPION_EXILE)?;
    Ok(ChampionReturnSpec { ability_pair })
}


fn bind_champion_pair(
    ctx: &LoweringContext<'_>,
    ability_pair: &str,
    current_op: &Map<String, Value>,
    entering: bool,
) -> LoweringResult<ChampionPairKey> {
    let ability = ctx.current_ability.ok_or_else(|| err("missing champion ability"))?;
    let face = ctx.face.ok_or_else(|| err("missing champion face"))?;
    let line = ability.source_line().ok_or_else(|| err("missing champion source line"))?;
    let oracle = &ctx.record.oracle_id;
    let expected_pair = format!("champion:{oracle}:{}:n{line}", face.face_id);
    let ability_root = format!("trigger:{}:n{line}:champion:", face.face_id);
    let (role, sibling_role, sibling_event, sibling_op) = if entering {
        ("enter", "leave", EVENT_CHAMPION_LEAVE, OP_RETURN_CHAMPION_EXILE)
    } else {
        ("leave", "enter", EVENT_CHAMPION_ENTER, OP_CHOOSE_CHAMPION_EXILE)
    };
    let valid_ability = |candidate: &AbilityIR, suffix: &str| {
        let identity = format!("{ability_root}{suffix}");
        ctx.is_current_face(candidate)
            && candidate.ability_id == identity
            && candidate.key == format!("{oracle}:{identity}")
            && candidate.source_line() == Some(line)
            && candidate.active_zone == "battlefield"
            && candidate.trust_level == "trusted"
            && !candidate.requires_arbiter
            && candidate.has_capability("keyword.champion.linked_exile")
            && candidate.has_coverage("identity_pinned_champion")
            && candidate.effects.len() == 1
            && candidate.handlers.is_empty()
            && candidate.modes.is_empty()
            && candidate.cost_schema.is_none()
            && candidate.target_schema.is_none()
            && candidate.trigger_limit.is_none()
            && candidate.event_condition.is_none()
            && candidate.destination.is_none()
    };
    if ctx.schema_version < 6
        || ctx.record.layout != "normal"
        || ctx.program.faces.len() != 1
        || face.face_id != "front"
        || ability_pair != expected_pair
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || !valid_ability(ability, role)
        || ability.effects[0].as_object() != Some(current_op)
    {
        return Err(err("champion requires its one exact pinned source ability"));
    }
    let mut siblings = ctx.program.abilities.iter().filter(|sibling| valid_ability(sibling, sibling_role));
    let sibling = siblings.next().ok_or_else(|| err("champion lacks its trusted paired trigger"))?;
    if siblings.next().is_some()
        || sibling.event != sibling_event
        || sibling.effects[0].get("op").and_then(Value::as_str) != Some(sibling_op)
        || sibling.effects[0].get("ability_pair").and_then(Value::as_str) != Some(ability_pair)
    {
        return Err(err("champion has an ambiguous or mismatched paired trigger"));
    }
    ChampionPairKey::new(oracle, line).ok_or_else(|| err("invalid champion printed source identity"))
}

/// Lower the non-targeted resolution choice of a verified champion entry trigger.
pub(crate) fn lower_choose_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_champion_entry_spec(ctx, map, targets)?;
    let pair = bind_champion_pair(ctx, &spec.ability_pair, map, true)?;
    Ok(Operation::ChooseChampionExile { pair, predicate: spec.predicate })
}


/// Lower a separate leaves-the-battlefield trigger for the same champion pair.
pub(crate) fn lower_return_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_champion_return_spec(ctx, map, targets)?;
    let pair = bind_champion_pair(ctx, &spec.ability_pair, map, false)?;
    Ok(Operation::ReturnLinkedExiled {
        lifetime: ExileLinkLifetime::Champion { pair },
        destination: LinkedReturnDestination::BattlefieldOwner,
        tapped: false,
        delayed_next_end_step: false,
        entry_counters: vec![],
        transformed: false,
    })
}


/// Verified fail-closed validator for `hideaway_linked_play` (6 corpus occ).
pub(crate) fn lower_hideaway_linked_play(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "hideaway_linked_play")?;
    if !targets.is_empty() {
        return Err(err("hideaway_linked_play does not accept targets"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "schema_version",
            "minimum_legendary_creatures",
            "turn_condition",
            "minimum_opponent_damage_this_turn",
            "minimum_power",
            "minimum_graveyard_cards",
            "spell_pair",
        ],
        "hideaway_linked_play",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "hideaway_linked_play requires `player: \"$controller\"`",
        ));
    }
    if u64_field(map, "schema_version").is_none() {
        return Err(err(
            "hideaway_linked_play requires integer `schema_version`",
        ));
    }
    fail_missing(
        "hideaway_linked_play",
        "Operation::HideawayLinkedPlay { condition: HideawayCondition, free_cast: bool }",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(
        schema_version: u16,
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
        mode: Option<u8>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card:{event}:front:n0"),
            ability_id: format!("card:{event}:front:n0"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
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
        let _ = (schema_version, mode);
        (record, program)
    }

    #[test]
    fn champion_both_directions_bind_the_exact_printed_pair() {
        let pair = "champion:c1409a11-3780-40e4-abe6-df53d26b2dd6:front:n1";
        let (re, pe) = make_ctx(6, EVENT_CHAMPION_ENTER, "battlefield", vec![], vec![], None);
        let base_e = LoweringContext::new(&re, &pe, 6);
        let enter_ctx = base_e
            .for_ability(&pe.abilities[0])
            .unwrap()
            .for_instruction(0);

        let (rl, pl) = make_ctx(6, EVENT_CHAMPION_LEAVE, "battlefield", vec![], vec![], None);
        let base_l = LoweringContext::new(&rl, &pl, 6);
        let leave_ctx = base_l
            .for_ability(&pl.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Creature-only predicate (e.g., Changeling Titan) with full canonical default fields.
        let creature_entry = json!({
            "op": OP_CHOOSE_CHAMPION_EXILE,
            "ability_pair": pair,
            "spec": {
                "schema_version": 1,
                "predicate": {
                    "zones": ["battlefield"],
                    "owner": null,
                    "controller": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "token": null,
                    "tapped": null,
                    "include_phased_out": false,
                    "known_to_actor": null,
                    "exclude_ref": null,
                    "subtypes_any": [],
                    "excluded_subtypes": [],
                    "colorless": null,
                    "state_predicate": null,
                    "excluded_controllers": [],
                    "minimum_color_count": null,
                    "keywords_none": [],
                    "commander": null,
                    "numeric_characteristic": null,
                    "excluded_supertypes": [],
                    "colors_none": [],
                    "permanent_mana_value_max": null
                }
            }
        });
        let parsed_entry =
            parse_champion_entry_spec(&enter_ctx, creature_entry.as_object().unwrap(), &[]).unwrap();
        assert_eq!(parsed_entry.ability_pair, pair);
        assert_eq!(parsed_entry.predicate.zones, vec![Zone::Battlefield]);
        assert_eq!(
            parsed_entry.predicate.controller,
            ControllerRelation::ContextController
        );
        assert!(parsed_entry.predicate.exclude_source);
        assert_eq!(parsed_entry.predicate.types_all, vec![CardType::Creature]);
        assert!(parsed_entry.predicate.subtypes_any.is_empty());

        // Single-subtype predicate (e.g., Thoughtweft Trio).
        let single_subtype = json!({
            "op": OP_CHOOSE_CHAMPION_EXILE,
            "ability_pair": pair,
            "spec": {
                "schema_version": 1,
                "predicate": { "zones": ["battlefield"], "subtypes_any": ["kithkin"] }
            }
        });
        let parsed_single =
            parse_champion_entry_spec(&enter_ctx, single_subtype.as_object().unwrap(), &[]).unwrap();
        assert_eq!(parsed_single.ability_pair, pair);
        assert!(parsed_single.predicate.types_all.is_empty());
        assert_eq!(
            parsed_single.predicate.subtypes_any,
            vec!["kithkin".to_string()]
        );

        // Dual-subtype predicate (e.g., Lightning Crafter).
        let dual_subtype = json!({
            "op": OP_CHOOSE_CHAMPION_EXILE,
            "ability_pair": pair,
            "spec": {
                "schema_version": 1,
                "predicate": { "zones": ["battlefield"], "subtypes_any": ["goblin", "shaman"] }
            }
        });
        let parsed_dual =
            parse_champion_entry_spec(&enter_ctx, dual_subtype.as_object().unwrap(), &[]).unwrap();
        assert_eq!(parsed_dual.ability_pair, pair);
        assert_eq!(
            parsed_dual.predicate.subtypes_any,
            vec!["goblin".to_string(), "shaman".to_string()]
        );

        // Companion return direction shares the exact same pair ID.
        let champ_ret = json!({
            "op": OP_RETURN_CHAMPION_EXILE,
            "ability_pair": pair
        });
        let parsed_ret =
            parse_champion_return_spec(&leave_ctx, champ_ret.as_object().unwrap(), &[]).unwrap();
        assert_eq!(parsed_ret.ability_pair, parsed_entry.ability_pair);

        let oracle = "c1409a11-3780-40e4-abe6-df53d26b2dd6";
        let role = |mut ability: AbilityIR, name: &str, effect: Value| {
            ability.ability_id = format!("trigger:front:n1:champion:{name}");
            ability.key = format!("{oracle}:{}", ability.ability_id);
            ability.effects = vec![effect];
            ability.provenance["source_span"] = json!({"line":1});
            ability.capability_dependencies.push("keyword.champion.linked_exile".into());
            ability.coverage.push("identity_pinned_champion".into());
            ability
        };
        let mut record = re;
        record.oracle_id = oracle.into();
        let mut program = pe.clone();
        program.oracle_id = oracle.into();
        program.abilities = vec![
            role(pe.abilities[0].clone(), "enter", creature_entry.clone()),
            role(pl.abilities[0].clone(), "leave", champ_ret.clone()),
        ];
        let lower = |program: &CardProgram, index: usize| {
            let ability = &program.abilities[index];
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            let map = ability.effects[0].as_object().unwrap();
            if index == 0 {
                lower_choose_champion_exile(&ctx, map, &[], &mut Vec::new())
            } else {
                lower_return_champion_exile(&ctx, map, &[], &mut Vec::new())
            }
        };
        let key = ChampionPairKey::new(oracle, 1).unwrap();
        assert_eq!(lower(&program, 0).unwrap(), Operation::ChooseChampionExile {
            pair:key, predicate:parsed_entry.predicate,
        });
        let printed_enter = crate::lowering::make_ability(
            program.abilities[0].key.clone(),
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: _np_rules_native::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
            },
            vec![], vec![lower(&program, 0).unwrap()], None, vec![], None,
        );
        let mut tags = Vec::new();
        crate::lowering::record_ability_closure_tags(&printed_enter, &mut Vec::new(), &mut tags);
        assert_eq!(tags, ["champion"]);
        assert!(matches!(lower(&program, 1).unwrap(), Operation::ReturnLinkedExiled {
            lifetime:ExileLinkLifetime::Champion { pair },
            destination:LinkedReturnDestination::BattlefieldOwner,
            ..
        } if pair == key));

        let mut mismatched = program.clone();
        mismatched.abilities[1].effects[0]["ability_pair"] = json!("champion:unrelated:front:n1");
        assert!(lower(&mismatched, 0).is_err());
        assert!(lower(&mismatched, 1).is_err());
        let mut duplicate = program.clone();
        duplicate.abilities.push(program.abilities[1].clone());
        assert!(lower(&duplicate, 0).is_err());
        program.abilities[1].trust_level = "provisional".into();
        assert!(lower(&program, 0).is_err());
    }

    #[test]
    fn champion_rejects_bad_pairs_wrong_direction_targets_and_unknown_operands() {
        let pair = "champion:test:front:n1";
        let (re, pe) = make_ctx(6, EVENT_CHAMPION_ENTER, "battlefield", vec![], vec![], None);
        let base_e = LoweringContext::new(&re, &pe, 6);
        let enter_ctx = base_e
            .for_ability(&pe.abilities[0])
            .unwrap()
            .for_instruction(0);

        let (rl, pl) = make_ctx(6, EVENT_CHAMPION_LEAVE, "battlefield", vec![], vec![], None);
        let base_l = LoweringContext::new(&rl, &pl, 6);
        let leave_ctx = base_l
            .for_ability(&pl.abilities[0])
            .unwrap()
            .for_instruction(0);

        let (rw, pw) = make_ctx(6, EVENT_CHAMPION_ENTER, "hand", vec![], vec![], None);
        let base_w = LoweringContext::new(&rw, &pw, 6);
        let hand_ctx = base_w
            .for_ability(&pw.abilities[0])
            .unwrap()
            .for_instruction(0);

        let valid_entry = json!({
            "op": OP_CHOOSE_CHAMPION_EXILE,
            "ability_pair": pair,
            "spec": { "schema_version": 1, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] } }
        });
        let valid_return = json!({
            "op": OP_RETURN_CHAMPION_EXILE,
            "ability_pair": pair
        });

        // Wrong direction / wrong zone / targets.
        assert!(parse_champion_entry_spec(&leave_ctx, valid_entry.as_object().unwrap(), &[]).is_err());
        assert!(parse_champion_return_spec(&enter_ctx, valid_return.as_object().unwrap(), &[]).is_err());
        assert!(parse_champion_entry_spec(&hand_ctx, valid_entry.as_object().unwrap(), &[]).is_err());
        assert!(
            parse_champion_entry_spec(
                &enter_ctx,
                valid_entry.as_object().unwrap(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert!(
            parse_champion_return_spec(
                &leave_ctx,
                valid_return.as_object().unwrap(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // Bad ability_pair values on both directions.
        for bad_pair in [
            json!(""),
            json!("champion:"),
            json!("pair:champion"),
            json!(" champion:abc"),
            json!("champion:abc "),
            json!("champion:a b"),
            json!(123),
        ] {
            let mut e = valid_entry.clone();
            e["ability_pair"] = bad_pair.clone();
            assert!(
                parse_champion_entry_spec(&enter_ctx, e.as_object().unwrap(), &[]).is_err(),
                "entry should reject ability_pair {bad_pair}"
            );
            let mut r = valid_return.clone();
            r["ability_pair"] = bad_pair.clone();
            assert!(
                parse_champion_return_spec(&leave_ctx, r.as_object().unwrap(), &[]).is_err(),
                "return should reject ability_pair {bad_pair}"
            );
        }

        // Wrong op and unknown top-level operands.
        let mut wrong_op = valid_entry.clone();
        wrong_op["op"] = json!(OP_RETURN_CHAMPION_EXILE);
        assert!(parse_champion_entry_spec(&enter_ctx, wrong_op.as_object().unwrap(), &[]).is_err());
        let mut wrong_ret_op = valid_return.clone();
        wrong_ret_op["op"] = json!(OP_CHOOSE_CHAMPION_EXILE);
        assert!(parse_champion_return_spec(&leave_ctx, wrong_ret_op.as_object().unwrap(), &[]).is_err());

        let mut extra_entry = valid_entry.clone();
        extra_entry["unexpected"] = json!(true);
        assert!(parse_champion_entry_spec(&enter_ctx, extra_entry.as_object().unwrap(), &[]).is_err());
        let mut extra_ret = valid_return.clone();
        extra_ret["unexpected"] = json!(true);
        assert!(parse_champion_return_spec(&leave_ctx, extra_ret.as_object().unwrap(), &[]).is_err());

        // Malformed spec objects / versions.
        for bad_spec in [
            json!("not-an-object"),
            json!({ "schema_version": 2, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] } }),
            json!({ "schema_version": true, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] } }),
            json!({ "schema_version": "1", "predicate": { "zones": ["battlefield"], "types_all": ["creature"] } }),
            json!({ "schema_version": 1, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }, "extra": 1 }),
        ] {
            let mut e = valid_entry.clone();
            e["spec"] = bad_spec.clone();
            assert!(
                parse_champion_entry_spec(&enter_ctx, e.as_object().unwrap(), &[]).is_err(),
                "entry should reject spec {bad_spec}"
            );
        }

        // Unknown / unsupported predicate operands.
        for bad_pred in [
            json!({ "types_all": ["creature"] }),
            json!({ "zones": ["graveyard"], "types_all": ["creature"] }),
            json!({ "zones": ["battlefield", "graveyard"], "types_all": ["creature"] }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "unknown": true }),
            json!({ "zones": ["battlefield"], "types_all": ["artifact"] }),
            json!({ "zones": ["battlefield"], "types_all": [] }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "subtypes_any": ["goblin"] }),
            json!({ "zones": ["battlefield"], "subtypes_any": ["goblin", "shaman", "elf"] }),
            json!({ "zones": ["battlefield"], "subtypes_any": ["goblin", "goblin"] }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "excluded_types": ["artifact"] }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "controller": "$opponent" }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "controller": "$controller" }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "exclude_ref": "$source" }),
            json!({ "zones": ["battlefield"], "types_all": ["creature"], "owner": "$controller" }),
        ] {
            let mut e = valid_entry.clone();
            e["spec"]["predicate"] = bad_pred.clone();
            assert!(
                parse_champion_entry_spec(&enter_ctx, e.as_object().unwrap(), &[]).is_err(),
                "entry should reject predicate {bad_pred}"
            );
        }
    }

    #[test]
    fn champion_and_hideaway_enforce_v6_gate_and_stay_separate() {
        let champ_exile = json!({
            "op": OP_CHOOSE_CHAMPION_EXILE,
            "ability_pair": "champion:abc",
            "spec": { "schema_version": 1, "predicate": { "zones": ["battlefield"], "types_all": ["creature"] } },
        });
        let champ_ret = json!({
            "op": OP_RETURN_CHAMPION_EXILE,
            "ability_pair": "champion:abc",
        });
        let hideaway = json!({
            "op": "hideaway_linked_play",
            "player": "$controller",
            "schema_version": 3,
            "minimum_legendary_creatures": 4,
        });

        // Pre-v6 schema gate rejects all three before reaching missing-variant refusal.
        let (r5e, p5e) = make_ctx(5, EVENT_CHAMPION_ENTER, "battlefield", vec![], vec![], None);
        let base_5e = LoweringContext::new(&r5e, &p5e, 5);
        let ctx_5e = base_5e
            .for_ability(&p5e.abilities[0])
            .unwrap()
            .for_instruction(0);
        let (r5l, p5l) = make_ctx(5, EVENT_CHAMPION_LEAVE, "battlefield", vec![], vec![], None);
        let base_5l = LoweringContext::new(&r5l, &p5l, 5);
        let ctx_5l = base_5l
            .for_ability(&p5l.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        for err in [
            lower_choose_champion_exile(&ctx_5e, champ_exile.as_object().unwrap(), &[], &mut d)
                .unwrap_err(),
            lower_return_champion_exile(&ctx_5l, champ_ret.as_object().unwrap(), &[], &mut d)
                .unwrap_err(),
            lower_hideaway_linked_play(&ctx_5e, hideaway.as_object().unwrap(), &[], &mut d)
                .unwrap_err(),
        ] {
            assert!(
                !err.message.contains("missing artifact variant"),
                "expected v6 gate error, got: {}",
                err.message
            );
        }

        // Cross-contamination between Champion and Hideaway operands is rejected.
        let (r6e, p6e) = make_ctx(6, EVENT_CHAMPION_ENTER, "battlefield", vec![], vec![], None);
        let base_6e = LoweringContext::new(&r6e, &p6e, 6);
        let ctx_6e = base_6e
            .for_ability(&p6e.abilities[0])
            .unwrap()
            .for_instruction(0);
        let (r6l, p6l) = make_ctx(6, EVENT_CHAMPION_LEAVE, "battlefield", vec![], vec![], None);
        let base_6l = LoweringContext::new(&r6l, &p6l, 6);
        let ctx_6l = base_6l
            .for_ability(&p6l.abilities[0])
            .unwrap()
            .for_instruction(0);

        let mut hideaway_with_pair = hideaway.clone();
        hideaway_with_pair["ability_pair"] = json!("champion:abc");
        let h_err = lower_hideaway_linked_play(
            &ctx_6e,
            hideaway_with_pair.as_object().unwrap(),
            &[],
            &mut d,
        )
        .unwrap_err();
        assert!(h_err.message.contains("unsupported field `ability_pair`"));

        let mut entry_with_hideaway = champ_exile.clone();
        entry_with_hideaway["player"] = json!("$controller");
        assert!(
            parse_champion_entry_spec(&ctx_6e, entry_with_hideaway.as_object().unwrap(), &[])
                .is_err()
        );

        let mut ret_with_hideaway = champ_ret.clone();
        ret_with_hideaway["spell_pair"] = json!("hideaway:abc");
        assert!(
            parse_champion_return_spec(&ctx_6l, ret_with_hideaway.as_object().unwrap(), &[])
                .is_err()
        );

        // Hideaway retains its own independent missing-variant refusal on v6.
        let hideaway_err =
            lower_hideaway_linked_play(&ctx_6e, hideaway.as_object().unwrap(), &[], &mut d)
                .unwrap_err();
        assert!(
            hideaway_err
                .message
                .contains("Operation::HideawayLinkedPlay")
        );
    }
}
