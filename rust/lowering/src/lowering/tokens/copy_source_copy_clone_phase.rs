//! Copy-source and copy-until-end-of-turn lowering helpers extracted verbatim
//! from `w9_copy_clone_phase`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, TemporaryCopyScope};
use _np_rules_native::game::layers::Duration;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};
use crate::lowering::tokens::copy_overrides_exact_copy_phase_ops::{
    has_copy_until_end_of_turn_family_key, lower_copy_until_end_of_turn,
};

// ============================================================================
// 5. Fail-closed gap handlers (no canonical Operation::* variant)
// ============================================================================

/// Lower `copy_until_end_of_turn` payloads into [`Operation::CopyUntilEndOfTurn`].
///
/// Dispatches recognized corpus family keysets to
/// [`lower_copy_until_end_of_turn`] (which lowers admitted EOT families and
/// fails closed on non-EOT or unsupported override shapes), and otherwise
/// delegates to [`parse_copy_until_end_of_turn_v6`].
///
/// Fails closed on schema < 6, non-canonical `op` values (including raw
/// `become_copy`), unsupported durations, unknown/malformed fields, invalid
/// scopes, or out-of-bounds target slots.
pub(crate) fn lower_become_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if has_copy_until_end_of_turn_family_key(map) {
        return lower_copy_until_end_of_turn(ctx, map, targets, derivatives);
    }
    parse_copy_until_end_of_turn_v6(ctx, map, targets)
}

/// Fail-closed handler for `copy_spell` (0 exact corpus rows; corpus uses
/// `copy_stack_item` [168], `izzet_guildmage_copy_instant_or_sorcery` [4]).
pub(crate) fn lower_copy_spell(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `copy_spell` is not supported; use `copy_stack_item` for Operation::CopyStackItem",
    ))
}

/// Fail-closed handler for `copy_ability` (0 exact corpus rows; corpus uses
/// `copy_stack_item` [168], `schedule_next_loyalty_ability_copy` [2]).
pub(crate) fn lower_copy_ability(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "opcode `copy_ability` is not supported; use `copy_stack_item` for Operation::CopyStackItem",
    ))
}

// ============================================================================
// 6. Staged standalone parser: copy_until_end_of_turn (v6)
// ============================================================================

/// Strictly parses a closed `copy_until_end_of_turn` v6 payload into
/// [`Operation::CopyUntilEndOfTurn`].
///
/// Used by [`lower_become_copy`] to lower schema v6 payloads while failing
/// closed on pre-v6 schemas, unsupported durations, unknown/malformed fields,
/// invalid scopes, or out-of-bounds target slots.
pub(crate) fn parse_copy_until_end_of_turn_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_v6(ctx, "copy_until_end_of_turn")?;

    if str_field(map, "op") != Some("copy_until_end_of_turn") {
        return Err(err(
            "copy_until_end_of_turn requires `op: \"copy_until_end_of_turn\"`",
        ));
    }

    let duration = if map.contains_key("duration") {
        require_exact_keys(
            map,
            &["op", "scope", "duration"],
            "copy_until_end_of_turn",
        )?;
        match str_field(map, "duration") {
            Some("until_end_of_turn") => Duration::UntilEndOfTurn,
            other => {
                return Err(err(format!(
                    "copy_until_end_of_turn has unsupported duration `{}` (expected `until_end_of_turn`)",
                    other.unwrap_or("<non-string>")
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "scope"], "copy_until_end_of_turn")?;
        Duration::UntilEndOfTurn
    };

    let raw_scope = map
        .get("scope")
        .ok_or_else(|| err("copy_until_end_of_turn requires a `scope` object"))?;
    if !raw_scope.is_object() {
        return Err(err("copy_until_end_of_turn `scope` must be a JSON object"));
    }
    let scope: TemporaryCopyScope = serde_json::from_value(raw_scope.clone()).map_err(|e| {
        err(format!(
            "copy_until_end_of_turn has invalid `scope`: {e}"
        ))
    })?;
    scope.validate().map_err(|e| err(e.to_string()))?;

    for slot in scope.target_slots() {
        if slot >= targets.len() {
            return Err(err(format!(
                "copy_until_end_of_turn target slot {slot} out of bounds for {} target(s)",
                targets.len()
            )));
        }
    }

    let op = Operation::CopyUntilEndOfTurn { scope, duration };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::permanent_state::phasing_copy_clone_phase::{
        lower_blink, lower_phase_in, lower_phase_out,
    };
    use crate::lowering::instructions::permanent_state::untap_copy_clone_phase::{
        lower_does_not_untap, lower_prohibit_untap,
    };
    use crate::lowering::transform_layouts::transform_copy_clone_phase::lower_flip;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("expected JSON object")
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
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
            capability_dependencies: capabilities.into_iter().map(str::to_string).collect(),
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

    #[test]
    fn missing_variant_opcodes_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let empty = Map::new();
        let mut derivs = Vec::new();

        for handler in [
            lower_become_copy
                as fn(
                    &LoweringContext<'_>,
                    &Map<String, Value>,
                    &[TargetRequirement],
                    &mut Vec<TokenDefinition>,
                ) -> LoweringResult<Operation>,
            lower_copy_spell,
            lower_copy_ability,
            lower_phase_out,
            lower_phase_in,
            lower_blink,
            lower_flip,
            lower_prohibit_untap,
            lower_does_not_untap,
        ] {
            assert!(handler(&ctx, &empty, &[], &mut derivs).is_err());
        }
    }

    #[test]
    fn parse_copy_until_end_of_turn_v6_accepts_closed_scopes_and_rejects_invalid() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];

        let mirrorweave = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "all_other_creatures", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&mirrorweave), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::AllOtherCreatures { model: 0 },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let mycosynth = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_target", "model": 0 },
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&mycosynth), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let dimir = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_graveyard_target", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            parse_copy_until_end_of_turn_v6(&ctx, as_map(&dimir), &targets).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromGraveyardTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        // Schema < 6 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(parse_copy_until_end_of_turn_v6(&ctx_v5, as_map(&mirrorweave), &targets).is_err());

        // Out-of-bounds target slot rejected.
        assert!(parse_copy_until_end_of_turn_v6(&ctx, as_map(&mirrorweave), &[]).is_err());

        // Invalid duration, unknown fields, and non-object scope rejected.
        for bad in [
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "duration": "indefinite",
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "extra": true,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0, "unknown": 1 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": "all_other_creatures",
            }),
        ] {
            assert!(
                parse_copy_until_end_of_turn_v6(&ctx, as_map(&bad), &targets).is_err(),
                "expected error for {bad}"
            );
        }
    }

    #[test]
    fn lower_become_copy_delegates_to_copy_until_end_of_turn_v6() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        let valid_explicit = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "all_other_creatures", "model": 0 },
            "duration": "until_end_of_turn",
        });
        assert_eq!(
            lower_become_copy(&ctx, as_map(&valid_explicit), &targets, &mut derivs).unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::AllOtherCreatures { model: 0 },
                duration: Duration::UntilEndOfTurn,
            }
        );

        let valid_default_duration = json!({
            "op": "copy_until_end_of_turn",
            "scope": { "kind": "source_from_target", "model": 0 },
        });
        assert_eq!(
            lower_become_copy(&ctx, as_map(&valid_default_duration), &targets, &mut derivs)
                .unwrap(),
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            }
        );

        // Pre-v6 schema rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_become_copy(&ctx_v5, as_map(&valid_explicit), &targets, &mut derivs).is_err()
        );

        // Out-of-bounds target slot rejected.
        assert!(lower_become_copy(&ctx, as_map(&valid_explicit), &[], &mut derivs).is_err());

        // Wrong op and malformed shapes fail closed.
        for bad in [
            json!({}),
            json!({
                "op": "become_copy",
                "scope": { "kind": "all_other_creatures", "model": 0 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "duration": "permanent",
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "all_other_creatures", "model": 0 },
                "unexpected": 1,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": { "kind": "invalid_scope", "model": 0 },
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "scope": 42,
            }),
        ] {
            assert!(
                lower_become_copy(&ctx, as_map(&bad), &targets, &mut derivs).is_err(),
                "expected fail-closed error for {bad}"
            );
        }
    }

    #[test]
    fn lower_become_copy_dispatches_eot_corpus_families_and_keeps_permanent_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], json!({}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        let mut derivs = Vec::new();

        for (payload, expected_scope) in [
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "scope": "other_controlled_creatures_nonlegendary",
                    "target": "$target.0",
                    "temporary_creature_copy_set_version": 1,
                }),
                TemporaryCopyScope::OtherControlledCreaturesNonlegendary { model: 0 },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "scope": "all_other_creatures_nonlegendary",
                    "target": "$target.0",
                    "temporary_creature_copy_set_version": 2,
                }),
                TemporaryCopyScope::AllOtherCreaturesNonlegendary { model: 0 },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "scope": "other_controlled_artifacts",
                    "target": "$target.0",
                    "temporary_creature_copy_set_version": 3,
                }),
                TemporaryCopyScope::OtherControlledArtifacts { model: 0 },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "target": "$target.0",
                    "temporary_self_copy_version": 1,
                }),
                TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "model": "$target.1",
                    "recipient": "$target.0",
                    "controlled_artifact_copy_version": 2,
                }),
                TemporaryCopyScope::TargetFromTarget {
                    receiver: 0,
                    model: 1,
                },
            ),
            (
                json!({
                    "op": "copy_until_end_of_turn",
                    "source": "$source.zone_object",
                    "target": "$target.0",
                    "temp_self_copy_exception_version": 1,
                    "copy_exception": {
                        "schema_version": 1,
                        "add_ability_fragments": [],
                        "add_card_types": [],
                        "add_keywords": [],
                        "add_subtypes": [],
                        "colors": null,
                        "creature_subtypes": null,
                        "power": null,
                        "remove_legendary": false,
                        "toughness": null,
                    },
                }),
                TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
            ),
        ] {
            assert_eq!(
                lower_become_copy(&ctx, as_map(&payload), &targets, &mut derivs).unwrap(),
                Operation::CopyUntilEndOfTurn {
                    scope: expected_scope,
                    duration: Duration::UntilEndOfTurn,
                }
            );
        }

        // Permanent / exile-model families remain fail-closed.
        for unsupported in [
            json!({
                "op": "copy_until_end_of_turn",
                "model": "$target.1",
                "recipient": "$target.0",
                "persistent_public_copy_version": 1,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "graveyard_exile_copy_version": 1,
            }),
            json!({
                "op": "copy_until_end_of_turn",
                "source": "$source.zone_object",
                "target": "$target.0",
                "name": "Example",
                "first_main_named_copy_version": 1,
            }),
        ] {
            let msg = lower_become_copy(&ctx, as_map(&unsupported), &targets, &mut derivs)
                .unwrap_err()
                .message;
            assert!(
                msg.contains("missing artifact variant"),
                "expected fail-closed missing artifact variant for {unsupported}, got {msg}"
            );
        }

        // Non-canonical `op` rejected even when a corpus family key is present.
        let wrong_op = json!({
            "op": "become_copy",
            "source": "$source.zone_object",
            "target": "$target.0",
            "temporary_self_copy_version": 1,
        });
        assert!(lower_become_copy(&ctx, as_map(&wrong_op), &targets, &mut derivs).is_err());
    }
}
