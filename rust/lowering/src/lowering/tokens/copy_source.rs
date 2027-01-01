//! `create_token` + `copy_spec` origin-aware lowering and Wave 8L tokens_ext fail-closed dispatcher.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CopySpecOrigin, Operation};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};
use crate::lowering::tokens::extract_token_creation_options;
use crate::lowering::tokens::copy_event::{CopyEventOrigin, ParsedCopyEventInstruction, is_copy_event_spec, parse_copy_event_from_instruction};
use crate::lowering::instructions::counters_tokens::token_batch_tokens_ext::{TokensExtDisposition, TokensExtSpec, parse_tokens_ext_op};
use crate::lowering::tokens::creation::IncubateAmountSpec;
use crate::lowering::tokens::copy_overrides_copy_spec_mishra::{merge_copy_spec_cleanup, parse_extended_copy_spec};

/// Lower a V6 `create_token` instruction with `copy_spec` using origin-aware
/// target arity so `CopySpecOrigin::Source` lowers cleanly with 0 targets.
///
/// Reuses [`parse_extended_copy_spec`] and [`merge_copy_spec_cleanup`] from
/// `w9_copy_spec_mishra` and [`extract_token_creation_options`] from `tokens`
/// without duplicating validation or dropping any modifier:
/// - `CopySpecOrigin::Source`: requires `targets.is_empty()` (unblocks 31/63
///   corpus cards / 30 commander-legal in the `copy-token creation requires
///   exactly one target` cluster, e.g. *Scute Swarm*, *Jace, Cunning Castaway*,
///   *Skyclave Relic*, *Splinter Twin*, *Stormsplitter*, and 11 Eternalize cards).
/// - `CopySpecOrigin::Target` / `CopySpecOrigin::GraveyardTarget`: requires
///   `targets.len() == 1`.
///
/// Fails closed on all unrepresented corpus shapes (`schema_version: 2` embalm
/// with `creation_origin` / `remove_mana_cost`, `origin: "event_object"` such as
/// *Minion Reflector* / *Flameshadow Conjuring*, `origin: "source_attachment"`
/// such as *Endless Evil* / *Helm of the Host* / *Mechanized Production*,
/// `origin: "event_spell"` such as *Osgood, Operation Double*, extra top-level
/// keys like `occurrence_copy_recipient_version` /
/// `animate_noncreature_entrant_copy`, and non-empty `add_ability_fragments`).
pub(crate) fn lower_create_token_copy_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "copy-token `copy_spec`";
    if ctx.schema_version < 6 {
        return Err(err("copy-token creation requires schema version 6+"));
    }
    let mut normalized = map.clone();
    let (tapped, attacking, opt_cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;
    require_exact_keys(
        &normalized,
        &["op", "controller", "quantity", "copy_spec"],
        label,
    )?;
    if str_field(&normalized, "op") != Some("create_token") {
        return Err(err(format!("{label} requires `op: \"create_token\"`")));
    }
    if str_field(&normalized, "controller") != Some("$controller") {
        return Err(err("copy-token `copy_spec` requires `$controller`"));
    }
    let qty = normalized
        .get("quantity")
        .ok_or_else(|| err(format!("{label} missing required field `quantity`")))?;
    let is_paid_entry_copy_count = qty.as_str() == Some("$context.paid_entry_copy_count");
    let amount = if is_paid_entry_copy_count {
        AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount)
    } else {
        let count = qty
            .as_u64()
            .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
            .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
        AmountExpr::Fixed(count)
    };

    if let Some(raw_spec) = map.get("copy_spec") {
        if is_copy_event_spec(raw_spec) {
            let parsed = parse_copy_event_from_instruction(ctx, map)?;
            let mapped_origin = match &parsed.spec.origin {
                CopyEventOrigin::SourceEmbalm => Some(CopySpecOrigin::Source),
                CopyEventOrigin::EventObject => Some(CopySpecOrigin::EventObject),
                CopyEventOrigin::SourceAttachment(_) => Some(CopySpecOrigin::SourceAttachment),
                CopyEventOrigin::EventSpell => None,
            };
            if let Some(origin) = mapped_origin {
                if parsed.spec.exception.add_ability_fragments.is_empty()
                    && parsed.spec.exception.add_supertypes.is_empty()
                    && parsed.meta.occurrence_copy_recipient_version.is_none()
                    && parsed.meta.animate_noncreature_entrant_copy.is_none()
                    && parsed.meta.copy_membership.is_none()
                    && !parsed.meta.has_fallback_token
                {
                    let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.spec.cleanup)?;
                    let keyword_duration = parsed.spec.effective_keyword_duration();
                    let mut exc = parsed.spec.exception.base;
                    exc.remove_mana_cost = parsed.spec.exception.remove_mana_cost;
                    if is_paid_entry_copy_count && origin != CopySpecOrigin::Source {
                        return Err(err(
                            "$context.paid_entry_copy_count requires copy_spec origin `source`",
                        ));
                    }
                    return Ok(Operation::CreateTokenCopy {
                        target: 0,
                        amount,
                        recipient: None,
                        tapped,
                        attacking,
                        cleanup,
                        origin,
                        copy_exception: exc.into_option(),
                        temporary_keywords: parsed.spec.temporary_keywords,
                        keyword_duration,
                    });
                }
            }
            return Err(err(format_copy_event_missing_variant(&parsed)));
        }
    }

    let (parsed, removed_mana_cost) = parse_source_copy_spec_with_optional_remove_mana_cost(&normalized["copy_spec"])?;
    match parsed.origin {
        CopySpecOrigin::Source => {
            // Sibling instructions in the same ability may carry announced targets
            // (e.g. Giant Space Amoeba); CopySpecOrigin::Source ignores target slots
            // (see instruction.rs and target_plan.rs).
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            if targets.len() != 1 {
                return Err(err("copy-token creation requires exactly one target"));
            }
        }
        CopySpecOrigin::EventObject | CopySpecOrigin::SourceAttachment => {
            // EventObject and SourceAttachment resolve from trigger_context / source
            // attachment at runtime and ignore target slots.
        }
    }
    let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.cleanup)?;
    let keyword_duration = parsed.effective_keyword_duration();
    let copy_exception = if removed_mana_cost {
        let mut exc = parsed.copy_exception.unwrap_or_default();
        exc.remove_mana_cost = true;
        exc.into_option()
    } else {
        parsed.copy_exception
    };
    if is_paid_entry_copy_count && parsed.origin != CopySpecOrigin::Source {
        return Err(err(
            "$context.paid_entry_copy_count requires copy_spec origin `source`",
        ));
    }
    Ok(Operation::CreateTokenCopy {
        target: 0,
        amount,
        recipient: None,
        tapped,
        attacking,
        cleanup,
        origin: parsed.origin,
        copy_exception,
        temporary_keywords: parsed.temporary_keywords,
        keyword_duration,
    })
}

/// Delegates to `parse_extended_copy_spec`, accepting `origin: "source"` with
/// `exception.schema_version == 2` and `exception.remove_mana_cost == true`
/// (e.g. Eternalize cards) by normalizing that flag before validation.
fn parse_source_copy_spec_with_optional_remove_mana_cost(
    raw: &Value,
) -> LoweringResult<(crate::lowering::tokens::copy_overrides_copy_spec_mishra::ParsedCopySpec, bool)> {
    let is_source_sv2_remove_mana_cost = raw.as_object().is_some_and(|spec| {
        spec.get("origin").and_then(Value::as_str) == Some("source")
            && spec.get("exception").and_then(Value::as_object).is_some_and(|exc| {
                exc.get("schema_version").and_then(Value::as_u64) == Some(2)
                    && exc.get("remove_mana_cost") == Some(&Value::Bool(true))
            })
    });
    if !is_source_sv2_remove_mana_cost {
        return Ok((parse_extended_copy_spec(raw)?, false));
    }
    let mut base_spec = raw.clone();
    if let Some(exc) = base_spec
        .as_object_mut()
        .and_then(|spec| spec.get_mut("exception"))
        .and_then(Value::as_object_mut)
    {
        exc.insert("schema_version".to_string(), Value::from(1u64));
        exc.insert("remove_mana_cost".to_string(), Value::Bool(false));
    }
    Ok((parse_extended_copy_spec(&base_spec)?, true))
}

fn format_copy_event_missing_variant(parsed: &ParsedCopyEventInstruction) -> String {
    let mut missing: Vec<&'static str> = Vec::new();
    let origin_label = match &parsed.spec.origin {
        CopyEventOrigin::EventObject => "event_object",
        CopyEventOrigin::SourceAttachment(_) => "source_attachment",
        CopyEventOrigin::EventSpell => {
            missing.push("CopySpecOrigin::EventSpell");
            "event_spell"
        }
        CopyEventOrigin::SourceEmbalm => {
            missing.push("CopyCreationOrigin::Embalm");
            "source_embalm"
        }
    };
    if !parsed.spec.exception.add_ability_fragments.is_empty() {
        missing.push("TokenCopyException::add_ability_fragments");
    }
    if !parsed.spec.exception.add_supertypes.is_empty() {
        missing.push("TokenCopyException::add_supertypes");
    }
    if parsed.meta.occurrence_copy_recipient_version.is_some() {
        missing.push("CreateTokenCopy.occurrence_copy_recipient_version");
    }
    if parsed.meta.animate_noncreature_entrant_copy.is_some() {
        missing.push("CreateTokenCopy.animate_noncreature_entrant_copy");
    }
    if parsed.meta.copy_membership.is_some() {
        missing.push("CreateTokenCopy.copy_membership");
    }
    if parsed.meta.has_fallback_token {
        missing.push("CreateTokenCopy.fallback_if_no_copy_created");
    }
    format!(
        "copy-token `copy_spec` ({origin_label}) missing artifact variant(s): {}",
        missing.join(", ")
    )
}

/// Strictly validates Wave 8E extended token-creation and batch-copy opcodes
/// (`create_token_then_counters`, `create_role_token`, `incubate`,
/// `earthbend_land`, `create_token_batch.copy_batch`) under schema version 6+
/// and fails closed with the exact missing `artifacts/` variant diagnostic.
///
/// None of these 5 opcodes has a lossless representation on existing
/// `Operation::*` variants.
#[allow(dead_code)]
pub(crate) fn lower_tokens_ext_fail_closed(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let label = "tokens_ext";
    require_v6(ctx, label)?;
    let parsed = parse_tokens_ext_op(&Value::Object(map.clone()), ctx.schema_version)?;
    match &parsed {
        TokensExtSpec::Incubate(spec) => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "{label} untargeted opcode expects 0 target requirements, got {}",
                    targets.len()
                )));
            }
            if let IncubateAmountSpec::Fixed { value } = spec.amount {
                let amount_i32 = i32::try_from(value)
                    .map_err(|_| err("incubate fixed amount exceeds i32::MAX"))?;
                if amount_i32 <= 0 {
                    return Err(err("incubate amount must be positive"));
                }
                let op = Operation::Incubate {
                    amount: AmountExpr::Fixed(amount_i32),
                    repetitions: spec.repetitions,
                };
                op.validate().map_err(|e| err(e.detail))?;
                return Ok(op);
            }
        }
        TokensExtSpec::CreateTokenThenCounters(_) | TokensExtSpec::CopyBatch(_) => {
            if !targets.is_empty() {
                return Err(err(format!(
                    "{label} untargeted opcode expects 0 target requirements, got {}",
                    targets.len()
                )));
            }
        }
        TokensExtSpec::CreateRoleToken(_) | TokensExtSpec::EarthbendLand(_) => {}
    }
    let diagnostic = match parsed.disposition() {
        TokensExtDisposition::NeedsCreateTokenThenCountersOp => {
            "create_token_then_counters missing artifact variant: Operation::CreateTokenThenCounters"
        }
        TokensExtDisposition::NeedsCreateRoleTokenOpAndSba => {
            "create_role_token missing artifact variant: Operation::CreateRoleToken + CR 303.4j Role uniqueness SBA"
        }
        TokensExtDisposition::NeedsIncubateOpAndDfcToken => {
            "incubate missing artifact variant: Operation::Incubate + double-faced Incubator TokenDefinition"
        }
        TokensExtDisposition::NeedsEarthbendOp => {
            "earthbend_land missing artifact variant: Operation::Earthbend (CR 701.66)"
        }
        TokensExtDisposition::NeedsCreateTokenBatchCopyOp => {
            "create_token_batch.copy_batch missing artifact variant: Operation::CreateTokenBatchCopy"
        }
    };
    Err(err(diagnostic))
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
            oracle_id: "card-w7-tok-tr".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: type_line.clone(),
            mana_cost: Some("{2}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let face = FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line,
            mana_cost: Some("{2}{U}".to_string()),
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
            oracle_id: "card-w7-tok-tr".to_string(),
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
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data("resolve", "stack", vec![effect.clone()]);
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
    fn create_token_copy_spec_source_lowers_untargeted_and_preserves_modifiers() {
        use _np_rules_native::game::artifacts::instruction::TokenCleanup;
        use _np_rules_native::game::artifacts::{Keyword, ManaColor};

        // 1. Plain source self-copy (e.g. Scute Swarm)
        let scute = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_ability_fragments": [],
                        "add_card_types": [],
                        "add_keywords": [],
                        "add_subtypes": [],
                        "colors": null,
                        "creature_subtypes": null,
                        "power": null,
                        "toughness": null,
                        "remove_legendary": false
                    }
                }
            }),
            &[],
        )
        .expect("Scute Swarm source self-copy should lower with 0 targets");
        assert_eq!(
            scute,
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: CopySpecOrigin::Source,
                copy_exception: None,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            }
        );

        // 2. Source self-copy with qty=2 + tapped (Skyclave Relic)
        let relic = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 2,
                "tapped": true,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[],
        )
        .expect("Skyclave Relic tapped 2-copy should lower");
        assert!(matches!(
            relic,
            Operation::CreateTokenCopy {
                amount: AmountExpr::Fixed(2),
                tapped: true,
                origin: CopySpecOrigin::Source,
                ..
            }
        ));

        // 3. Source self-copy with cleanup + keyword (Splinter Twin)
        let twin = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "exile_next_end_step",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_keywords": ["Haste"]
                    }
                }
            }),
            &[],
        )
        .expect("Splinter Twin source copy should preserve cleanup and haste");
        match twin {
            Operation::CreateTokenCopy {
                cleanup,
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                assert_eq!(cleanup, Some(TokenCleanup::ExileAtEndStep));
                assert_eq!(
                    copy_exception.expect("exception preserved").add_keywords,
                    vec![Keyword::Haste]
                );
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // 4. Eternalize sv=1 source self-copy (e.g. Adorned Pouncer)
        let eternalize = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 1,
                        "add_subtypes": ["zombie"],
                        "colors": ["B"],
                        "power": 4,
                        "toughness": 4
                    }
                }
            }),
            &[],
        )
        .expect("Eternalize sv=1 source copy should lower");
        match eternalize {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("eternalize exception preserved");
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(exc.set_colors, Some(vec![ManaColor::Black]));
                assert_eq!(exc.power, Some(4));
                assert_eq!(exc.toughness, Some(4));
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // 5. Target and GraveyardTarget still require exactly 1 target
        let target_op = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "graveyard_target",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[TargetRequirement::Creature],
        )
        .expect("graveyard_target copy_spec should lower with 1 target");
        assert!(matches!(
            target_op,
            Operation::CreateTokenCopy {
                target: 0,
                origin: CopySpecOrigin::GraveyardTarget,
                ..
            }
        ));
    }

    #[test]
    fn create_token_copy_spec_fails_closed_on_arity_and_unmodeled_shapes() {
        // Source ignores sibling targets (e.g. Giant Space Amoeba)
        let source_with_target = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1 }
                }
            }),
            &[TargetRequirement::Creature],
        )
        .expect("source copy_spec should ignore sibling targets");
        assert!(matches!(
            source_with_target,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::Source,
                ..
            }
        ));

        // Target with 0 targets or 2 targets must fail closed
        for targs in [
            vec![],
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
        ] {
            assert!(
                run_handler(
                    lower_create_token_copy_spec,
                    6,
                    json!({
                        "op": "create_token",
                        "controller": "$controller",
                        "quantity": 1,
                        "copy_spec": {
                            "schema_version": 1,
                            "origin": "target",
                            "cleanup": "none",
                            "keyword_duration": "zone_object",
                            "temporary_keywords": [],
                            "exception": { "schema_version": 1 }
                        }
                    }),
                    &targs,
                )
                .is_err()
            );
        }

        // Embalm sv=2 (remove_mana_cost + creation_origin) now lowers with remove_mana_cost: true
        let embalm = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 2,
                    "creation_origin": "embalm",
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["W"],
                        "remove_mana_cost": true
                    }
                }
            }),
            &[],
        )
        .expect("source embalm sv=2 should lower with remove_mana_cost: true");
        match embalm {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("embalm exception preserved");
                assert!(exc.remove_mana_cost);
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(
                    exc.set_colors,
                    Some(vec![_np_rules_native::game::artifacts::ManaColor::White])
                );
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Eternalize sv=2 (origin: "source", exception.schema_version: 2, remove_mana_cost: true) lowers
        let eternalize_sv2 = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 1,
                    "origin": "source",
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["B"],
                        "power": 4,
                        "toughness": 4,
                        "remove_mana_cost": true
                    }
                }
            }),
            &[],
        )
        .expect("eternalize sv=2 should lower with remove_mana_cost: true");
        match eternalize_sv2 {
            Operation::CreateTokenCopy {
                origin,
                copy_exception,
                ..
            } => {
                assert_eq!(origin, CopySpecOrigin::Source);
                let exc = copy_exception.expect("eternalize exception preserved");
                assert!(exc.remove_mana_cost);
                assert_eq!(exc.add_subtypes, vec!["zombie".to_string()]);
                assert_eq!(
                    exc.set_colors,
                    Some(vec![_np_rules_native::game::artifacts::ManaColor::Black])
                );
                assert_eq!(exc.power, Some(4));
                assert_eq!(exc.toughness, Some(4));
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // event_object (Minion Reflector / Flameshadow Conjuring) must fail closed
        assert!(
            run_handler(
                lower_create_token_copy_spec,
                6,
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "quantity": 1,
                    "copy_spec": {
                        "schema_version": 1,
                        "origin": "event_object",
                        "cleanup": "none",
                        "keyword_duration": "zone_object",
                        "temporary_keywords": [],
                        "exception": {
                            "schema_version": 1,
                            "add_keywords": ["Haste"],
                            "add_ability_fragments": [{ "kind": "granted_triggered", "value": {} }]
                        }
                    }
                }),
                &[],
            )
            .is_err()
        );

        // source_attachment sv=3 (Endless Evil) now lowers to CopySpecOrigin::SourceAttachment
        let src_att = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "schema_version": 3,
                    "origin": "source_attachment",
                    "attachment_kind": "enchanted",
                    "attachment_reference": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 2
                    },
                    "cleanup": "none",
                    "keyword_duration": "zone_object",
                    "temporary_keywords": [],
                    "exception": { "schema_version": 1, "power": 1, "toughness": 1 }
                }
            }),
            &[],
        )
        .expect("plain source_attachment sv=3 should lower to CopySpecOrigin::SourceAttachment");
        assert!(matches!(
            src_att,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::SourceAttachment,
                copy_exception: Some(ref exc),
                ..
            } if exc.power == Some(1) && exc.toughness == Some(1)
        ));

        // Extra top-level modifier (Bramble Sovereign / Ultron) must fail closed
        assert!(
            run_handler(
                lower_create_token_copy_spec,
                6,
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "quantity": 1,
                    "occurrence_copy_recipient_version": 1,
                    "copy_spec": {
                        "schema_version": 1,
                        "origin": "source",
                        "cleanup": "none",
                        "keyword_duration": "zone_object",
                        "temporary_keywords": [],
                        "exception": { "schema_version": 1 }
                    }
                }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn wave8l_copy_event_and_tokens_ext_fail_closed_with_exact_diagnostics() {
        // event_object (Miirym) now lowers to CopySpecOrigin::EventObject
        let ev_obj = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "remove_legendary": true },
                    "keyword_duration": "zone_object",
                    "origin": "event_object",
                    "schema_version": 1,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("plain event_object should lower to CopySpecOrigin::EventObject");
        assert!(matches!(
            ev_obj,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::EventObject,
                copy_exception: Some(ref exc),
                ..
            } if exc.remove_legendary
        ));

        // event_spell (Osgood) -> CopySpecOrigin::EventSpell
        let ev_spell = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "remove_legendary": true },
                    "keyword_duration": "zone_object",
                    "origin": "event_spell",
                    "schema_version": 4,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .unwrap_err();
        assert!(ev_spell.to_string().contains("CopySpecOrigin::EventSpell"));

        // source_attachment (Endless Evil) now lowers to CopySpecOrigin::SourceAttachment
        let src_att = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "attachment_kind": "enchanted",
                    "attachment_reference": {
                        "kind": "source_attachment",
                        "relation": "enchanted_object",
                        "required_card_type": "creature",
                        "schema_version": 2
                    },
                    "cleanup": "none",
                    "exception": { "schema_version": 1, "power": 1, "toughness": 1 },
                    "keyword_duration": "zone_object",
                    "origin": "source_attachment",
                    "schema_version": 3,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("plain source_attachment should lower to CopySpecOrigin::SourceAttachment");
        assert!(matches!(
            src_att,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::SourceAttachment,
                copy_exception: Some(ref exc),
                ..
            } if exc.power == Some(1) && exc.toughness == Some(1)
        ));

        // source embalm sv=2 now lowers with TokenCopyException::remove_mana_cost
        let embalm = run_handler(
            lower_create_token_copy_spec,
            6,
            json!({
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": {
                    "cleanup": "none",
                    "creation_origin": "embalm",
                    "exception": {
                        "schema_version": 2,
                        "add_subtypes": ["zombie"],
                        "colors": ["W"],
                        "remove_mana_cost": true
                    },
                    "keyword_duration": "zone_object",
                    "origin": "source",
                    "schema_version": 2,
                    "temporary_keywords": []
                }
            }),
            &[],
        )
        .expect("source embalm sv=2 should lower with remove_mana_cost: true");
        assert!(matches!(
            embalm,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::Source,
                copy_exception: Some(ref exc),
                ..
            } if exc.remove_mana_cost
        ));

        // tokens_ext: v5 rejected, untargeted arity enforced, all 5 opcodes emit exact variant error
        let incubate_json = json!({
            "op": "incubate",
            "amount": 2,
            "controller": "$controller",
            "repetitions": 1,
            "schema_version": 1,
            "source": "$source"
        });
        assert!(run_handler(lower_tokens_ext_fail_closed, 5, incubate_json.clone(), &[]).is_err());
        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                incubate_json.clone(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        assert_eq!(
            run_handler(lower_tokens_ext_fail_closed, 6, incubate_json, &[]).unwrap(),
            Operation::Incubate {
                amount: AmountExpr::Fixed(2),
                repetitions: 1,
            }
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_token_then_counters",
                    "schema_version": 1,
                    "controller": "$controller",
                    "source": "$source",
                    "token_mechanics": ["cr-111-tokens"],
                    "amount": 3,
                    "token": {
                        "op": "create_token",
                        "controller": "$controller",
                        "name": "Fractal Token",
                        "quantity": 1,
                        "characteristics": {
                            "type_line": "Token Creature — Fractal",
                            "colors": ["U", "G"],
                            "power": "0",
                            "toughness": "0",
                            "literal_token_name_version": 1
                        }
                    }
                }),
                &[],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateTokenThenCounters")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_role_token",
                    "name": "Wicked",
                    "controller": "$controller",
                    "aura_target_ref": "$target.0",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Enchantment — Aura Role",
                        "colors": [],
                        "ability_fragments": [
                            {
                                "kind": "enchant",
                                "value": { "controller_relation": "any", "object_kind": "creature", "schema_version": 1 }
                            },
                            {
                                "kind": "static_component",
                                "value": { "schema_version": 1, "semantic_key": "k:static:role:1" }
                            },
                            {
                                "kind": "granted_triggered",
                                "value": {
                                    "ability_id": "trigger:front:n1:granted:token:2",
                                    "event": "permanent.graveyard.self",
                                    "label": "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
                                    "schema_version": 1,
                                    "semantic_key": "k:trigger:role:2"
                                }
                            }
                        ]
                    }
                }),
                &[TargetRequirement::Creature],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateRoleToken")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({ "op": "earthbend_land", "target": "$target.0", "amount": 2 }),
                &[TargetRequirement::Creature],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::Earthbend")
        );

        assert!(
            run_handler(
                lower_tokens_ext_fail_closed,
                6,
                json!({
                    "op": "create_token_batch",
                    "controller": "$controller",
                    "copy_batch": { "kind": "controller_tokens", "schema_version": 1 }
                }),
                &[],
            )
            .unwrap_err()
            .to_string()
            .contains("Operation::CreateTokenBatchCopy")
        );
    }
}
