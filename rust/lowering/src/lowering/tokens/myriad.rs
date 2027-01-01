//! Wave-9 `choose_myriad_token_destinations` and attacking-token destination
//! lowering helpers (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    AttackDestinationScope,
    AttackingTokenSource,
    Operation,
};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext,
    LoweringResult,
    allow_keys,
    err,
    exact_bool,
    exact_str,
    exact_u16,
    require_keys,
    str_field,
};
use crate::lowering::tokens::{lower_fixed_token, parse_token_cleanup, register_token};
use crate::lowering::tokens::copy_overrides::{lower_copy_quantity, parse_copy_exception_v6};

const MYRIAD_ALLOWED_KEYS: &[&str] = &[
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "op",
    "player",
];

const FIXED_ATTACKING_DESTINATIONS_ALLOWED_KEYS: &[&str] = &[
    "characteristics",
    "copy_exception",
    "copy_of",
    "declared_defender_token",
    "equipped_legendary_attack_token_version",
    "name",
    "op",
    "opponent_scope",
    "original_attacker",
    "other_attacker_token_result",
    "player",
    "quantity",
    "tapped",
    "token_cleanup",
    "token_entry_version",
];

const ATTACKING_DESTINATIONS_ALLOWED_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "player",
    "quantity",
];

// ============================================================================
// 10. choose_myriad_token_destinations -> Operation::ChooseMyriadTokenDestinations
// ============================================================================

/// Lower a `choose_myriad_token_destinations` instruction (`fixed-myriad-trigger-v1`)
/// directly to `Operation::ChooseMyriadTokenDestinations`.

///
/// Corpus: 28 cards / 29 nodes, all with exact keys
/// `["copy_of", "copy_snapshot", "defending_player", "op", "player"]`.
/// Note: live `OPCODE_TABLE` (`instructions.rs:594-595`) already routes this opcode
/// to `super::w8_s01_keywords::lower_choose_myriad_token_destinations`.
pub(crate) fn lower_choose_myriad_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_myriad_token_destinations")?;
    if str_field(map, "op") != Some("choose_myriad_token_destinations") {
        return Err(err(
            "choose_myriad_token_destinations received unexpected `op`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "choose_myriad_token_destinations does not accept targets",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(&raw, MYRIAD_ALLOWED_KEYS, "choose_myriad_token_destinations")?;
    require_keys(
        &raw,
        MYRIAD_ALLOWED_KEYS,
        "choose_myriad_token_destinations",
    )?;
    if str_field(map, "copy_of") != Some("$source") {
        return Err(err(
            "choose_myriad_token_destinations requires `copy_of == \"$source\"`",
        ));
    }
    if str_field(map, "copy_snapshot") != Some("$context.myriad_copy_snapshot") {
        return Err(err(
            "choose_myriad_token_destinations requires `copy_snapshot == \"$context.myriad_copy_snapshot\"`",
        ));
    }
    if str_field(map, "defending_player") != Some("$context.defending_player") {
        return Err(err(
            "choose_myriad_token_destinations requires `defending_player == \"$context.defending_player\"`",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_myriad_token_destinations requires `player == \"$controller\"`",
        ));
    }
    Ok(Operation::ChooseMyriadTokenDestinations)
}

// ============================================================================
// 11. choose_fixed_attacking_token_destinations -> Operation::ChooseAttackingTokenDestinations
// ============================================================================

/// Lower a `choose_fixed_attacking_token_destinations` instruction into
/// `Operation::ChooseAttackingTokenDestinations`.
///
/// Corpus (`phase6_b3_enriched` / `phase6_b5b3d_5c_clean`):
/// - Fixed token (`name`, `characteristics`, `player`, `quantity`, `tapped`, `token_entry_version`)
/// - Optional `token_cleanup` (e.g., Mobilize `sacrifice` at `next_end_step`)
/// - Optional `opponent_scope` (`any_opponent_or_planeswalker`, `opponent_player`,
///   `opponent_player_or_planeswalker`)
/// - Optional `declared_defender_token` and `other_attacker_token_result` flags
/// - Copy variant (`copy_of == "$target.0"` + optional `copy_exception`, e.g., *Loki, the Deceiver*)
///
/// Strictly fails closed on:
/// - `equipped_legendary_attack_token_version` / `original_attacker` (e.g., *Andúril, Flame of the West*)
/// - Unrecognized `opponent_scope`, `player`, or `copy_of`
/// - Missing/mismatched `targets` (copy requires 1 target; fixed requires 0)
/// - Mixing fixed (`name`/`characteristics`) and copy (`copy_of`/`copy_exception`) fields
pub(crate) fn lower_choose_fixed_attacking_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_fixed_attacking_token_destinations")?;
    if str_field(map, "op") != Some("choose_fixed_attacking_token_destinations") {
        return Err(err(
            "choose_fixed_attacking_token_destinations received unexpected `op`",
        ));
    }
    if map.contains_key("equipped_legendary_attack_token_version")
        || map.contains_key("original_attacker")
    {
        return Err(err(
            "choose_fixed_attacking_token_destinations equipped legendary attack token variant (`equipped_legendary_attack_token_version` / `original_attacker`) is not supported",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(
        &raw,
        FIXED_ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_fixed_attacking_token_destinations",
    )?;
    require_keys(
        &raw,
        &["op", "player", "quantity", "tapped", "token_entry_version"],
        "choose_fixed_attacking_token_destinations",
    )?;
    let player = exact_str(&map["player"], "choose_fixed_attacking_token_destinations.player")?;
    if !matches!(player, "$controller" | "$context.controller") {
        return Err(err(format!(
            "choose_fixed_attacking_token_destinations has unsupported `player` {player:?}"
        )));
    }
    let tapped = exact_bool(&map["tapped"], "choose_fixed_attacking_token_destinations.tapped")?;
    let entry_ver = exact_u16(
        &map["token_entry_version"],
        "choose_fixed_attacking_token_destinations.token_entry_version",
    )?;
    if entry_ver == 0 {
        return Err(err(
            "choose_fixed_attacking_token_destinations `token_entry_version` must be >= 1",
        ));
    }
    let amount = lower_copy_quantity(&map["quantity"], ctx.schema_version)?;
    let cleanup = match map.get("token_cleanup") {
        None => None,
        Some(raw_cleanup) => Some(parse_token_cleanup(raw_cleanup)?),
    };
    let destination_scope = match map.get("opponent_scope") {
        None => AttackDestinationScope::OpponentPlayerOrPlaneswalker,
        Some(v) => parse_attack_destination_scope(v)?,
    };
    let declared_defender_token = match map.get("declared_defender_token") {
        None => false,
        Some(value) if value.as_u64() == Some(1)
            && entry_ver == 3
            && destination_scope == AttackDestinationScope::OpponentPlayer
            && ctx.current_ability.is_some_and(|ability| {
                ability.event == "combat.player_attacked" && ability.active_zone == "battlefield"
                    && ability.event_condition.as_ref() == Some(&serde_json::json!({
                        "field":"player","op":"eq","value":"$source.controller",
                    }))
                    && matches!(ability.effects.as_slice(), [only] if only.as_object() == Some(map))
                    && ["token.creation.attacking_declared_defender", "trigger.event.direct_player_attack",
                        "token.creation.fixed_attacking_definition"].iter().all(|cap| ability.has_capability(cap))
            }) => true,
        Some(v) => exact_bool(
            v,
            "choose_fixed_attacking_token_destinations.declared_defender_token",
        )?,
    };
    let other_attacker_token_result = match map.get("other_attacker_token_result") {
        None => false,
        Some(v) => exact_bool(
            v,
            "choose_fixed_attacking_token_destinations.other_attacker_token_result",
        )?,
    };

    // Older V6 packs used the same destination enum for a free assignment
    // and one assignment per opponent. Re-project the audited fixed shapes
    // with explicit multiplicity. Leave unrelated forms on the legacy path.
    let destination_scope = if player == "$controller"
        && !declared_defender_token
        && !other_attacker_token_result
        && matches!(entry_ver, 1 | 2 | 3 | 5 | 8)
    {
        match (
            entry_ver,
            map.contains_key("opponent_scope"),
            destination_scope,
            map.contains_key("copy_of"),
        ) {
            (1 | 2 | 5, false, _, false) | (8, false, _, true) => {
                AttackDestinationScope::ChooseAnyDefender
            }
            (3, true, AttackDestinationScope::OpponentPlayer, false) => {
                AttackDestinationScope::EachOpponentPlayer
            }
            (3, true, AttackDestinationScope::OpponentPlayerOrPlaneswalker, false) => {
                AttackDestinationScope::EachOpponentOrTheirPlaneswalker
            }
            _ => {
                return Err(err(
                    "inconsistent fixed attacking token entry version, source or opponent scope",
                ));
            }
        }
    } else {
        destination_scope
    };
    if matches!(
        destination_scope,
        AttackDestinationScope::OpponentPlayerOrPlaneswalker
    ) {
        return Err(err(
            "choose_fixed_attacking_token_destinations legacy scope `OpponentPlayerOrPlaneswalker` requires runtime re-projection (unsupported by attacking.rs)",
        ));
    }

    let source = if map.contains_key("copy_of") {
        if map.contains_key("name") || map.contains_key("characteristics") {
            return Err(err(
                "choose_fixed_attacking_token_destinations copy variant cannot also specify `name` or `characteristics`",
            ));
        }
        let copy_of = exact_str(
            &map["copy_of"],
            "choose_fixed_attacking_token_destinations.copy_of",
        )?;
        if copy_of != "$target.0" {
            return Err(err(format!(
                "choose_fixed_attacking_token_destinations copy variant requires `copy_of == \"$target.0\"`, got {copy_of:?}"
            )));
        }
        if targets.len() != 1 {
            return Err(err(
                "choose_fixed_attacking_token_destinations copy variant requires exactly one target",
            ));
        }
        let copy_exception = match map.get("copy_exception") {
            None => None,
            Some(v) => parse_copy_exception_v6(v)?,
        };
        AttackingTokenSource::CopyOf {
            target: 0,
            copy_exception,
        }
    } else {
        if map.contains_key("copy_exception") {
            return Err(err(
                "choose_fixed_attacking_token_destinations `copy_exception` requires `copy_of`",
            ));
        }
        if !targets.is_empty() {
            return Err(err(
                "choose_fixed_attacking_token_destinations fixed variant does not accept targets",
            ));
        }
        require_keys(
            &raw,
            &["name", "characteristics"],
            "choose_fixed_attacking_token_destinations",
        )?;
        let token = lower_attacking_fixed_token(ctx, map, derivatives)?;
        AttackingTokenSource::Fixed { token }
    };

    if map.get("declared_defender_token").and_then(Value::as_u64) == Some(1) {
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        if !declared_defender_token || player != "$controller" || !tapped
            || cleanup.is_some() || other_attacker_token_result || amount != AmountExpr::Fixed(1)
            || map.contains_key("token_cleanup") || map.contains_key("other_attacker_token_result")
        {
            return Err(err("declared defender token requires one tapped token with no extra riders"));
        }
        let AttackingTokenSource::Fixed { token } = source else {
            return Err(err("declared defender token requires its fixed token definition"));
        };
        return Ok(Operation::CreateDeclaredAttackerToken { token, attacking: true });
    }
    Ok(Operation::ChooseAttackingTokenDestinations {
        source,
        amount,
        tapped,
        cleanup,
        destination_scope,
        declared_defender_token,
        other_attacker_token_result,
    })
}

fn parse_attack_destination_scope(value: &Value) -> LoweringResult<AttackDestinationScope> {
    let dest = if let Some(s) = value.as_str() {
        s
    } else if let Some(obj) = value.as_object() {
        allow_keys(
            value,
            &["schema_version", "destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope",
        )?;
        require_keys(
            value,
            &["schema_version", "destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope",
        )?;
        let ver = exact_u16(
            &obj["schema_version"],
            "choose_fixed_attacking_token_destinations.opponent_scope.schema_version",
        )?;
        if ver != 1 {
            return Err(err(format!(
                "choose_fixed_attacking_token_destinations.opponent_scope has unsupported `schema_version` {ver}"
            )));
        }
        exact_str(
            &obj["destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope.destination",
        )?
    } else {
        return Err(err(
            "choose_fixed_attacking_token_destinations.opponent_scope must be a string or object",
        ));
    };
    match dest {
        "any_opponent_or_planeswalker" => Ok(AttackDestinationScope::AnyOpponentOrPlaneswalker),
        "opponent_player" => Ok(AttackDestinationScope::OpponentPlayer),
        "opponent_player_or_planeswalker" => {
            Ok(AttackDestinationScope::OpponentPlayerOrPlaneswalker)
        }
        other => Err(err(format!(
            "choose_fixed_attacking_token_destinations has unsupported `opponent_scope` {other:?}"
        ))),
    }
}

fn lower_attacking_fixed_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<String> {
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert(
        "controller".to_owned(),
        Value::String("$controller".to_owned()),
    );
    synth.insert("name".to_owned(), map["name"].clone());
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("characteristics".to_owned(), map["characteristics"].clone());
    let token_def = lower_fixed_token(ctx, &Value::Object(synth))?;
    Ok(register_token(derivatives, token_def))
}

// ============================================================================
// 12. choose_attacking_token_destinations -> Operation::ChooseAttackingTokenDestinations
// ============================================================================

/// The fixed keyword has no per-opponent multiplier and no printed aim.
pub(crate) fn fixed_mobilize_count(ability: &crate::lowering::input::AbilityIR) -> Option<i32> {
    use serde_json::json;
    let [effect] = ability.effects.as_slice() else { return None };
    if ability.template_id() != Some("fixed-keyword-mobilize-event-effect-v1")
        || !ability.has_capability("trigger.keyword.mobilize.fixed")
        || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.event_condition.as_ref() != Some(&json!({
            "field":"card", "op":"eq", "value":"$source.ref"
        }))
        || ability.trigger_limit.is_some() || ability.target_schema.is_some()
        || ability.cost_schema.is_some() || !ability.modes.is_empty() || !ability.handlers.is_empty()
    {
        return None;
    }
    let count = i32::try_from(effect.get("quantity")?.as_u64()?).ok()?;
    (count > 0 && effect == &json!({
        "op": "choose_attacking_token_destinations", "player": "$controller",
        "quantity": count, "name": "Warrior",
        "characteristics": {
            "colors": ["R"], "power": "1", "toughness": "1",
            "type_line": "Creature \u{2014} Warrior"
        }
    })).then_some(count)
}


/// Fixed Mobilize requires a delayed trigger for the entire arrival group.
/// Immediate end-step cleanup skips the response window and sacrifice facts.
pub(crate) fn lower_choose_attacking_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_attacking_token_destinations")?;
    if str_field(map, "op") != Some("choose_attacking_token_destinations") {
        return Err(err(
            "choose_attacking_token_destinations received unexpected `op`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "choose_attacking_token_destinations does not accept targets",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(
        &raw,
        ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_attacking_token_destinations",
    )?;
    require_keys(
        &raw,
        ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_attacking_token_destinations",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_attacking_token_destinations requires `player == \"$controller\"`",
        ));
    }
    let ability = ctx.current_ability.ok_or_else(|| err("Mobilize requires a bound attack trigger"))?;
    let count = fixed_mobilize_count(ability).ok_or_else(|| err("unsupported fixed Mobilize trigger or token"))?;
    if ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ability.effects[0].as_object() != Some(map)
    {
        return Err(err("Mobilize requires its exact authored token instruction"));
    }
    let chars = serde_json::json!({
        "colors": ["R"], "power": "1", "toughness": "1",
        "type_line": "Token Creature — Warrior", "literal_token_name_version": 1
    });
    let token_def = super::lower_fixed_creature_token_definition(ctx, chars.as_object().unwrap(), "Warrior", &chars)?;
    Ok(Operation::ChooseAttackingTokenDestinations {
        source: AttackingTokenSource::Fixed { token: register_token(derivatives, token_def) },
        amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(count),
        tapped: true,
        cleanup: Some(_np_rules_native::game::artifacts::instruction::TokenCleanup::SacrificeCreatedGroupAtEndStep),
        destination_scope: AttackDestinationScope::ChooseAnyDefender,
        declared_defender_token: false,
        other_attacker_token_result: false,
    })
}

#[cfg(test)]
mod tests {
    use _np_rules_native::game::artifacts::quantity::AmountExpr;
    use super::*;
    use _np_rules_native::game::artifacts::instruction::TokenCleanup;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
    fn attack_destination_scope_round_trip_distinguishes_free_and_each_opponent() {
        let (rec, prog) = test_record_program(
            "creature.attacks",
            "battlefield",
            vec![
                "token.creation.fixed_definition",
                "token.creation.fixed_attacking_definition",
                "token.creation.fixed_per_opponent_attacking_definition",
            ],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut effect = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$controller",
            "name": "Human Token",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 1,
            "characteristics": {
                "colors": ["W"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Human"
            }
        });
        let scope = |input: &serde_json::Value| {
            let operation = lower_choose_fixed_attacking_token_destinations(
                &ctx,
                input.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap();
            let wire = serde_json::to_vec(&operation).unwrap();
            match serde_json::from_slice::<Operation>(&wire).unwrap() {
                Operation::ChooseAttackingTokenDestinations {
                    destination_scope, ..
                } => destination_scope,
                other => panic!("expected an attack destination program, got {other:?}"),
            }
        };
        let free = scope(&effect);
        effect["token_entry_version"] = json!(3);
        effect["opponent_scope"] = json!({
            "schema_version": 1, "destination": "opponent_player_or_planeswalker"
        });
        let each = scope(&effect);
        effect["opponent_scope"]["destination"] = json!("opponent_player");
        let forced = scope(&effect);
        assert_ne!(
            free, each,
            "one freely aimed token and one token per opponent need distinct semantics"
        );
        assert_ne!(each, forced);
        assert_ne!(free, forced);
        assert_ne!(forced, AttackDestinationScope::OpponentPlayer);
        // Older packs encoded BOTH free and per-opponent rows as this
        // value. Keep the old wire value unambiguous by requiring re-export.
        assert_ne!(free, AttackDestinationScope::OpponentPlayerOrPlaneswalker);
        assert_ne!(each, AttackDestinationScope::OpponentPlayerOrPlaneswalker);
        effect.as_object_mut().unwrap().remove("opponent_scope");
        let mut derivatives = Vec::new();
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                effect.as_object().unwrap(),
                &[],
                &mut derivatives,
            )
            .is_err()
        );
        assert!(derivatives.is_empty());
    }

    #[test]
    fn choose_myriad_token_destinations_lowers_exact_corpus_shape() {
        let (rec, prog) = test_record_program(
            "creature.attacks",
            "battlefield",
            vec!["token.creation.fixed_copy"],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let valid = json!({
            "op": "choose_myriad_token_destinations",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "player": "$controller"
        });
        let op = lower_choose_myriad_token_destinations(
            &ctx,
            valid.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(op, Operation::ChooseMyriadTokenDestinations);
        assert!(derivs.is_empty());

        let mut bad_copy = valid.clone();
        bad_copy["copy_of"] = json!("$target.0");
        assert!(
            lower_choose_myriad_token_destinations(
                &ctx,
                bad_copy.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("copy_of")
        );

        let mut extra = valid;
        extra["extra"] = json!(true);
        assert!(
            lower_choose_myriad_token_destinations(
                &ctx,
                extra.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn numeric_declared_defender_marker_requires_its_direct_attack_proof() {
        let (record, mut program) = test_record_program("combat.player_attacked", "battlefield", vec![
            "token.creation.attacking_declared_defender", "trigger.event.direct_player_attack",
            "token.creation.fixed_attacking_definition", "token.creation.fixed_definition",
            "token.creation.fixed_per_opponent_attacking_definition",
        ]);
        let effect = json!({
            "op":"choose_fixed_attacking_token_destinations","player":"$controller","quantity":1,"tapped":true,
            "token_entry_version":3,"declared_defender_token":1,
            "opponent_scope":{"destination":"opponent_player","schema_version":1},
            "name":"Glimmer Token","characteristics":{"type_line":"Token Creature Enchantment — Glimmer",
                "colors":["W"],"power":"1","toughness":"1","literal_token_name_version":1}
        });
        let ability = &mut program.abilities[0];
        ability.effects = vec![effect];
        ability.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        let program_stub = crate::lowering::input::CardProgram::default();
        let check = |ability:&crate::lowering::input::AbilityIR| {
            let mut ctx = LoweringContext::new(&record,&program_stub,6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_choose_fixed_attacking_token_destinations(&ctx,ability.effects[0].as_object().unwrap(),&[],&mut vec![])
        };
        assert!(matches!(check(ability).unwrap(), Operation::CreateDeclaredAttackerToken {
            attacking: true, ..
        }));
        let mut extra_copy = ability.clone();
        extra_copy.effects[0]["quantity"] = json!(2);
        assert!(check(&extra_copy).is_err());
        ability.event_condition = None;
        assert!(check(ability).is_err());
    }

    #[test]
    fn choose_attacking_token_destinations_lowers_and_fails_closed() {
        let (rec, prog) = test_record_program(
            "creature.attacks",
            "battlefield",
            vec![
                "token.creation.fixed_definition",
                "token.creation.fixed_attacking_definition",
            ],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Najeela, the Blade-Blossom shape (fixed, tapped=true, default scope)
        let najeela = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$context.controller",
            "name": "Warrior Token",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 6,
            "characteristics": {
                "colors": ["W"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Warrior"
            }
        });
        let najeela_err = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            najeela.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect_err("najeela legacy OpponentPlayerOrPlaneswalker scope fails closed");
        assert!(najeela_err.to_string().contains("OpponentPlayerOrPlaneswalker"));
        assert!(derivs.is_empty());

        // Fixed variant with tapped=false, explicit opponent_scope, cleanup, and flags
        let mut untapped = najeela.clone();
        untapped["tapped"] = json!(false);
        untapped["opponent_scope"] = json!("opponent_player");
        untapped["declared_defender_token"] = json!(true);
        untapped["other_attacker_token_result"] = json!(true);
        untapped["token_cleanup"] = json!({
            "action": "sacrifice",
            "kind": "created_token_cleanup",
            "schema_version": 1,
            "timing": "next_end_step"
        });
        let untapped_op = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            untapped.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("untapped fixed variant should lower");
        assert!(matches!(
            untapped_op,
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { .. },
                amount: AmountExpr::Fixed(1),
                tapped: false,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::OpponentPlayer,
                declared_defender_token: true,
                other_attacker_token_result: true,
            }
        ));

        // Loki, the Deceiver copy variant
        let loki = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$controller",
            "copy_of": "$target.0",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 8,
            "token_cleanup": {
                "action": "sacrifice",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "next_end_step"
            },
            "copy_exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": ["illusion"],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            }
        });
        let loki_op = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            loki.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("loki copy variant should lower");
        match loki_op {
            Operation::ChooseAttackingTokenDestinations {
                source:
                    AttackingTokenSource::CopyOf {
                        target: 0,
                        copy_exception: Some(exc),
                    },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::ChooseAnyDefender,
                declared_defender_token: false,
                other_attacker_token_result: false,
            } => {
                assert!(exc.remove_legendary);
                assert_eq!(exc.add_subtypes, vec!["illusion".to_owned()]);
            }
            other => panic!("unexpected loki op: {other:?}"),
        }

        // Reject equipped legendary attack token variant strictly fail-closed
        let mut anduril = najeela.clone();
        anduril["equipped_legendary_attack_token_version"] = json!(1);
        anduril["original_attacker"] = json!("$context.attacker");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                anduril.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("equipped_legendary_attack_token_version")
        );

        // Reject missing characteristics when not a copy
        let mut missing_chars = najeela.clone();
        missing_chars.as_object_mut().unwrap().remove("characteristics");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                missing_chars.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Stampede Surfer object opponent_scope shape
        let mut obj_scope = najeela.clone();
        obj_scope["opponent_scope"] = json!({
            "destination": "opponent_player",
            "schema_version": 1
        });
        assert!(matches!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                obj_scope.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .expect("object opponent_scope should lower"),
            Operation::ChooseAttackingTokenDestinations {
                destination_scope: AttackDestinationScope::OpponentPlayer,
                ..
            }
        ));

        // Reject unknown opponent_scope
        let mut bad_scope = najeela.clone();
        bad_scope["opponent_scope"] = json!("unknown_scope");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                bad_scope.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("opponent_scope")
        );

        // Reject copy variant without target
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                loki.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Zurgo Stormrender (Mobilize) shape with standard Token characteristics
        let zurgo = json!({
            "op": "choose_attacking_token_destinations",
            "player": "$controller",
            "name": "Warrior",
            "quantity": 1,
            "characteristics": {
                "colors": ["R"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Warrior"
            }
        });
        let prior_count = derivs.len();
        let denied = lower_choose_attacking_token_destinations(
            &ctx, zurgo.as_object().unwrap(), &[], &mut derivs,
        ).unwrap_err();
        assert!(denied.message.contains("unsupported fixed Mobilize"));
        assert_eq!(derivs.len(), prior_count);
        assert!(
            lower_choose_attacking_token_destinations(
                &ctx,
                zurgo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("targets")
        );
    }

    #[test]
    fn fixed_mobilize_lowers_only_to_a_grouped_delayed_sacrifice() {
        use crate::lowering::instructions::lower_instruction_with_derivatives;
        let mobilize = json!({
            "op": "choose_attacking_token_destinations",
            "player": "$controller",
            "name": "Warrior",
            "quantity": 2,
            "characteristics": {
                "colors": ["R"],
                "power": "1",
                "toughness": "1",
                "type_line": "Creature \u{2014} Warrior"
            }
        });
        let (rec, mut prog) = test_record_program(
            "creature.attacks", "battlefield", vec!["trigger.keyword.mobilize.fixed"],
        );
        let ability = &mut prog.abilities[0];
        ability.provenance["template_id"] = json!("fixed-keyword-mobilize-event-effect-v1");
        ability.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        let mut derivs = Vec::new();
        for count in [1, 2, 3] {
            let mut effect = mobilize.clone();
            effect["quantity"] = json!(count);
            prog.abilities[0].effects = vec![effect.clone()];
            let ctx = LoweringContext::new(&rec, &prog, 6)
                .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let operation = lower_instruction_with_derivatives(&ctx, &effect, &[], &mut derivs).unwrap();
            let [warrior] = derivs.as_slice() else {
                panic!("fixed Mobilize must register exactly one shared Warrior derivative");
            };
            assert!(matches!(operation, Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { token }, amount: AmountExpr::Fixed(value),
                tapped: true, destination_scope: AttackDestinationScope::ChooseAnyDefender,
                cleanup: Some(TokenCleanup::SacrificeCreatedGroupAtEndStep),
                declared_defender_token: false, other_attacker_token_result: false,
            } if value == count && token == warrior.id));
            assert_eq!(warrior.name, "Warrior");
            assert_eq!(warrior.card_types, [_np_rules_native::game::artifacts::CardType::Creature]);
            assert_eq!(warrior.subtypes, ["warrior"]);
            assert_eq!(warrior.colors, [_np_rules_native::game::artifacts::ManaColor::Red]);
            assert_eq!((warrior.power, warrior.toughness), (Some(1), Some(1)));
            let expected_derivatives = derivs.clone();
            let mut wrong = effect.clone();
            wrong["player"] = json!("$opponent");
            assert!(lower_instruction_with_derivatives(&ctx, &wrong, &[], &mut derivs).is_err());
            assert_eq!(derivs, expected_derivatives);
        }
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        // The keyword capability alone must not authorize ordinary token creation.
        let forged = json!({
            "op":"create_token", "name":"Warrior", "quantity":1, "controller":"$controller",
            "characteristics": {
                "colors":["R"], "literal_token_name_version":1, "power":"1", "toughness":"1",
                "type_line":"Token Creature — Warrior"
            }
        });
        let denied = lower_fixed_token(&ctx, &forged).unwrap_err();
        assert!(denied.message.contains("lacks token.creation.fixed_definition"));
        assert_eq!(derivs.len(), 1);
    }
}
