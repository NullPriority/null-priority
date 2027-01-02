//! Wave-9 token-batch, token-then-counters, and distributed-token lowering helpers
//! (split verbatim from `w9_tokens_batch.rs`).

#[allow(unused_imports)]
use np_card_program::TokenValidateExt;
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use std::fmt::Write as _;

use serde::Serialize;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{TokenCopyBatchSubjects, Operation, RecipientRef};
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::TokenDefinition;

use np_lowering_input::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    allow_keys,
    as_u16,
    err,
    require_keys,
    str_field,
};
use np_lower_queries::quantities::lower_amount;
use np_lower_tokens::tokens::extract_token_creation_options;

const COPY_BATCH_KINDS: &[(&str, u16)] = &[
    ("controller_tokens", 1),
    ("target_player_creatures", 1),
    ("controller_nontoken_creatures", 1),
    ("controller_artifact_creatures", 1),
    ("announced_opponent_creatures", 2),
    ("announced_hasty_copies", 3),
    ("controller_entered_chosen_tokens", 4),
    ("controller_entered_tokens", 5),
    ("controller_creature_tokens", 6),
    ("opposing_entered_tokens_tapped", 7),
    ("announced_permanent_multicopies", 8),
    ("bounded_opposing_copies", 9),
    ("opposing_permanent_pair", 10),
];

const DISTRIBUTED_SCOPES: &[&str] = &[
    "each_player",
    "each_opponent",
    "controller_and_target_opponent",
    "each_player_except_target",
];

// ============================================================================
// 1. create_token_batch -> Operation::Sequence { body: [CreateToken*] }
// ============================================================================

/// Lower a closed `create_token_batch` instruction into `Operation::CreateToken` /
/// `Operation::CreateTokenAmount` (single entry) or `Operation::Sequence` (2+ entries).
///
/// Each entry inside a `Sequence` receives its own exact nested `InstructionPath`
/// (`InstructionBranch::Sequence`, `slot = idx`) and `token:v4:<sha256>` ID matching
/// `artifacts::derivative_address::derivative_id` byte-for-byte, satisfying
/// `artifacts::validation` even when two slots share identical characteristics
/// (e.g., *Somberwald Beastmaster*'s two Beast tokens).
///
/// Fails closed on:
/// - Copy-batch shapes outside the three supported controller scopes.
/// - Extra top-level keys (e.g., `depleted_pilot_counter_amount` on *Reckoner Bankbuster*).
/// - Unrepresented dynamic quantities (e.g., `source_entry_x_amount` on *Farmer Cotton*).
/// - Non-lossless `ability_fragments` (e.g., `crew_power_bonus`).
/// - Non-empty `targets` or `controller != "$controller"`.
pub fn lower_create_token_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_token_batch") {
        return Err(err("create_token_batch received unexpected `op`"));
    }
    if map.contains_key("copy_batch") {
        return lower_controlled_token_copies(ctx, map, targets, hooks);
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "controller" | "tokens") {
            return Err(err(format!(
                "create_token_batch has unsupported field `{key}` (cannot lower losslessly to Operation::Sequence)"
            )));
        }
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_token_batch requires `controller == \"$controller\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err("controller create_token_batch does not accept targets"));
    }
    let raw_tokens = map
        .get("tokens")
        .and_then(Value::as_array)
        .ok_or_else(|| err("create_token_batch requires a `tokens` array"))?;
    if raw_tokens.is_empty() {
        return Err(err("create_token_batch `tokens` array must be non-empty"));
    }

    let is_sequence = raw_tokens.len() > 1;
    if is_sequence {
        ctx.require_version(4, "create_token_batch Sequence nested token addressing")?;
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("create_token_batch requires an active parent ability"))?;
    let root = ctx
        .current_instruction_index
        .ok_or_else(|| err("create_token_batch requires an active parent instruction index"))?;
    let parent_ability = ability.key.as_str();

    let mut body = Vec::with_capacity(raw_tokens.len());
    let mut staged_tokens = Vec::with_capacity(raw_tokens.len());

    for (slot, raw_entry) in raw_tokens.iter().enumerate() {
        let entry_map = raw_entry.as_object().ok_or_else(|| {
            err(format!(
                "create_token_batch tokens[{slot}] must be an object"
            ))
        })?;
        let mut synth = entry_map.clone();
        match synth.get("op").and_then(Value::as_str) {
            None => {
                synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
            }
            Some("create_token") => {}
            Some(other) => {
                return Err(err(format!(
                    "create_token_batch tokens[{slot}] has unsupported op `{other}`"
                )));
            }
        }
        match synth.get("controller").and_then(Value::as_str) {
            None => {
                synth.insert(
                    "controller".to_owned(),
                    Value::String("$controller".to_owned()),
                );
            }
            Some("$controller") => {}
            Some(other) => {
                return Err(err(format!(
                    "create_token_batch tokens[{slot}] has unsupported controller `{other}`"
                )));
            }
        }

        let (tapped, attacking, cleanup) =
            extract_token_creation_options(&mut synth, ctx.schema_version)?;

        let qty_val = synth.get("quantity").cloned().ok_or_else(|| {
            err(format!(
                "create_token_batch tokens[{slot}] missing `quantity`"
            ))
        })?;

        let (op, token_def) = if qty_val.is_object() {
            ctx.require_version(3, "create_token_batch dynamic token quantity")?;
            let amount = lower_batch_entry_amount(ctx, &qty_val, hooks)?;
            synth.insert("quantity".to_owned(), Value::from(1));
            let mut def = hooks.lower_fixed_token(ctx, &Value::Object(synth))?;
            if is_sequence {
                readdress_sequence_token(&mut def, parent_ability, root, slot, ctx.schema_version)?;
            }
            let id = def.id.clone();
            (
                Operation::CreateTokenAmount {
                    token: id,
                    amount,
                    recipient: None,
                    tapped,
                    attacking,
                    cleanup,
                },
                def,
            )
        } else {
            let count = qty_val
                .as_u64()
                .and_then(|v| (v > 0).then(|| u32::try_from(v).ok()).flatten())
                .ok_or_else(|| {
                    err(format!(
                        "create_token_batch tokens[{slot}] quantity must be a positive u32"
                    ))
                })?;
            let mut def = hooks.lower_fixed_token(ctx, &Value::Object(synth))?;
            if is_sequence {
                readdress_sequence_token(&mut def, parent_ability, root, slot, ctx.schema_version)?;
            }
            let id = def.id.clone();
            (
                Operation::CreateToken {
                    token: id,
                    count,
                    recipient: None,
                    tapped,
                    attacking,
                    cleanup,
                },
                def,
            )
        };

        body.push(op);
        staged_tokens.push(token_def);
    }

    let entry_x_cohort = is_sequence && raw_tokens.iter().any(|token|
        token["quantity"]["kind"].as_str() == Some("source_entry_x_amount"));
    if entry_x_cohort {
        if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
            || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
            || !ability.has_capability("quantity_expression.source_entry_x")
            || !ability.has_capability("token.creation.fixed_definition")
        {
            return Err(err("entry-X token cohort requires one exact self-entry trigger"));
        }
        let cohort = Operation::EntryXTokenCohort { body: body.clone() };
        cohort.validate().map_err(|error| err(error.detail))?;
    }

    // Commit derivatives only after every entry in the batch lowered cleanly.
    for token_def in staged_tokens {
        if derivatives
            .iter()
            .any(|existing| existing.id == token_def.id)
        {
            return Err(err(format!(
                "create_token_batch produced duplicate derivative token id {:?}",
                token_def.id
            )));
        }
        derivatives.push(token_def);
    }

    if entry_x_cohort {
        Ok(Operation::EntryXTokenCohort { body })
    } else if body.len() == 1 {
        Ok(body.pop().expect("len checked == 1"))
    } else {
        Ok(Operation::Sequence { body })
    }
}

fn lower_batch_entry_amount(ctx: &LoweringContext<'_>, raw: &Value,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<AmountExpr> {
    if raw.get("kind").and_then(Value::as_str) == Some("source_entry_x_amount") {
        return hooks.lower_batch_amount(ctx, raw, "quantity");
    }
    lower_amount(raw, ctx.schema_version)
}

fn lower_controlled_token_copies(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "controlled token copies")?;
    let descriptor = map["copy_batch"].as_object()
        .ok_or_else(|| err("copy_batch must be an object"))?;
    let (subjects, event, zone) = match (
        str_field(descriptor, "kind"), descriptor.get("schema_version").and_then(as_u16),
    ) {
        (Some("target_player_creatures"), Some(1)) => {
            let ability = ctx.current_ability.ok_or_else(|| err("copy batch lost its spell source"))?;
            return lower_target_copy_batch(ctx, map, targets, &[],
                TokenCopyBatchSubjects::TargetPlayerCreatures, ability, hooks);
        }
        (Some("controller_tokens"), Some(1)) =>
            (TokenCopyBatchSubjects::Tokens, "resolve", "stack"),
        (Some("controller_creature_tokens"), Some(6)) =>
            (TokenCopyBatchSubjects::CreatureTokens, "activate", "battlefield"),
        (Some("controller_nontoken_creatures"), Some(1)) =>
            (TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary, "resolve", "stack"),
        (Some("controller_artifact_creatures"), Some(1)) =>
            (TokenCopyBatchSubjects::ControlledArtifactCreatures, "resolve", "stack"),
        _ => return Err(validate_copy_batch_and_explain(map)),
    };
    let fail = || err("controlled token copy batch has an unexpected source or operand");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if map.len() != 3 || descriptor.len() != 2 || str_field(map, "controller") != Some("$controller")
        || !targets.is_empty() || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || ability.event != event || ability.active_zone != zone || !ability.modes.is_empty()
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !ctx.has_capability("token.creation.current_battlefield_copy_batch")
        || !ctx.has_capability("token.creation.fixed_copy")
    {
        return Err(fail());
    }
    if subjects == TokenCopyBatchSubjects::ControlledArtifactCreatures
        && (ability.target_schema.is_some()
            || np_lower_cast_perms::cast_permissions::overload_mana(ctx, ability)?.is_none())
    {
        return Err(err("controlled artifact creature copies require their checked, targetless Overload body"));
    }
    Ok(Operation::CreateTokenCopyBatch { subjects })
}

pub fn lower_announced_opponent_copy_batch(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    let fail = || err("announced copy batch requires one retained creature per opposing controller");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.schema_version < 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || !targets.is_empty() || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || groups != [TokenCopyBatchSubjects::opposing_creature_group()]
        || ![
            "token.creation.announced_opponent_copy_batch", "token.creation.current_battlefield_copy_batch",
            "token.creation.fixed_copy", "target.set.one_per_player", "target.revalidate_resolution",
        ].into_iter().all(|cap| ctx.has_capability(cap))
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || ability.target_schema.as_ref() != Some(&serde_json::json!({
            "categories":["permanent"], "zones":["battlefield"], "types_any":["creature"],
            "controller_relation":"opponent", "distinct_controllers":true, "retain_controller":true,
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        }))
        || effect != &serde_json::json!({
            "op":"create_token_batch", "controller":"$controller",
            "copy_batch":{"kind":"announced_opponent_creatures","schema_version":2}
        })
    {
        return Err(fail());
    }
    Ok(Operation::CreateTokenCopyBatch { subjects: TokenCopyBatchSubjects::AnnouncedOpposingCreatures })
}

pub fn lower_selected_copy_batch(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Option<Operation>> {
    let Some(subjects) = selected_copy_batch_subjects(raw) else { return Ok(None) };
    let ability = ctx.current_ability.ok_or_else(|| err("selected copies lack their spell body"))?;
    let map = raw.as_object().ok_or_else(|| err("selected copies require a closed object"))?;
    lower_target_copy_batch(ctx, map, targets, groups, subjects, ability, hooks).map(Some)
}

fn selected_copy_batch_subjects(raw: &Value) -> Option<TokenCopyBatchSubjects> {
    if raw["op"] != "create_token_batch" {
        return None;
    }
    match raw.pointer("/copy_batch/kind").and_then(Value::as_str)? {
        "announced_hasty_copies" => Some(TokenCopyBatchSubjects::AnnouncedControlledHastyCopies),
        "bounded_opposing_copies" => Some(TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies),
        "announced_permanent_multicopies" => Some(TokenCopyBatchSubjects::AnnouncedPermanentMulticopies),
        _ => None,
    }
}

fn target_copy_batch_contract(subjects: TokenCopyBatchSubjects) -> Option<(Value, Value, &'static [&'static str])> {
    use serde_json::json;
    let (kind, version, schema, additional_caps): (_, _, _, &[&str]) = match subjects {
        TokenCopyBatchSubjects::TargetPlayerCreatures => ("target_player_creatures", 1,
            json!({"categories":["player"],"count":1,"player_relation":"any","zones":["player"]}), &[]),
        TokenCopyBatchSubjects::AnnouncedControlledHastyCopies => ("announced_hasty_copies", 3,
            json!({"categories":["permanent"],"controller_relation":"you","types_any":["creature"],
                "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                "zones":["battlefield"]}),
            &["token.creation.announced_hasty_copy_batch","target.cardinality.any_number",
               "activation.tap_untap_cost.haste","combat.attack.haste","trigger.delayed.fixed_object_action","zone.move.fixed_public_set"]),
        TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies => ("bounded_opposing_copies", 9,
            json!({"categories":["permanent"],"controller_relation":"opponent",
                "types_any":["creature"],"up_to":2,"zones":["battlefield"]}),
            &["activation.tap_untap_cost.haste","combat.attack.haste","continuous.resolution.fixed_keyword_zone_object",
               "trigger.delayed.fixed_object_action","zone.move.fixed_public_set"]),
        TokenCopyBatchSubjects::AnnouncedPermanentMulticopies => ("announced_permanent_multicopies", 8,
            json!({"categories":["permanent"],"count_parameter":{"parameter":"x","schema_version":1,
                "selection":"exact"},"zones":["battlefield"]}),
            &["target.cardinality.mana_announced_x","token.creation.announced_permanent_multicopy"]),
        _ => return None,
    };
    let effect = json!({"op":"create_token_batch","controller":"$controller","copy_batch":{"kind":kind,"schema_version":version}});
    Some((schema, effect, additional_caps))
}

pub fn selected_copy_batch_group(
    schema: &Value,
    effects: &[Value],
) -> Option<np_card_program::artifacts::action_targets::TargetGroup> {
    let [effect] = effects else { return None };
    let subjects = selected_copy_batch_subjects(effect)?;
    let (expected_schema, expected_effect, _) = target_copy_batch_contract(subjects)?;
    if *schema != expected_schema || *effect != expected_effect {
        return None;
    }
    subjects.announced_group()
}

fn lower_target_copy_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    subjects: TokenCopyBatchSubjects,
    ability: &np_lowering_input::input::AbilityIR,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let (schema, exact, additional_caps) = target_copy_batch_contract(subjects)
        .ok_or_else(|| err("unsupported declared copy batch"))?;
    let shape = if let Some(group) = subjects.announced_group() {
        targets.is_empty() && groups == [group]
    } else {
        groups.is_empty() && targets == [TargetRequirement::Player]
    };
    if ctx.schema_version != 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !shape || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.modes.is_empty() || ability.target_schema.as_ref() != Some(&schema)
        || ability.effects.as_slice() != std::slice::from_ref(&exact)
        || exact.as_object() != Some(map)
        || !["target.revalidate_resolution", "token.creation.current_battlefield_copy_batch",
             "token.creation.fixed_copy"].into_iter().chain(additional_caps.iter().copied())
            .all(|cap| ctx.has_capability(cap))
        || !subjects.accepts_copy_batch_cost(hooks.lower_spell_cost(ctx, ability)?.as_ref())
    {
        return Err(err("copy batch requires the exact resolving targets, price and capability carrier"));
    }
    Ok(Operation::CreateTokenCopyBatch { subjects })
}

pub fn lower_announced_x_creature_control_copy(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let fail = || err("announced-X creature control and copy require one exact paid spell and its target");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.schema_version != 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || !np_lowering_input::context::is_spell_source(ctx) || !groups.is_empty()
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.template_id() != Some("announced-x-creature-control-copy-v1")
        || !ability.modes.is_empty() || !ability.handlers.is_empty()
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || !["casting.result.x_bounded_control_then_copy", "continuous.control.fixed_resolution",
            "quantity_expression.declared_effect_amount", "resolution.effect.public_condition",
            "target.mana_value.announced_cast_x", "target.revalidate_resolution", "token.creation.fixed_copy"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || *effect != json!({
            "op":"apply_if_public_condition","schema_version":1,"player":"$controller",
            "cast_fact":"$x","minimum":5,
            "condition":{"kind":"announced_x_creature_control_copy","schema_version":1},
            "effects":[
                {"op":"gain_control","card":"$target.0","controller":"$controller",
                    "duration":"zone_object","source":"$source"},
                {"op":"create_token","controller":"$controller","quantity":1,"copy_spec":{
                    "origin":"target","schema_version":1,"cleanup":"none","keyword_duration":"zone_object",
                    "temporary_keywords":[],"exception":{"add_ability_fragments":[],"add_card_types":[],
                    "add_keywords":[],"add_subtypes":[],"colors":null,"creature_subtypes":null,"power":null,
                    "remove_legendary":false,"schema_version":1,"toughness":null}
                }}
            ]
        })
    {
        return Err(fail());
    }
    let (target, body) = Operation::announced_x_creature_control_copy();
    if targets != [target]
        || hooks.lower_spell_cost(ctx, ability)? != Some(
            np_card_program::artifacts::CostSpec { x_units: 1, ..Default::default() })
    {
        return Err(fail());
    }
    Ok(body)
}

#[cfg(test)]
#[test]
#[ignore = "requires unextracted np-lowering::costs::lower_spell_cost"]
fn control_copy_carrier_preserves_the_target_and_exact_paid_threshold() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;
    let effect: Value = serde_json::from_str(r#"{"cast_fact":"$x","condition":{"kind":"announced_x_creature_control_copy","schema_version":1},"effects":[{"card":"$target.0","controller":"$controller","duration":"zone_object","op":"gain_control","source":"$source"},{"controller":"$controller","copy_spec":{"cleanup":"none","exception":{"add_ability_fragments":[],"add_card_types":[],"add_keywords":[],"add_subtypes":[],"colors":null,"creature_subtypes":null,"power":null,"remove_legendary":false,"schema_version":1,"toughness":null},"keyword_duration":"zone_object","origin":"target","schema_version":1,"temporary_keywords":[]},"op":"create_token","quantity":1}],"minimum":5,"op":"apply_if_public_condition","player":"$controller","schema_version":1}"#).unwrap();
    let mut ability = AbilityIR {
        event: "resolve".into(), active_zone: "stack".into(), destination: Some("graveyard".into()),
        trust_level: "trusted".into(), face_id: Some("front".into()),
        provenance: json!({"template_id":"announced-x-creature-control-copy-v1"}),
        capability_dependencies: ["casting.result.x_bounded_control_then_copy", "continuous.control.fixed_resolution",
            "quantity_expression.declared_effect_amount", "resolution.effect.public_condition",
            "target.mana_value.announced_cast_x", "target.revalidate_resolution", "token.creation.fixed_copy"]
            .map(str::to_owned).to_vec(),
        target_schema: Some(json!({"categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],
            "count":1,"announced_mana_value_limit":{"comparison":"at_most","parameter":"x","schema_version":1}})),
        effects: vec![effect],
        ..Default::default()
    };
    let record = CardRecord { mana_cost: Some("{X}{U}{U}".into()), ..Default::default() };
    let program = CardProgram { faces: vec![FaceIR {
        face_id: "front".into(), mana_cost: record.mana_cost.clone(), ..Default::default()
    }], ..Default::default() };
    let (target, body) = Operation::announced_x_creature_control_copy();
    let lower = |ability: &AbilityIR, target| {
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(ability).unwrap().for_instruction(0);
        lower_announced_x_creature_control_copy(&ctx, &ability.effects[0], &[target], &[], &crate::test_hooks())
    };
    assert_eq!(lower(&ability, target.clone()).unwrap(), body);
    assert!(lower(&ability, TargetRequirement::Creature).is_err());
    ability.effects[0]["minimum"] = json!(4);
    assert!(lower(&ability, target).is_err());
}

pub fn lower_announced_x_token_threshold(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let fail = || err("announced-X token threshold requires two exact groups and its complete priced spell");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let minimum = effect["minimum"].as_u64().and_then(|number| u32::try_from(number).ok())
        .filter(|number| *number > 0).ok_or_else(fail)?;
    let [first, second] = effect["effects"].as_array().map(Vec::as_slice).ok_or_else(fail)? else {
        return Err(fail());
    };
    if ctx.schema_version != 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !targets.is_empty() || !groups.is_empty() || !ability.modes.is_empty()
        || ability.event != "resolve" || ability.active_zone != "stack"
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || !["token.creation.announced_x_threshold", "token.creation.fixed_definition",
             "quantity_expression.declared_effect_amount", "resolution.effect.public_condition"]
            .into_iter().all(|cap| ctx.has_capability(cap))
        || !hooks.lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.x_units > 0)
        || *effect != json!({
            "op":"apply_if_public_condition","player":"$controller","cast_fact":"$x","minimum":minimum,
            "condition":{"kind":"announced_x_additional_tokens","schema_version":1},
            "effects":[first,second],"schema_version":1
        })
    { return Err(fail()); }
    let normal = [first, second].into_iter().map(|node| {
        let mut node = node.as_object().ok_or_else(fail)?.clone();
        if node.len() != 5 || node["op"] != "create_token" || node["controller"] != "$controller"
            || node["quantity"] != "$x" || node["name"].as_str().is_none() || node["characteristics"].as_object().is_none()
        {
            return Err(fail());
        }
        node.insert("quantity".into(), json!({"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}));
        Ok(Value::Object(node))
    }).collect::<LoweringResult<Vec<_>>>()?;
    let synthesized = json!({"op":"create_token_batch","controller":"$controller","tokens":normal});
    let mut staged = derivatives.clone();
    let Operation::Sequence { body } = lower_create_token_batch(
        ctx, synthesized.as_object().expect("fixed token batch"), targets, &mut staged, hooks,
    )? else { return Err(fail()); };
    let result = Operation::AnnouncedXTokenThreshold { minimum, body };
    result.validate().map_err(|error| err(error.detail))?;
    *derivatives = staged;
    Ok(result)
}

fn lower_qualified_controllers_before_destruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;
    use serde_json::json;
    let fail = || err("qualified token creation requires its exact pre-destruction controller set");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let query = json!({
        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
        "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
        "tapped": null, "token": null, "types_all": [],
        "types_any": ["artifact", "enchantment"], "zones": ["battlefield"]
    });
    let raw = map
        .get("token")
        .and_then(Value::as_object)
        .ok_or_else(fail)?;
    if ctx.schema_version != 6
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !targets.is_empty()
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ![
            "token.creation.per_qualified_controller_before_destruction",
            "token.creation.fixed_distributed",
            "token.creation.fixed_definition",
            "permanent.destroy.fixed_set",
            "resolution.effect_program.closed_components",
            "resolution.effect_program.bound_references",
        ]
        .into_iter()
        .all(|cap| ctx.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [creation, destroy]
        if creation.as_object() == Some(map) && *destroy == json!({
            "op":"destroy_all", "source":"$source",
            "set":{"controller_relation":"any", "exclude_source":false,
                "query":query, "target_controller":null}
        }))
        || *map
            != *json!({
                "op":"create_distributed_tokens","controller":"$controller",
                "creator_query":{"predicate":query,"schema_version":1}, "token":raw
            })
            .as_object()
            .expect("fixed distributed token shape")
        || raw.get("op").and_then(Value::as_str) != Some("create_token")
        || raw.get("controller").and_then(Value::as_str) != Some("$controller")
        || raw.get("quantity").and_then(Value::as_u64) != Some(1)
    {
        return Err(fail());
    }
    let token = np_lower_tokens::tokens::register_token(
        derivatives,
        hooks.lower_fixed_token(ctx, &map["token"])?,
    );
    Ok(Operation::CreateToken {
        token,
        count: 1,
        recipient: Some(RecipientRef::BattlefieldControllers {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..Default::default()
            },
        }),
        tapped: false,
        attacking: false,
        cleanup: None,
    })
}

fn validate_copy_batch_and_explain(map: &Map<String, Value>) -> LoweringError {
    let Some(cb) = map.get("copy_batch").and_then(Value::as_object) else {
        return err("create_token_batch `copy_batch` must be an object");
    };
    let kind = cb
        .get("kind")
        .and_then(Value::as_str)
        .unwrap_or("<missing>");
    let ver = cb.get("schema_version").and_then(as_u16);
    if !COPY_BATCH_KINDS
        .iter()
        .any(|(known, expected_ver)| *known == kind && Some(*expected_ver) == ver)
    {
        return err(format!(
            "create_token_batch `copy_batch` has unrecognized kind/schema_version ({kind:?}, {ver:?})"
        ));
    }
    err(format!(
        "create_token_batch `copy_batch` ({kind}, schema_version={}) is not representable on Operation::CreateTokenCopy; add Operation::CreateTokenBatchCopy {{ selector, tapped, cleanup }}",
        ver.unwrap_or(0)
    ))
}

// ============================================================================
// 2. create_token_then_counters (closed validator — fails closed)
// ============================================================================

/// Validate a `create_token_then_counters` instruction and fail closed with the
/// exact minimal artifact addition needed.
///
/// Corpus: 18 cards (17 `blocked_native`, 1 `blocked_upstream`), all with exact
/// keys `["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"]`.
///
/// Minimal artifact addition:
/// ```ignore
/// Operation::CreateTokenThenCounters {
///     token: CardId,
///     kind: CounterKind, // +1/+1

///     amount: AmountExpr, // allow Fixed(0) for schema_version >= 2 (Animal Friend / Gimbal)
///     tapped: bool,
///     attacking: bool,
///     cleanup: Option<TokenCleanup>,
/// }
/// ```
/// plus `effects/tokens.rs` applying the counters on the newly created token(s)
/// before publishing entry/SBA so 0/0 tokens (*Fractal*, *Hydra*, *Gremlin*, *Alien*) survive.
pub(crate) fn lower_create_token_then_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_token_then_counters") {
        return Err(err("create_token_then_counters received unexpected `op`"));
    }
    require_keys(
        &Value::Object(map.clone()),
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "amount",
            "token",
            "token_mechanics",
        ],
        "create_token_then_counters",
    )?;
    allow_keys(
        &Value::Object(map.clone()),
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "amount",
            "token",
            "token_mechanics",
        ],
        "create_token_then_counters",
    )?;
    let ver = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("create_token_then_counters requires integer `schema_version`"))?;
    if !matches!(ver, 1 | 2 | 3) {
        return Err(err(format!(
            "create_token_then_counters has unsupported schema_version {ver} (corpus uses 1..=3)"
        )));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "create_token_then_counters requires `source == \"$source\"`",
        ));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_token_then_counters requires `controller == \"$controller\"`",
        ));
    }
    let mechanics_ok = map
        .get("token_mechanics")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("cr-111-tokens"));
    if !mechanics_ok {
        return Err(err(
            "create_token_then_counters requires `token_mechanics == [\"cr-111-tokens\"]`",
        ));
    }
    let amount = &map["amount"];
    let amount_summary = if let Some(n) = amount.as_u64() {
        format!("fixed({n})")
    } else if let Some(kind) = amount.get("kind").and_then(Value::as_str) {
        kind.to_owned()
    } else {
        return Err(err(
            "create_token_then_counters `amount` must be a non-negative integer or effect-amount object",
        ));
    };
    // Validate the nested token definition if context has an ability & instruction index.
    if ctx.current_ability.is_some() && ctx.current_instruction_index.is_some() {
        let _ = hooks.lower_fixed_token(ctx, &map["token"])?;
    }
    Err(err(format!(
        "create_token_then_counters (schema_version={ver}, amount={amount_summary}) is not representable on Operation::AddCounters (no bound-created-token target); add Operation::CreateTokenThenCounters {{ token, kind: CounterKind::PlusOnePlusOne, amount, tapped, attacking, cleanup }}"
    )))
}

// ============================================================================
// 3. create_role_token (closed validator — fails closed)
// ============================================================================

/// Validate a `create_role_token` instruction (CR 111.10 / CR 303.4j) and fail

///   (*Kibo*'s Banana, *Edge Rover*'s Lander) and `declaration_restriction` (*Koloth*).
/// - `controller_and_target_opponent` (3 hits: *Bloodroot Apothecary*,
///   *Oath of the Grey Host*, *Thran Spider*):
///   Requires schema v6+, `target == "$target.0"`, and exactly 1
///   `TargetRequirement::OpponentPlayer` / `Player` target slot. Lowers to
///   `Operation::Sequence` of `[CreateToken(Controller), CreateToken(AnnouncedTarget { slot: 0 })]`.
///   Inner token validation still fails closed on unsupported predefined profiles
///   (*Thran Spider*'s `tap_colorless_restricted_v1`).
///   Dynamic `quantity` fails closed because `effects/admission.rs` does not
///   admit `Operation::CreateTokenAmount` inside `Operation::Sequence`.
/// - `each_player_except_target` creates one token simultaneously for every other player.
/// - `creator_query` (1 hit: *Fade from History*) — fails closed.
/// - `linked_exile_owner_token_version` (1 hit: *Skyclave Apparition*) — fails closed.
pub fn lower_create_distributed_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_distributed_tokens") {
        return Err(err("create_distributed_tokens received unexpected `op`"));
    }
    if map.contains_key("linked_exile_owner_token_version") {
        return Err(err(
            "create_distributed_tokens `linked_exile_owner_token_version` (e.g., Skyclave Apparition) requires linked-exile mana-value creature token creation for the exiled card's owner",
        ));
    }
    if map.contains_key("creator_query") {
        return lower_qualified_controllers_before_destruction(ctx, map, targets, derivatives, hooks);
    }
    let scope = map
        .get("scope")
        .and_then(Value::as_str)
        .ok_or_else(|| err("create_distributed_tokens requires a string `scope`"))?;
    if !DISTRIBUTED_SCOPES.contains(&scope) {
        return Err(err(format!(
            "create_distributed_tokens has unsupported scope `{scope}`"
        )));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_distributed_tokens requires `controller == \"$controller\"`",
        ));
    }
    let raw_token = map
        .get("token")
        .ok_or_else(|| err("create_distributed_tokens requires `token`"))?;
    let tok_obj = raw_token
        .as_object()
        .ok_or_else(|| err("create_distributed_tokens `token` must be an object"))?;

    let controller_and_target_opponent = scope == "controller_and_target_opponent";
    let except_target = scope == "each_player_except_target";
    let recipient = match scope {
        "each_player" => RecipientRef::AllPlayers,
        "each_opponent" => RecipientRef::Opponents,
        "controller_and_target_opponent" => {
            ctx.require_version(
                6,
                "create_distributed_tokens (scope=controller_and_target_opponent)",
            )?;
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        "each_player_except_target" => {
            ctx.require_version(6, "create_distributed_tokens (scope=each_player_except_target)")?;
            if str_field(map, "target") != Some("$target.0")
                || targets != [TargetRequirement::Player]
                || !ctx.current_ability.is_some_and(|ability| {
                    ability.event == "resolve" && ability.active_zone == "stack"
                        && ability.effects.len() == 1 && ability.modes.is_empty()
                        && ability.has_capability("token.creation.fixed_distributed")
                })
            {
                return Err(err("token recipient exclusion requires a resolving spell and one player target"));
            }
            RecipientRef::AllPlayersExceptTarget { slot: 0 }
        }
        _ => unreachable!(),
    };

    for key in map.keys() {
        let allowed = if controller_and_target_opponent || except_target {
            matches!(
                key.as_str(),
                "op" | "controller" | "scope" | "target" | "token"
            )
        } else {
            matches!(key.as_str(), "op" | "controller" | "scope" | "token")
        };
        if !allowed {
            return Err(err(format!(
                "create_distributed_tokens has unsupported field `{key}`"
            )));
        }
    }
    if controller_and_target_opponent {
        if str_field(map, "target") != Some("$target.0") {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) requires `target == \"$target.0\"`",
            ));
        }
        if !matches!(
            targets,
            [TargetRequirement::OpponentPlayer | TargetRequirement::Player]
        ) {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) requires exactly one OpponentPlayer or Player target",
            ));
        }
    } else if !except_target && !targets.is_empty() {
        return Err(err(format!(
            "create_distributed_tokens (scope={scope}) does not accept targets"
        )));
    }

    let mut normalized = tok_obj.clone();
    match normalized.get("op").and_then(Value::as_str) {
        None => {
            normalized.insert("op".to_owned(), Value::String("create_token".to_owned()));
        }
        Some("create_token") => {}
        Some(other) => {
            return Err(err(format!(
                "create_distributed_tokens inner token has unsupported op `{other}`"
            )));
        }
    }
    match normalized.get("controller").and_then(Value::as_str) {
        None => {
            normalized.insert(
                "controller".to_owned(),
                Value::String("$controller".to_owned()),
            );
        }
        Some("$controller") => {}
        Some(other) => {
            return Err(err(format!(
                "create_distributed_tokens inner token has unsupported controller `{other}`"
            )));
        }
    }
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;
    let qty_val = normalized
        .get("quantity")
        .cloned()
        .ok_or_else(|| err("create_distributed_tokens inner token missing `quantity`"))?;

    if except_target && (qty_val.as_u64() != Some(1) || tapped || attacking || cleanup.is_some()) {
        return Err(err("token recipient exclusion requires exactly one ordinary token for each other player"));
    }
    let (op, token_def) = if qty_val.is_object() {
        if controller_and_target_opponent {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) does not support dynamic token quantity because Sequence does not admit CreateTokenAmount",
            ));
        }
        ctx.require_version(3, "create_distributed_tokens dynamic token quantity")?;
        let amount = lower_amount(&qty_val, ctx.schema_version)?;
        normalized.insert("quantity".to_owned(), Value::from(1));
        let def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        let id = def.id.clone();
        (
            Operation::CreateTokenAmount {
                token: id,
                amount,
                recipient: Some(recipient),
                tapped,
                attacking,
                cleanup,
            },
            def,
        )
    } else {
        let count = qty_val
            .as_u64()
            .and_then(|v| (v > 0).then(|| u32::try_from(v).ok()).flatten())
            .ok_or_else(|| {
                err("create_distributed_tokens inner token quantity must be a positive u32")
            })?;
        let def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        if controller_and_target_opponent {
            ctx.require_version(
                4,
                "create_distributed_tokens (scope=controller_and_target_opponent) Sequence nested token addressing",
            )?;
            let ability = ctx.current_ability.ok_or_else(|| {
                err("create_distributed_tokens requires an active parent ability")
            })?;
            let root = ctx.current_instruction_index.ok_or_else(|| {
                err("create_distributed_tokens requires an active parent instruction index")
            })?;
            let parent_ability = ability.key.as_str();

            let mut def0 = def.clone();
            readdress_sequence_token(&mut def0, parent_ability, root, 0, ctx.schema_version)?;
            let id0 = def0.id.clone();

            let mut def1 = def;
            readdress_sequence_token(&mut def1, parent_ability, root, 1, ctx.schema_version)?;
            let id1 = def1.id.clone();

            if id0 == id1 {
                return Err(err(
                    "create_distributed_tokens produced identical nested derivative token ids",
                ));
            }
            for staged in [def0, def1] {
                if derivatives.iter().any(|existing| existing.id == staged.id) {
                    return Err(err(format!(
                        "create_distributed_tokens produced duplicate derivative token id {:?}",
                        staged.id
                    )));
                }
                derivatives.push(staged);
            }
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::CreateToken {
                        token: id0,
                        count,
                        recipient: Some(RecipientRef::Controller),
                        tapped,
                        attacking,
                        cleanup: cleanup.clone(),
                    },
                    Operation::CreateToken {
                        token: id1,
                        count,
                        recipient: Some(recipient),
                        tapped,
                        attacking,
                        cleanup,
                    },
                ],
            });
        }
        let id = def.id.clone();
        (
            Operation::CreateToken {
                token: id,
                count,
                recipient: Some(recipient),
                tapped,
                attacking,
                cleanup,
            },
            def,
        )
    };

    if derivatives
        .iter()
        .any(|existing| existing.id == token_def.id)
    {
        return Err(err(format!(
            "create_distributed_tokens produced duplicate derivative token id {:?}",
            token_def.id
        )));
    }
    derivatives.push(token_def);
    Ok(op)
}


#[derive(Serialize)]
struct NestedTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    path: &'a InstructionPath,
}

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                canonical_write(val, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                canonical_write(val, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

fn sha256_canonical_json(value: &impl Serialize) -> LoweringResult<String> {
    let payload = serde_json::to_value(value)
        .map_err(|e| err(format!("cannot serialize canonical payload: {e}")))?;
    let mut canonical = Vec::new();
    canonical_write(&payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize payload: {e}")))?;
    let hash = crate::sha256::sha256(&canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.iter() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

fn compute_definition_sha256(token: &TokenDefinition) -> LoweringResult<String> {
    let mut payload = serde_json::to_value(token)
        .map_err(|e| err(format!("cannot serialize token definition: {e}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    let mut canonical = Vec::new();
    canonical_write(&payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize token definition: {e}")))?;
    let hash = crate::sha256::sha256(&canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.iter() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

/// Re-address a `TokenDefinition` lowered at `root` to match
/// `artifacts::derivative_address::derivative_id(parent_ability, &[Sequence, slot])`
/// byte-for-byte, updating any ability id prefixes and recomputing `definition_sha256`.
fn readdress_sequence_token(
    token_def: &mut TokenDefinition,
    parent_ability: &str,
    root: usize,
    slot: usize,
    schema_version: u16,
) -> LoweringResult<()> {
    let nested_path = InstructionPath::flat(root)
        .and_then(|p| p.child(InstructionBranch::Sequence, slot))
        .ok_or_else(|| err("create_token_batch nested instruction path exceeds bound"))?;
    let address = NestedTokenAddress {
        kind: "native-nested-token-v4",
        ability: parent_ability,
        path: &nested_path,
    };
    let nested_id = format!("token:v4:{}", sha256_canonical_json(&address)?);
    let old_id = token_def.id.clone();
    for ability in &mut token_def.abilities {
        if let Some(suffix) = ability.id.strip_prefix(&old_id) {
            ability.id = format!("{nested_id}{suffix}");
        } else {
            return Err(err(format!(
                "token ability id {:?} does not share parent token prefix {:?}",
                ability.id, old_id
            )));
        }
    }
    token_def.id = nested_id;
    token_def.instruction_path = Some(nested_path);
    token_def.definition_sha256.clear();
    if !token_def.validate_for_pack(schema_version) {
        return Err(err(
            "re-addressed batch token failed artifacts::token::validate_for_pack",
        ));
    }
    token_def.definition_sha256 = compute_definition_sha256(token_def)?;
    Ok(())
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use np_lower_tokens::tokens::earthbend::lower_earthbend_land;
    use np_lower_tokens::tokens::incubate::lower_incubate;
    // Match the same handler registered for the populate opcode.
    use crate::counters_tokens::lower_populate;
    use np_lower_tokens::tokens::roles::lower_create_role_token;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::{CardType, Keyword, ManaColor};
    use serde_json::json;

    fn test_record_program(
        event: &str,
        active_zone: &str,
        caps: Vec<&str>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery".to_string()
            } else {
                "Creature".to_string()
            },
            mana_cost: Some("{3}".to_string()),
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
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction_with_groups"]
    fn announced_copy_batch_preserves_the_distinct_retained_opponent_group() {
        let (record, mut program) = test_record_program("resolve", "stack", vec![
            "token.creation.announced_opponent_copy_batch", "token.creation.current_battlefield_copy_batch",
            "token.creation.fixed_copy", "target.set.one_per_player", "target.revalidate_resolution",
        ]);
        let effect = json!({"op":"create_token_batch","controller":"$controller","copy_batch":{
            "kind":"announced_opponent_creatures","schema_version":2
        }});
        program.abilities[0].effects = vec![effect.clone()];
        program.abilities[0].target_schema = Some(json!({
            "categories":["permanent"], "zones":["battlefield"], "types_any":["creature"],
            "controller_relation":"opponent", "distinct_controllers":true, "retain_controller":true,
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        }));
        let check = |program: &CardProgram| -> LoweringResult<Operation> {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ability).unwrap().for_instruction(0);
            let _groups = np_lower_targets::targets::lower_target_groups(&ctx, ability.target_schema.as_ref().unwrap())?;
            unreachable!("ignored: requires unextracted np-lowering::instructions::lower_instruction_with_groups")
        };
        assert_eq!(check(&program).unwrap(), Operation::CreateTokenCopyBatch {
            subjects: TokenCopyBatchSubjects::AnnouncedOpposingCreatures,
        });
        program.abilities[0].target_schema.as_mut().unwrap()["retain_controller"] = json!(false);
        assert!(check(&program).is_err());
    }

    #[test]
    fn controlled_token_copy_batches_keep_their_exact_selector_and_authority() {
        for (kind, version, event, zone, subjects) in [
            ("controller_tokens", 1, "resolve", "stack", TokenCopyBatchSubjects::Tokens),
            ("controller_creature_tokens", 6, "activate", "battlefield", TokenCopyBatchSubjects::CreatureTokens),
            ("controller_nontoken_creatures", 1, "resolve", "stack", TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary),
        ] {
            let node = json!({"op": "create_token_batch", "controller": "$controller",
                "copy_batch": {"kind": kind, "schema_version": version}});
            let (record, mut program) = test_record_program(event, zone,
                vec!["token.creation.current_battlefield_copy_batch", "token.creation.fixed_copy"]);
            program.abilities[0].effects = vec![node.clone()];
            let check = |program: &CardProgram, node: &Value, targets: &[TargetRequirement]| {
                let ctx = LoweringContext::new(&record, program, 6)
                    .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
                lower_create_token_batch(&ctx, node.as_object().unwrap(), targets, &mut vec![], &crate::test_hooks())
            };
            assert_eq!(check(&program, &node, &[]).unwrap(),
                Operation::CreateTokenCopyBatch { subjects });
            assert!(check(&program, &node, &[TargetRequirement::Creature]).is_err());
            for (field, value) in [("/controller", json!("$opponent")),
                ("/copy_batch/schema_version", json!(99))] {
                let mut malformed = node.clone();
                *malformed.pointer_mut(field).unwrap() = value;
                program.abilities[0].effects = vec![malformed.clone()];
                assert!(check(&program, &malformed, &[]).is_err());
            }
            program.abilities[0].effects = vec![node.clone()];
            program.abilities[0].active_zone = "graveyard".into();
            assert!(check(&program, &node, &[]).is_err());
        }
    }

    #[test]
    fn create_token_batch_lowers_mixed_creatures_and_predefined_tokens() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Song of Earendil shape: Treasure + Flying Bird
        let raw = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Treasure Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Treasure",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color."
                    }
                },
                {
                    "name": "Bird Token",
                    "quantity": 2,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Bird",
                        "colors": ["U"],
                        "power": "1",
                        "toughness": "1",
                        "keywords": ["Flying"],
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let mut derivatives = Vec::new();
        let op = lower_create_token_batch(&ctx, raw.as_object().unwrap(), &[], &mut derivatives, &crate::test_hooks())
            .expect("mixed batch lowers cleanly");
        assert_eq!(derivatives.len(), 2);
        assert!(derivatives[0].id.starts_with("token:v4:"));
        assert!(derivatives[1].id.starts_with("token:v4:"));
        assert_ne!(derivatives[0].id, derivatives[1].id);
        assert!(
            derivatives[0].abilities[0]
                .id
                .starts_with(&derivatives[0].id)
        );
        assert_eq!(derivatives[0].card_types, vec![CardType::Artifact]);
        assert_eq!(derivatives[1].colors, vec![ManaColor::Blue]);
        assert_eq!(derivatives[1].keywords, vec![Keyword::Flying]);
        let Operation::Sequence { body } = op else {
            panic!("expected Operation::Sequence");
        };
        assert_eq!(body.len(), 2);
        assert!(matches!(
            &body[0],
            Operation::CreateToken { token, count: 1, .. } if token == &derivatives[0].id
        ));
        assert!(matches!(
            &body[1],
            Operation::CreateToken { token, count: 2, .. } if token == &derivatives[1].id
        ));
    }

    #[test]
    fn create_token_batch_rejects_duplicate_characteristics_dedup_collision() {
        let (record, program) = test_record_program(
            "permanent.enter.self",
            "battlefield",
            vec!["token.creation.fixed_definition"],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Somberwald Beastmaster shape: two identical Beast tokens need distinct v4 slot IDs.
        let raw = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Beast Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Beast",
                        "colors": ["G"],
                        "power": "3",
                        "toughness": "3",
                        "literal_token_name_version": 1
                    }
                },
                {
                    "name": "Beast Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Beast",
                        "colors": ["G"],
                        "power": "3",
                        "toughness": "3",
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let mut derivatives = Vec::new();
        let op = lower_create_token_batch(&ctx, raw.as_object().unwrap(), &[], &mut derivatives, &crate::test_hooks())
            .expect("distinct slot IDs allow identical token characteristics");
        assert_eq!(derivatives.len(), 2);
        assert_ne!(derivatives[0].id, derivatives[1].id);
        assert!(matches!(op, Operation::Sequence { body } if body.len() == 2));
    }

    #[test]
    fn create_token_batch_fails_closed_on_copy_batch_and_farmer_cotton() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let copy_batch = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": { "kind": "opposing_permanent_pair", "schema_version": 10 }
        });
        let msg =
            lower_create_token_batch(&ctx, copy_batch.as_object().unwrap(), &[], &mut Vec::new(), &crate::test_hooks())
                .unwrap_err()
                .message;
        assert!(msg.contains("CreateTokenBatchCopy"));

        let farmer_cotton = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Halfling Token",
                    "quantity": { "coefficient": 1, "kind": "source_entry_x_amount", "schema_version": 1 },
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Halfling",
                        "colors": ["W"],
                        "power": "1",
                        "toughness": "1",
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let msg = lower_create_token_batch(
            &ctx,
            farmer_cotton.as_object().unwrap(),
            &[],
            &mut Vec::new(), &crate::test_hooks())
        .unwrap_err()
        .message;
        assert!(msg.contains("source_entry_x"));
    }

    #[test]
    fn closed_validators_fail_closed_with_exact_gap_diagnostics() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let then_cnt = json!({
            "op": "create_token_then_counters",
            "schema_version": 1,
            "source": "$source",
            "controller": "$controller",
            "amount": 3,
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
        assert!(
            lower_create_token_then_counters(
                &ctx,
                then_cnt.as_object().unwrap(),
                &[],
                &mut Vec::new(), &crate::test_hooks())
            .unwrap_err()
            .message
            .contains("CreateTokenThenCounters")
);

        let role = json!({
            "op": "create_role_token",
            "controller": "$controller",
            "name": "Wicked",
            "quantity": 1,
            "aura_target_ref": "$target.0",
            "characteristics": { "type_line": "Token Enchantment \u{2014} Aura Role", "colors": [] }
        });
        let h = crate::test_hooks();
        assert_eq!(
            lower_create_role_token(
                &ctx,
                role.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
                &h.lower_continuous,
                &h.helper_hooks.lower_trigger,
                &h.lower_instruction,
            )
            .unwrap_err()
            .message,
            r#"create_role_token.characteristics is missing required key "ability_fragments""#
);

        let incubate = json!({
            "op": "incubate",
            "schema_version": 1,
            "controller": "$controller",
            "source": "$source",
            "amount": 4,
            "repetitions": 1
        });
        assert!(matches!(
            lower_incubate(&ctx, incubate.as_object().unwrap(), &[], &mut Vec::new())
                .expect("schema-v6 incubate lowers directly to Operation::Incubate"),
            Operation::Incubate {
                amount: AmountExpr::Fixed(4),
                repetitions: 1,
            }
        ));
        let mut incubate_zero = incubate.clone();
        incubate_zero["amount"] = json!(0);
        assert!(
            lower_incubate(
                &ctx,
                incubate_zero.as_object().unwrap(),
                &[],
                &mut Vec::new()
            )
            .is_err()
        );
        assert!(
            lower_incubate(
                &ctx,
                incubate.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new()
            )
            .is_err()
        );
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_incubate(&ctx_v5, incubate.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("schema-v6")
        );

        let earthbend = json!({
            "op": "earthbend_land",
            "target": "$target.0",
            "amount": 2
        });
        assert!(matches!(
            lower_earthbend_land(&ctx, earthbend.as_object().unwrap(), &[], &mut Vec::new())
                .expect("schema-v6 earthbend_land lowers directly to Operation::Earthbend"),
            Operation::Earthbend {
                target: 0,
                amount: AmountExpr::Fixed(2),
            }
        ));

        let populate = json!({ "op": "populate" });
        let pop_op = lower_populate(&ctx, populate.as_object().unwrap(), &[], &mut Vec::new())
            .expect("plain populate lowers directly to Operation::Populate");
        assert!(matches!(pop_op, Operation::Populate));

        assert!(
            lower_populate(
                &ctx,
                populate.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("targets")
        );

        // Sundering Growth's destroy clause supplies the ability's target.
        let mut sundering_growth = program.clone();
        let ability = &mut sundering_growth.abilities[0];
        ability.target_schema = Some(json!({
            "categories": ["permanent"], "count": 1,
            "types_any": ["artifact", "enchantment"], "zones": ["battlefield"]
        }));
        ability.effects = vec![json!({"card": "$target.0", "op": "destroy"}), populate.clone()];
        let base = LoweringContext::new(&record, &sundering_growth, 6);
        let sundering_ctx = base.for_ability(&sundering_growth.abilities[0]).unwrap()
            .for_instruction(1);
        let targets = [TargetRequirement::Object {
            predicate: np_card_program::artifacts::ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..Default::default()
            },
        }];
        assert_eq!(
            lower_populate(&sundering_ctx, populate.as_object().unwrap(), &targets, &mut Vec::new())
                .unwrap(),
            Operation::Populate
        );

        let pop_full_flowering = json!({
            "op": "populate",
            "schema_version": 2,
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 }
        });
        assert!(
            lower_populate(
                &ctx,
                pop_full_flowering.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("unexpected instruction fields: got {\"count\", \"op\", \"schema_version\"}, expected [\"op\"]")
        );

        let pop_ghired = json!({ "op": "populate", "attacking": true });
        assert!(
            lower_populate(&ctx, pop_ghired.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("unexpected instruction fields: got {\"attacking\", \"op\"}, expected [\"op\"]")
        );

        let pop_determined = json!({ "op": "populate", "schema_version": 3 });
        let lower_cleanup = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            lower_populate(&ctx, pop_determined.as_object().unwrap(), &[], &mut Vec::new())
        };
        let cleanup_error = "populate with haste and cleanup requires the controller's beginning-of-combat trigger";
        assert_eq!(lower_cleanup(&program).unwrap_err().message, cleanup_error);
        let mut combat_program = program.clone();
        let ability = &mut combat_program.abilities[0];
        ability.event = "step.begin".into();
        ability.active_zone = "battlefield".into();
        ability.destination = None;
        ability.effects = vec![pop_determined.clone()];
        ability.event_condition = Some(json!({"all": [
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"beginning_combat"}
        ]}));
        ability.capability_dependencies.extend([
            "token.creation.fixed_copy", "continuous.resolution.fixed_keyword_zone_object",
            "trigger.delayed.fixed_object_action",
        ].map(str::to_owned));
        assert_eq!(lower_cleanup(&combat_program).unwrap(), Operation::PopulateWithHasteAndCleanup);
        combat_program.abilities[0].event_condition.as_mut().unwrap()["all"][1]["value"] = json!("end");
        assert_eq!(lower_cleanup(&combat_program).unwrap_err().message, cleanup_error);

        let dist = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_player",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut dist_derivatives = Vec::new();
        let dist_op = lower_create_distributed_tokens(
            &ctx,
            dist.as_object().unwrap(),
            &[],
            &mut dist_derivatives, &crate::test_hooks())
        .expect("each_player plain token lowers directly to AllPlayers");
        assert_eq!(dist_derivatives.len(), 1);
        assert!(matches!(
            dist_op,
            Operation::CreateToken {
                token,
                count: 1,
                recipient: Some(RecipientRef::AllPlayers),
                tapped: false,
                attacking: false,
                cleanup: None,
            } if token == dist_derivatives[0].id
        ));

        let dist_opp = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_opponent",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Soldier Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Soldier",
                    "colors": ["W"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut opp_derivatives = Vec::new();
        let opp_op = lower_create_distributed_tokens(
            &ctx,
            dist_opp.as_object().unwrap(),
            &[],
            &mut opp_derivatives, &crate::test_hooks())
        .expect("each_opponent plain token lowers directly to Opponents");
        assert_eq!(opp_derivatives.len(), 1);
        assert!(matches!(
            opp_op,
            Operation::CreateToken {
                recipient: Some(RecipientRef::Opponents),
                ..
            }
        ));

        // Bloodroot Apothecary shape: Treasure token for controller and target opponent.
        let bloodroot = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Treasure Token",
                "quantity": 1,
                "characteristics": {
                    "activated_ability_profile": "tap_sac_any_color_mana_v1",
                    "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                    "type_line": "Token Artifact \u{2014} Treasure",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut bloodroot_derivatives = Vec::new();
        let bloodroot_op = lower_create_distributed_tokens(
            &ctx,
            bloodroot.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
            &mut bloodroot_derivatives, &crate::test_hooks())
        .expect("Bloodroot Apothecary lowers to Sequence of Controller + AnnouncedTarget");
        assert_eq!(bloodroot_derivatives.len(), 2);
        let expected_id0 = bloodroot_derivatives[0].id.clone();
        let expected_id1 = bloodroot_derivatives[1].id.clone();
        assert_ne!(expected_id0, expected_id1);
        assert!(matches!(
            bloodroot_op,
            Operation::Sequence { body }
                if body.len() == 2
                    && matches!(
                        &body[0],
                        Operation::CreateToken {
                            token,
                            count: 1,
                            recipient: Some(RecipientRef::Controller),
                            tapped: false,
                            attacking: false,
                            cleanup: None,
                        } if *token == expected_id0
                    )
                    && matches!(
                        &body[1],
                        Operation::CreateToken {
                            token,
                            count: 1,
                            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                            tapped: false,
                            attacking: false,
                            cleanup: None,
                        } if *token == expected_id1
                    )
        ));

        // Oath of the Grey Host shape: Food token for controller and target opponent.
        let oath = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut oath_derivatives = Vec::new();
        let oath_op = lower_create_distributed_tokens(
            &ctx,
            oath.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut oath_derivatives, &crate::test_hooks())
        .expect("Oath of the Grey Host lowers with Player target");
        assert_eq!(oath_derivatives.len(), 2);
        assert_ne!(oath_derivatives[0].id, oath_derivatives[1].id);
        assert!(matches!(oath_op, Operation::Sequence { body } if body.len() == 2));

        // Reject non-player target.
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                oath.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(), &crate::test_hooks())
            .is_err()
);
        // Reject schema v5.
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_create_distributed_tokens(
                &ctx_v5,
                oath.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(), &crate::test_hooks())
            .unwrap_err()
            .message
            .contains("schema-v6")
);
        // Reject missing target field.
        let mut missing_target = oath.clone();
        missing_target.as_object_mut().unwrap().remove("target");
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                missing_target.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(), &crate::test_hooks())
            .unwrap_err()
            .message
            .contains("target")
);
        // Reject missing target requirement.
        assert!(
            lower_create_distributed_tokens(&ctx, oath.as_object().unwrap(), &[], &mut Vec::new(), &crate::test_hooks())
                .is_err()
);
        // Reject extra keys.
        let mut extra_key = oath.clone();
        extra_key
            .as_object_mut()
            .unwrap()
            .insert("extra".to_owned(), json!(true));
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                extra_key.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(), &crate::test_hooks())
            .unwrap_err()
            .message
            .contains("unsupported field `extra`")
);
    }

    #[test]
    fn create_distributed_tokens_controller_and_target_opponent_emits_distinct_nested_ids() {
        let payload = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let (rec, prog) =
            test_record_program("resolve", "stack", vec!["token.creation.fixed_definition"]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let op = lower_create_distributed_tokens(
            &ctx,
            payload.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs, &crate::test_hooks())
        .expect("controller_and_target_opponent should lower");

        assert_eq!(derivs.len(), 2);
        assert_ne!(derivs[0].id, derivs[1].id);
        match op {
            Operation::Sequence { body } => {
                assert_eq!(body.len(), 2);
                match (&body[0], &body[1]) {
                    (
                        Operation::CreateToken {
                            token: id0,
                            recipient: Some(RecipientRef::Controller),
                            ..
                        },
                        Operation::CreateToken {
                            token: id1,
                            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                            ..
                        },
                    ) => {
                        assert_eq!(id0, &derivs[0].id);
                        assert_eq!(id1, &derivs[1].id);
                        assert_ne!(id0, id1);
                    }
                    other => panic!("unexpected sequence body: {other:?}"),
                }
            }
            other => panic!("expected Operation::Sequence, got {other:?}"),
        }
    }

    #[test]
    fn create_distributed_tokens_rejects_unrepresented_variants_closed() {
        let (rec, prog) = test_record_program(
            "permanent.leave.self",
            "battlefield",
            vec!["token.creation.linked_exile_owner_mana_value"],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Skyclave Apparition (d90af00a-d322-4265-9954-7b1e80702e18)
        let skyclave = json!({
            "op": "create_distributed_tokens",
            "binding_id": "ability-exile:87399790b81a8c04cfb3ed9d",
            "linked_exile_owner_token_version": 1
        });
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                skyclave.as_object().unwrap(),
                &[],
                &mut derivs, &crate::test_hooks())
            .unwrap_err()
            .message
            .contains("linked_exile_owner_token_version")
);

        // Death by Dragons (each_player_except_target)
        let mut dragon = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_player_except_target",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Dragon Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Dragon",
                    "colors": ["R"],
                    "power": "5",
                    "toughness": "5",
                    "keywords": ["Flying"],
                    "literal_token_name_version": 1
                }
            }
        });
        assert!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs, &crate::test_hooks()).is_err());
        let (rec, mut prog) = test_record_program(
            "resolve",
            "stack",
            vec![
                "combat.block.flying",
                "target.revalidate_resolution",
                "token.creation.fixed_definition",
                "token.creation.fixed_distributed",
            ],
        );
        prog.abilities[0].effects = vec![dragon.clone()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs, &crate::test_hooks()).unwrap(), Operation::CreateToken {
            count: 1, recipient: Some(RecipientRef::AllPlayersExceptTarget { slot: 0 }), ..
        }));
        let mut missing_definition = prog.clone();
        missing_definition.abilities[0].capability_dependencies
            .retain(|capability| capability != "token.creation.fixed_definition");
        let missing_ctx = LoweringContext::new(&rec, &missing_definition, 6)
            .for_ability(&missing_definition.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_create_distributed_tokens(
            &missing_ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs, &crate::test_hooks()).unwrap_err().message.contains("token.creation.fixed_definition"));
        dragon["target"] = json!("$target.1");
        assert!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs, &crate::test_hooks()).is_err());
    }
}


#[cfg(test)]
#[test]
fn paid_toughness_producer_derives_exact_food_without_a_separate_mana_capability() {
    use np_lowering_input::input::CardProgram;
    use np_card_program::artifacts::quantity::{BoundAmountRef, PaidObjectCharacteristic};
    use serde_json::json;

    let (_, effect) = np_lower_tokens::tokens::paid_toughness_food_nodes();
    let (record, mut program) = super::support::make_ctx_data("activate", "battlefield", None, vec![effect]);
    let ability = &mut program.abilities[0];
    ability.cost_schema = Some(json!({"choices":[{"k":"sacrifice_one","n":1,"z":"battlefield","q":{
        "controller":"$actor","known_to_actor":true,"types_any":["creature"],"zones":["battlefield"]
    }}]}));
    ability.capability_dependencies = [
        "activation.selected_zone_change.fixed", "quantity_expression.paid_activation_creature_stat",
        "quantity_expression.scalar_effect_amount", "resolution.effect.paid_creature_toughness_food",
        "token.creation.fixed_definition",
    ].into_iter().map(str::to_owned).collect();
    let lower = |program: &CardProgram| {
        let ability = &program.abilities[0];
        let ctx = LoweringContext::new(&record, program, 6).for_ability(ability).unwrap().for_instruction(0);
        let mut tokens = Vec::new();
        let result = lower_paid_creature_food(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut tokens, &crate::test_hooks());
        (result, tokens)
    };
    let (result, tokens) = lower(&program);
    let [token] = tokens.as_slice() else { panic!("expected exactly one derivative") };
    assert_eq!(
        result.unwrap(),
        Operation::CreateFoodByPaidToughness {
            token: token.id.clone(),
            amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: np_card_program::artifacts::cost::CostSlotId(0),
                characteristic: PaidObjectCharacteristic::Toughness,
            }),
        }
    );
    assert_eq!(token.subtypes.as_slice(), ["food"]);
    assert_eq!(token.abilities[0].instructions, [Operation::GainLife { amount: 3 }]);
    assert!(token.validate_for_pack(6));
    for (field, value) in [
        ("types_any", json!(["artifact"])),
        ("controller", json!("$opponent")),
        ("exclude_ref", json!("$source")),
    ] {
        let mut malformed = program.clone();
        malformed.abilities[0].cost_schema.as_mut().unwrap()["choices"][0]["q"][field] = value;
        let (denied, tokens) = lower(&malformed);
        assert!(denied.is_err() && tokens.is_empty(), "accepted changed {field}");
    }

    program.abilities[0].cost_schema.as_mut().unwrap()["choices"][0]["n"] = json!(2);
    let (denied, tokens) = lower(&program);
    assert!(denied.is_err() && tokens.is_empty());
}

/// This Food result needs the same exact creature payment as native admission.
/// The shared stat binder deliberately accepts other battlefield sacrifices.
fn require_paid_creature_food_choice(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;

    let invalid = || err("Food threshold requires exactly one creature sacrifice by the actor");
    let choices = ctx.current_ability
        .and_then(|ability| ability.cost_schema.as_ref())
        .and_then(|cost| cost.get("choices"))
        .and_then(Value::as_array)
        .ok_or_else(invalid)?;
    let [choice] = choices.as_slice() else {
        return Err(invalid());
    };
    let choice = choice.as_object().ok_or_else(invalid)?;
    if choice.len() != 4 || str_field(choice, "k") != Some("sacrifice_one")
        || str_field(choice, "z") != Some("battlefield")
        || choice.get("n").and_then(Value::as_u64) != Some(1)
    {
        return Err(invalid());
    }
    let mut query = choice.get("q").and_then(Value::as_object).cloned().ok_or_else(invalid)?;
    if query.remove("controller").as_ref().and_then(Value::as_str) != Some("$actor") {
        return Err(invalid());
    }
    let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
        &Value::Object(query), None, None, None, ctx.schema_version, true, true, false,
    )?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Creature],
        known_to_actor: Some(true),
        ..ObjectPredicate::default()
    }) {
        return Err(invalid());
    }
    Ok(())
}

pub fn lower_paid_creature_food(
    ctx: &np_lowering_input::context::LoweringContext<'_>,
    map: &serde_json::Map<String, serde_json::Value>,
    targets: &[np_card_program::artifacts::TargetRequirement],
    derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> np_lowering_input::context::LoweringResult<np_card_program::artifacts::Operation> {
    use np_lowering_input::context::{err, is_event_zone};
    use np_lower_inst_helpers::helpers::has_all_caps;
    use np_lower_queries::quantities::paid_object_activation::lower_verified_paid_object_amount;
    use np_lower_tokens::tokens::register_token;
    use np_card_program::artifacts::Operation;
    let (fixed, expected) = np_lower_tokens::tokens::paid_toughness_food_nodes();
    if ctx.schema_version != 6 || !targets.is_empty() || !is_event_zone(ctx, "activate", "battlefield")
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || expected.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| ability.effects.as_slice() == std::slice::from_ref(&expected))
        || !has_all_caps(ctx, &["activation.selected_zone_change.fixed",
            "quantity_expression.paid_activation_creature_stat", "quantity_expression.scalar_effect_amount",
            "resolution.effect.paid_creature_toughness_food", "token.creation.fixed_definition"])
    {
        return Err(err("Food threshold needs its exact paid creature toughness and one Food definition"));
    }
    require_paid_creature_food_choice(ctx)?;
    let amount = lower_verified_paid_object_amount(ctx, &expected["quantity"]["toughness"])?;
    let token = register_token(derivatives, hooks.lower_fixed_token(ctx, &fixed)?);
    let result = Operation::CreateFoodByPaidToughness { token, amount };
    result.validate().map_err(|error| err(error.to_string()))?;
    Ok(result)
}
