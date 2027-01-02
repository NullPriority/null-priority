//! Extended batch-copy, sequential-investigate, and unified `tokens_ext` dispatcher
//! split verbatim from `w8_inst_tokens_ext.rs`:
//! - `create_token_batch.copy_batch`
//! - `investigate_sequential`
//! - `TokensExtSpec`, `TokensExtDisposition`, `parse_tokens_ext_op`, `validate_tokens_ext_spec`

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use np_lowering_input::context::{
    LoweringError, LoweringResult, exact_nonempty_str, exact_str, exact_u16, has_exact_keys,
    require_version_one,
};
use np_lower_tokens::tokens::creation::{
    CAST_X_AMOUNT_KEYS, EarthbendLandSpec, IncubateSpec, PublicQueryAmountSpec, RoleTokenSpec,
    SCALAR_AMOUNT_KEYS, TokenThenCountersSpec, optional_nonempty_str, parse_create_role_token,
    parse_create_token_then_counters, parse_earthbend_land, parse_incubate,
    parse_positive_i32_field, require_exact_str, require_v6, validate_create_role_token,
    validate_create_token_then_counters, validate_earthbend_land, validate_incubate,
    validate_public_query_object,
};

// ============================================================================
// Exact key sets & closed vocabularies (mined from corpus_enriched_jsonl)
// ============================================================================

const INVESTIGATE_SEQUENTIAL_KEYS: &[&str] = &["controller", "count", "op", "schema_version"];
const OPPONENTS_LARGER_HANDS_KEYS: &[&str] = &["kind", "schema_version"];
const COPY_BATCH_OUTER_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const COPY_BATCH_INNER_KEYS: &[&str] = &["kind", "schema_version"];
const COPY_BATCH_PREDICATE_KEYS: &[&str] = &["kind", "predicate", "schema_version"];
const CHOSEN_CREATURE_TYPE_PREDICATE: &str = "source_chosen_creature_type";

// ============================================================================
// Unified spec & disposition types
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub(crate) enum TokensExtSpec {
    CreateTokenThenCounters(TokenThenCountersSpec),
    CreateRoleToken(RoleTokenSpec),
    Incubate(IncubateSpec),
    EarthbendLand(EarthbendLandSpec),
    CopyBatch(CopyBatchSpec),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TokensExtDisposition {
    NeedsCreateTokenThenCountersOp,
    NeedsCreateRoleTokenOpAndSba,
    NeedsIncubateOpAndDfcToken,
    NeedsEarthbendOp,
    NeedsCreateTokenBatchCopyOp,
}

impl TokensExtSpec {
    pub(crate) const fn disposition(&self) -> TokensExtDisposition {
        match self {
            Self::CreateTokenThenCounters(_) => {
                TokensExtDisposition::NeedsCreateTokenThenCountersOp
            }
            Self::CreateRoleToken(_) => TokensExtDisposition::NeedsCreateRoleTokenOpAndSba,
            Self::Incubate(_) => TokensExtDisposition::NeedsIncubateOpAndDfcToken,
            Self::EarthbendLand(_) => TokensExtDisposition::NeedsEarthbendOp,
            Self::CopyBatch(_) => TokensExtDisposition::NeedsCreateTokenBatchCopyOp,
        }
    }
}

// ============================================================================
// 5. `copy_batch` (15 corpus occ / 13 CL; wave7: 11 CL / 10 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CopyBatchKind {
    ControllerTokens,
    TargetPlayerCreatures,
    ControllerNontokenCreatures,
    ControllerArtifactCreatures,
    AnnouncedOpponentCreatures,
    AnnouncedHastyCopies,
    ControllerEnteredChosenTokens,
    ControllerEnteredTokens,
    ControllerCreatureTokens,
    OpposingEnteredTokensTapped,
    AnnouncedPermanentMulticopies,
    BoundedOpposingCopies,
    OpposingPermanentPair,
}

impl CopyBatchKind {
    pub(crate) fn parse_with_version(kind: &str, schema_version: u16) -> Option<Self> {
        match (kind, schema_version) {
            ("controller_tokens", 1) => Some(Self::ControllerTokens),
            ("target_player_creatures", 1) => Some(Self::TargetPlayerCreatures),
            ("controller_nontoken_creatures", 1) => Some(Self::ControllerNontokenCreatures),
            ("controller_artifact_creatures", 1) => Some(Self::ControllerArtifactCreatures),
            ("announced_opponent_creatures", 2) => Some(Self::AnnouncedOpponentCreatures),
            ("announced_hasty_copies", 3) => Some(Self::AnnouncedHastyCopies),
            ("controller_entered_chosen_tokens", 4) => Some(Self::ControllerEnteredChosenTokens),
            ("controller_entered_tokens", 5) => Some(Self::ControllerEnteredTokens),
            ("controller_creature_tokens", 6) => Some(Self::ControllerCreatureTokens),
            ("opposing_entered_tokens_tapped", 7) => Some(Self::OpposingEnteredTokensTapped),
            ("announced_permanent_multicopies", 8) => Some(Self::AnnouncedPermanentMulticopies),
            ("bounded_opposing_copies", 9) => Some(Self::BoundedOpposingCopies),
            ("opposing_permanent_pair", 10) => Some(Self::OpposingPermanentPair),
            _ => None,
        }
    }

    pub(crate) const fn expected_schema_version(self) -> u16 {
        match self {
            Self::ControllerTokens
            | Self::TargetPlayerCreatures
            | Self::ControllerNontokenCreatures
            | Self::ControllerArtifactCreatures => 1,
            Self::AnnouncedOpponentCreatures => 2,
            Self::AnnouncedHastyCopies => 3,
            Self::ControllerEnteredChosenTokens => 4,
            Self::ControllerEnteredTokens => 5,
            Self::ControllerCreatureTokens => 6,
            Self::OpposingEnteredTokensTapped => 7,
            Self::AnnouncedPermanentMulticopies => 8,
            Self::BoundedOpposingCopies => 9,
            Self::OpposingPermanentPair => 10,
        }
    }

    pub(crate) const fn requires_chosen_creature_type_predicate(self) -> bool {
        matches!(self, Self::ControllerEnteredChosenTokens)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct CopyBatchSpec {
    pub(crate) controller: String,
    pub(crate) kind: CopyBatchKind,
    pub(crate) schema_version: u16,
    pub(crate) predicate: Option<String>,
}

pub(crate) fn parse_copy_batch(raw: &Value, schema_version: u16) -> LoweringResult<CopyBatchSpec> {
    require_v6(schema_version, "create_token_batch.copy_batch")?;
    let outer = has_exact_keys(raw, COPY_BATCH_OUTER_KEYS, "create_token_batch.copy_batch")?;
    require_exact_str(&outer["op"], "create_token_batch", "copy_batch.op")?;
    require_exact_str(&outer["controller"], "$controller", "copy_batch.controller")?;
    let inner_val = &outer["copy_batch"];
    let inner_map = inner_val.as_object().ok_or_else(|| {
        LoweringError::native("create_token_batch.copy_batch must be a JSON object")
    })?;
    let expected = if inner_map.contains_key("predicate") {
        COPY_BATCH_PREDICATE_KEYS
    } else {
        COPY_BATCH_INNER_KEYS
    };
    let inner = has_exact_keys(inner_val, expected, "create_token_batch.copy_batch")?;
    let kind_raw = exact_str(&inner["kind"], "copy_batch.kind")?;
    let sv = exact_u16(&inner["schema_version"], "copy_batch.schema_version")?;
    let kind = CopyBatchKind::parse_with_version(kind_raw, sv).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported copy_batch variant ({kind_raw}, schema_version={sv})"
        ))
    })?;
    let predicate = match inner.get("predicate") {
        Some(v) => Some(exact_nonempty_str(v, "copy_batch.predicate")?.to_string()),
        None => None,
    };
    let spec = CopyBatchSpec {
        controller: "$controller".to_string(),
        kind,
        schema_version: sv,
        predicate,
    };
    validate_copy_batch(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_copy_batch(spec: &CopyBatchSpec) -> LoweringResult<()> {
    if spec.schema_version != spec.kind.expected_schema_version() {
        return Err(LoweringError::native(format!(
            "copy_batch {:?} requires schema_version {}, got {}",
            spec.kind,
            spec.kind.expected_schema_version(),
            spec.schema_version
        )));
    }
    if spec.kind.requires_chosen_creature_type_predicate() {
        if spec.predicate.as_deref() != Some(CHOSEN_CREATURE_TYPE_PREDICATE) {
            return Err(LoweringError::native(
                "controller_entered_chosen_tokens requires predicate `source_chosen_creature_type`",
            ));
        }
    } else if spec.predicate.is_some() {
        return Err(LoweringError::native(format!(
            "copy_batch {:?} does not accept `predicate`",
            spec.kind
        )));
    }
    Ok(())
}

// ============================================================================
// 7. `investigate_sequential` (15 corpus occ / 14 distinct cards; CR 701.35)
//    Note: kept standalone from `TokensExtSpec` to avoid breaking exhaustive
//    matches in `w7_inst_tokens_transform.rs`.
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum InvestigateCountSpec {
    Fixed {
        value: u32,
    },
    CommittedEventAmount {
        coefficient: u32,
        binding_id: Option<String>,
        schema_version: u16,
    },
    CastX {
        coefficient: u32,
        schema_version: u16,
    },
    PublicQuery(PublicQueryAmountSpec),
    OpponentsWithLargerHands {
        schema_version: u16,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct InvestigateSequentialSpec {
    pub(crate) schema_version: u16,
    pub(crate) controller: String,
    pub(crate) count: InvestigateCountSpec,
}

fn parse_investigate_count(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<InvestigateCountSpec> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(InvestigateCountSpec::Fixed {
            value: parse_positive_i32_field(raw, "investigate_sequential.count")?,
        });
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native(
            "investigate_sequential.count must be a positive integer or count object",
        )
    })?;
    let kind = exact_str(
        map.get("kind").ok_or_else(|| {
            LoweringError::native("investigate_sequential.count missing `kind`")
        })?,
        "investigate_sequential.count.kind",
    )?;
    match kind {
        "scalar_effect_amount" => {
            let obj = has_exact_keys(raw, SCALAR_AMOUNT_KEYS, "investigate_sequential.count")?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            require_exact_str(
                &obj["origin"],
                "committed_event_amount",
                "investigate_sequential.count.origin",
            )?;
            if !obj["characteristic"].is_null() || !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "investigate_sequential scalar_effect_amount requires null `characteristic` and `history_fact`",
                ));
            }
            let coefficient = parse_positive_i32_field(
                &obj["coefficient"],
                "investigate_sequential.count.coefficient",
            )?;
            let binding_id = optional_nonempty_str(
                &obj["binding_id"],
                "investigate_sequential.count.binding_id",
            )?;
            Ok(InvestigateCountSpec::CommittedEventAmount {
                coefficient,
                binding_id,
                schema_version: 1,
            })
        }
        "cast_x_effect_amount" => {
            let obj = has_exact_keys(raw, CAST_X_AMOUNT_KEYS, "investigate_sequential.count")?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            let coefficient = parse_positive_i32_field(
                &obj["coefficient"],
                "investigate_sequential.count.coefficient",
            )?;
            Ok(InvestigateCountSpec::CastX {
                coefficient,
                schema_version: 1,
            })
        }
        "public_query_effect_amount" => Ok(InvestigateCountSpec::PublicQuery(
            validate_public_query_object(raw, schema_version, "investigate_sequential.count")?,
        )),
        "opponents_with_larger_hands" => {
            let obj = has_exact_keys(
                raw,
                OPPONENTS_LARGER_HANDS_KEYS,
                "investigate_sequential.count",
            )?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            Ok(InvestigateCountSpec::OpponentsWithLargerHands { schema_version: 1 })
        }
        other => Err(LoweringError::native(format!(
            "unsupported investigate_sequential.count kind `{other}`"
        ))),
    }
}

pub(crate) fn parse_investigate_sequential(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<InvestigateSequentialSpec> {
    require_v6(schema_version, "investigate_sequential")?;
    let obj = has_exact_keys(raw, INVESTIGATE_SEQUENTIAL_KEYS, "investigate_sequential")?;
    require_exact_str(
        &obj["op"],
        "investigate_sequential",
        "investigate_sequential.op",
    )?;
    require_version_one(
        &obj["schema_version"],
        "investigate_sequential.schema_version",
    )?;
    require_exact_str(
        &obj["controller"],
        "$controller",
        "investigate_sequential.controller",
    )?;
    let count = parse_investigate_count(&obj["count"], schema_version)?;
    let spec = InvestigateSequentialSpec {
        schema_version: 1,
        controller: "$controller".to_string(),
        count,
    };
    validate_investigate_sequential(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_investigate_sequential(spec: &InvestigateSequentialSpec) -> LoweringResult<()> {
    if spec.schema_version != 1 {
        return Err(LoweringError::native(
            "investigate_sequential requires schema_version 1",
        ));
    }
    if spec.controller != "$controller" {
        return Err(LoweringError::native(
            "investigate_sequential requires controller=$controller",
        ));
    }
    match &spec.count {
        InvestigateCountSpec::Fixed { value } if *value == 0 => Err(LoweringError::native(
            "investigate_sequential fixed count must be >= 1",
        )),
        InvestigateCountSpec::CommittedEventAmount { coefficient, .. }
        | InvestigateCountSpec::CastX { coefficient, .. }
            if *coefficient == 0 =>
        {
            Err(LoweringError::native(
                "investigate_sequential coefficient must be >= 1",
            ))
        }
        _ => Ok(()),
    }
}

// ============================================================================
// Unified dispatcher
// ============================================================================

pub(crate) fn parse_tokens_ext_op(raw: &Value, schema_version: u16) -> LoweringResult<TokensExtSpec> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("tokens_ext instruction must be a JSON object"))?;
    let op = exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("tokens_ext instruction missing `op`"))?,
        "tokens_ext.op",
    )?;
    match op {
        "create_token_then_counters" => Ok(TokensExtSpec::CreateTokenThenCounters(
            parse_create_token_then_counters(raw, schema_version)?,
        )),
        "create_role_token" => Ok(TokensExtSpec::CreateRoleToken(parse_create_role_token(
            raw,
            schema_version,
        )?)),
        "incubate" => Ok(TokensExtSpec::Incubate(parse_incubate(
            raw,
            schema_version,
        )?)),
        "earthbend_land" => Ok(TokensExtSpec::EarthbendLand(parse_earthbend_land(
            raw,
            schema_version,
        )?)),
        "create_token_batch" if map.contains_key("copy_batch") => Ok(TokensExtSpec::CopyBatch(
            parse_copy_batch(raw, schema_version)?,
        )),
        other => Err(LoweringError::native(format!(
            "unsupported tokens_ext opcode `{other}`"
        ))),
    }
}

pub(crate) fn validate_tokens_ext_spec(spec: &TokensExtSpec) -> LoweringResult<()> {
    match spec {
        TokensExtSpec::CreateTokenThenCounters(inner) => validate_create_token_then_counters(inner),
        TokensExtSpec::CreateRoleToken(inner) => validate_create_role_token(inner),
        TokensExtSpec::Incubate(inner) => validate_incubate(inner),
        TokensExtSpec::EarthbendLand(inner) => validate_earthbend_land(inner),
        TokensExtSpec::CopyBatch(inner) => validate_copy_batch(inner),
    }
}

// ============================================================================
// Focused unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use np_lower_tokens::tokens::creation::{
        TokenCounterAmountSpec, TokenCounterScalarOrigin, parse_create_token_then_counters,
    };
    use serde_json::json;

    #[test]
    fn create_token_then_counters_parses_fixed_and_dynamic_and_rejects_extra_keys() {
        let fixed = json!({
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
        });
        let parsed = parse_tokens_ext_op(&fixed, 6).unwrap();
        assert_eq!(
            parsed.disposition(),
            TokensExtDisposition::NeedsCreateTokenThenCountersOp
        );

        let mut extra = fixed.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(parse_create_token_then_counters(&extra, 6).is_err());

        let mut dynamic = fixed;
        dynamic["amount"] = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 2,
            "coefficient": 1,
            "binding_id": "front:front:n2:scalar:x:abc",
            "characteristic": null,
            "counter_name": "growth",
            "history_fact": null
        });
        let dyn_spec = parse_create_token_then_counters(&dynamic, 6).unwrap();
        assert!(matches!(
            dyn_spec.amount,
            TokenCounterAmountSpec::Scalar {
                origin: TokenCounterScalarOrigin::SourceCharacteristicCounter,
                ..
            }
        ));
    }

    #[test]
    fn copy_batch_enforces_exact_kind_version_matrix_and_predicate() {
        let valid_chosen = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "controller_entered_chosen_tokens",
                "schema_version": 4,
                "predicate": "source_chosen_creature_type"
            }
        });
        let spec = parse_copy_batch(&valid_chosen, 6).unwrap();
        assert_eq!(spec.kind, CopyBatchKind::ControllerEnteredChosenTokens);

        let wrong_version = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "controller_tokens",
                "schema_version": 2
            }
        });
        assert!(parse_copy_batch(&wrong_version, 6).is_err());

        let unexpected_predicate = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "bounded_opposing_copies",
                "schema_version": 9,
                "predicate": "source_chosen_creature_type"
            }
        });
        assert!(parse_copy_batch(&unexpected_predicate, 6).is_err());
    }

    #[test]
    fn investigate_sequential_parses_all_corpus_count_shapes_and_gates_v6() {
        let fixed = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "count": 2,
            "schema_version": 1
        });
        assert!(parse_investigate_sequential(&fixed, 5).is_err());
        assert_eq!(
            parse_investigate_sequential(&fixed, 6).unwrap().count,
            InvestigateCountSpec::Fixed { value: 2 }
        );

        let committed = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&committed, 6).unwrap().count,
            InvestigateCountSpec::CommittedEventAmount { coefficient: 1, .. }
        ));

        let cast_x = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&cast_x, 6).unwrap().count,
            InvestigateCountSpec::CastX { coefficient: 1, .. }
        ));

        let larger_hands = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "opponents_with_larger_hands",
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&larger_hands, 6)
                .unwrap()
                .count,
            InvestigateCountSpec::OpponentsWithLargerHands { schema_version: 1 }
        ));

        let public_query = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "public_query_effect_amount",
                "binding_id": "front:front:n2:x:c6cda680468a3a5a3d9efdcd",
                "coefficient": 1,
                "schema_version": 2,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": null,
                    "reduction": "object_count",
                    "schema_version": 2,
                    "scope": "controller_opponent_count"
                }
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&public_query, 6)
                .unwrap()
                .count,
            InvestigateCountSpec::PublicQuery(_)
        ));

        let mut zero_fixed = fixed;
        zero_fixed["count"] = json!(0);
        assert!(parse_investigate_sequential(&zero_fixed, 6).is_err());
    }
}
