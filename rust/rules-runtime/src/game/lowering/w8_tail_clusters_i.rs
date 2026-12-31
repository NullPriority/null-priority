//! W8_HOOKLIST:
//! Additive Wave 8O zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #721..#780 (excluding `lowered`/`blocked_upstream`), joined against
//! `corpus_enriched_jsonl` (16/16 cards matched; see `w8_reports/w8o_12_tail_i.json`).
//!
//! Covered clusters (16 total blocked_native findings across 16 unique cards):
//! 1. Rank #730 (2 cards): `damage_fixed_set` with `dealt_life_gain_version`
//!    (`DamageFixedSetDealtLifeGainSpec`).
//! 2. Rank #735 (2 cards): `combat_damage_zone_result`
//!    (`CombatDamageZoneResultSpec` covering `recruit` and `grant_artifact_cast`).
//! 3. Rank #749 (2 cards): `bounce` with `return_draw_if_controlled_version`
//!    (`BounceReturnDrawIfControlledSpec`).
//! 4. Rank #758 (2 cards): `announced_revealed_permanents`
//!    (`AnnouncedRevealedPermanentsSpec`).
//! 5. Rank #760 (2 cards): `grant_declaration_restriction_until_end_of_turn`
//!    with `controlled_source_block_version`
//!    (`ControlledSourceBlockRestrictionSpec` covering `cant_block` and `paired_goad`).
//! 6. Rank #764 (2 cards): `turn_face_up`
//!    (`TurnFaceUpSpec` covering v1 and v2 with `face_down`).
//! 7. Rank #767 (2 cards): `exile` with `cast_spell_suspend_version`,
//!    `then_time_counters`, and `until` (`ExileCastSpellSuspendSpec`).
//! 8. Rank #779 (2 cards): `choose_cards_apnap` with `committed_sacrifice_token`
//!    (`ChooseCardsApnapCommittedSacrificeTokenSpec`).
//!
//! Excluded as already covered by sibling `w8_*` modules:
//! - Rank #723 (`offer_temporary_occurrence_copy`): `w8_inst_copy_event.rs`.
//! - Rank #727 (`schedule_fixed_object_action`): `w8_tail_clusters_a.rs`.
//! - Rank #737 (`same_name_scope`): `w8_linked_exile_ext.rs`.
//! - Rank #776 (`extra_combat_after_untap`): `w8_tail_clusters_c.rs`.
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_i;` alongside sibling `w8_*` modules.
//! 2. Rank #730 (`dealt_life_gain_version`): in `damage_fixed_set` lowering
//!    when `ctx.schema_version >= 6` and key `dealt_life_gain_version` is present,
//!    validate via `super::w8_tail_clusters_i::parse_damage_fixed_set_dealt_life_gain_spec(ctx.schema_version, node)`.
//! 3. Rank #735 (`combat_damage_zone_result`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_i::parse_combat_damage_zone_result_spec(ctx.schema_version, node)`.
//! 4. Rank #749 (`return_draw_if_controlled_version`): in `bounce` lowering
//!    when `ctx.schema_version >= 6` and key `return_draw_if_controlled_version` is present,
//!    validate via `super::w8_tail_clusters_i::parse_bounce_return_draw_if_controlled_spec(ctx.schema_version, node)`.
//! 5. Rank #758 (`announced_revealed_permanents`): in `instructions.rs` opcode
//!    dispatch when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_i::parse_announced_revealed_permanents_spec(ctx.schema_version, node)`.
//! 6. Rank #760 (`controlled_source_block_version`): in declaration restriction
//!    lowering when `ctx.schema_version >= 6` and key `controlled_source_block_version` is present,
//!    validate via `super::w8_tail_clusters_i::parse_controlled_source_block_restriction_spec(ctx.schema_version, node)`.
//! 7. Rank #764 (`turn_face_up`): in `instructions.rs` opcode dispatch when
//!    `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_i::parse_turn_face_up_spec(ctx.schema_version, node)`.
//! 8. Rank #767 (`cast_spell_suspend_version`): in `exile` lowering when
//!    `ctx.schema_version >= 6` and key `cast_spell_suspend_version` is present,
//!    validate via `super::w8_tail_clusters_i::parse_exile_cast_spell_suspend_spec(ctx.schema_version, node)`.
//! 9. Rank #779 (`committed_sacrifice_token`): in `choose_cards_apnap` lowering
//!    when `ctx.schema_version >= 6` and key `committed_sacrifice_token` is present,
//!    validate via `super::w8_tail_clusters_i::parse_choose_cards_apnap_committed_sacrifice_token_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_I_SCHEMA_VERSION: u16 = 6;

const DAMAGE_FIXED_SET_LIFE_GAIN_EXACT_KEYS: &[&str] = &[
    "amount",
    "dealt_life_gain_version",
    "groups",
    "op",
    "source",
];
const DAMAGE_GROUP_EXACT_KEYS: &[&str] = &["kind", "relation"];

const COMBAT_DAMAGE_RECRUIT_EXACT_KEYS: &[&str] = &["action", "count", "op"];
const COMBAT_DAMAGE_GRANT_ARTIFACT_CAST_EXACT_KEYS: &[&str] = &["action", "op"];

const BOUNCE_RETURN_DRAW_EXACT_KEYS: &[&str] = &[
    "card",
    "op",
    "return_draw_if_controlled_version",
];

const ANNOUNCED_REVEALED_PERMANENTS_EXACT_KEYS: &[&str] = &[
    "amount",
    "op",
    "player",
    "schema_version",
];
const ANNOUNCED_AMOUNT_EXACT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const CONTROLLED_SOURCE_BLOCK_EXACT_KEYS: &[&str] = &[
    "card",
    "controlled_source_block_version",
    "op",
    "restriction",
];

const TURN_FACE_UP_V1_EXACT_KEYS: &[&str] = &["card", "op", "schema_version"];
const TURN_FACE_UP_V2_EXACT_KEYS: &[&str] = &["card", "face_down", "op", "schema_version"];

const EXILE_CAST_SPELL_SUSPEND_EXACT_KEYS: &[&str] = &[
    "cast_spell_suspend_version",
    "op",
    "then_time_counters",
    "until",
];

const CHOOSE_CARDS_APNAP_SAC_TOKEN_EXACT_KEYS: &[&str] = &[
    "actor",
    "committed_sacrifice_token",
    "count",
    "op",
    "players",
    "predicate",
    "prompt",
    "then",
    "zone",
];
const COMMITTED_SACRIFICE_TOKEN_EXACT_KEYS: &[&str] = &["schema_version", "token"];
const COMMITTED_TOKEN_CREATE_EXACT_KEYS: &[&str] = &[
    "characteristics",
    "controller",
    "name",
    "op",
    "quantity",
];
const APNAP_PREDICATE_EXACT_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

const ALLOWED_COMMITTED_CREATURE_TOKEN_CHAR_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const ALLOWED_COMMITTED_ABILITY_TOKEN_CHAR_KEYS: &[&str] = &[
    "activated_ability_profile",
    "display_text",
    "literal_token_name_version",
    "type_line",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_I_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_TAIL_I_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {want:?}"
        )));
    }
    Ok(map)
}

fn require_non_empty_str<'a>(value: &'a str, label: &str) -> LoweringResult<&'a str> {
    let trimmed = value.trim();
    if trimmed.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    Ok(trimmed)
}

// ---------------------------------------------------------------------------
// 1. Rank #730: `damage_fixed_set` with `dealt_life_gain_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetGroupSpec {
    pub kind: String,
    pub relation: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetDealtLifeGainSpec {
    pub op: String,
    pub source: String,
    pub amount: u16,
    pub groups: Vec<DamageFixedSetGroupSpec>,
    pub dealt_life_gain_version: u16,
}

pub fn parse_damage_fixed_set_dealt_life_gain_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFixedSetDealtLifeGainSpec> {
    const LABEL: &str = "damage_fixed_set.dealt_life_gain_version";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, DAMAGE_FIXED_SET_LIFE_GAIN_EXACT_KEYS, LABEL)?;
    if let Some(groups) = map.get("groups").and_then(Value::as_array) {
        for group in groups {
            expect_exact_object(group, DAMAGE_GROUP_EXACT_KEYS, "damage_fixed_set.groups[]")?;
        }
    }
    let spec: DamageFixedSetDealtLifeGainSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"damage_fixed_set\", got {:?}",
            spec.op
        )));
    }
    require_non_empty_str(&spec.source, "damage_fixed_set.source")?;
    if spec.amount == 0 {
        return Err(LoweringError::native(format!("{LABEL}: amount must be >= 1")));
    }
    if spec.dealt_life_gain_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported dealt_life_gain_version {}",
            spec.dealt_life_gain_version
        )));
    }
    if spec.groups.is_empty() {
        return Err(LoweringError::native(format!(
            "{LABEL}: groups must be non-empty"
        )));
    }
    for group in &spec.groups {
        if group.kind != "players" {
            return Err(LoweringError::native(format!(
                "{LABEL}: unsupported group kind {:?}",
                group.kind
            )));
        }
        if !matches!(group.relation.as_str(), "opponents" | "each_player" | "controller") {
            return Err(LoweringError::native(format!(
                "{LABEL}: unsupported group relation {:?}",
                group.relation
            )));
        }
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. Rank #735: `combat_damage_zone_result`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageRecruitSpec {
    pub op: String,
    pub action: String,
    pub count: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageGrantArtifactCastSpec {
    pub op: String,
    pub action: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "action", rename_all = "snake_case")]
pub enum CombatDamageZoneResultSpec {
    Recruit { count: u16 },
    GrantArtifactCast,
}

pub fn parse_combat_damage_zone_result_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CombatDamageZoneResultSpec> {
    const LABEL: &str = "combat_damage_zone_result";
    require_schema_v6(schema_version, LABEL)?;
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} must be a JSON object")))?;
    let action = map
        .get("action")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{LABEL} requires string field `action`")))?;
    match action {
        "recruit" => {
            expect_exact_object(value, COMBAT_DAMAGE_RECRUIT_EXACT_KEYS, LABEL)?;
            let spec: CombatDamageRecruitSpec = serde_json::from_value(value.clone())
                .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
            if spec.op != "combat_damage_zone_result" {
                return Err(LoweringError::native(format!(
                    "{LABEL}: expected op \"combat_damage_zone_result\", got {:?}",
                    spec.op
                )));
            }
            if spec.count == 0 {
                return Err(LoweringError::native(format!(
                    "{LABEL}.recruit: count must be >= 1"
                )));
            }
            Ok(CombatDamageZoneResultSpec::Recruit { count: spec.count })
        }
        "grant_artifact_cast" => {
            expect_exact_object(value, COMBAT_DAMAGE_GRANT_ARTIFACT_CAST_EXACT_KEYS, LABEL)?;
            let spec: CombatDamageGrantArtifactCastSpec = serde_json::from_value(value.clone())
                .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
            if spec.op != "combat_damage_zone_result" {
                return Err(LoweringError::native(format!(
                    "{LABEL}: expected op \"combat_damage_zone_result\", got {:?}",
                    spec.op
                )));
            }
            Ok(CombatDamageZoneResultSpec::GrantArtifactCast)
        }
        other => Err(LoweringError::native(format!(
            "{LABEL}: unsupported action {other:?}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 3. Rank #749: `bounce` with `return_draw_if_controlled_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceReturnDrawIfControlledSpec {
    pub op: String,
    pub card: String,
    pub return_draw_if_controlled_version: u16,
}

pub fn parse_bounce_return_draw_if_controlled_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<BounceReturnDrawIfControlledSpec> {
    const LABEL: &str = "bounce.return_draw_if_controlled_version";
    require_schema_v6(schema_version, LABEL)?;
    expect_exact_object(value, BOUNCE_RETURN_DRAW_EXACT_KEYS, LABEL)?;
    let spec: BounceReturnDrawIfControlledSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "bounce" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"bounce\", got {:?}",
            spec.op
        )));
    }
    require_non_empty_str(&spec.card, "bounce.card")?;
    if spec.return_draw_if_controlled_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported return_draw_if_controlled_version {}",
            spec.return_draw_if_controlled_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. Rank #758: `announced_revealed_permanents`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedCastXAmountSpec {
    pub kind: String,
    pub coefficient: u16,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedRevealedPermanentsSpec {
    pub op: String,
    pub player: String,
    pub amount: AnnouncedCastXAmountSpec,
    pub schema_version: u16,
}

pub fn parse_announced_revealed_permanents_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AnnouncedRevealedPermanentsSpec> {
    const LABEL: &str = "announced_revealed_permanents";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, ANNOUNCED_REVEALED_PERMANENTS_EXACT_KEYS, LABEL)?;
    let amount_val = map
        .get("amount")
        .ok_or_else(|| LoweringError::native(format!("{LABEL} missing `amount`")))?;
    expect_exact_object(amount_val, ANNOUNCED_AMOUNT_EXACT_KEYS, "announced_revealed_permanents.amount")?;
    let spec: AnnouncedRevealedPermanentsSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "announced_revealed_permanents" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"announced_revealed_permanents\", got {:?}",
            spec.op
        )));
    }
    require_non_empty_str(&spec.player, "announced_revealed_permanents.player")?;
    if !matches!(spec.schema_version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported schema_version {}",
            spec.schema_version
        )));
    }
    if spec.amount.kind != "cast_x_effect_amount" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported amount kind {:?}",
            spec.amount.kind
        )));
    }
    if spec.amount.coefficient == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}: amount.coefficient must be >= 1"
        )));
    }
    if spec.amount.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported amount.schema_version {}",
            spec.amount.schema_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. Rank #760: `grant_declaration_restriction_until_end_of_turn`
//    with `controlled_source_block_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledSourceBlockRestrictionSpec {
    pub op: String,
    pub card: String,
    pub restriction: String,
    pub controlled_source_block_version: u16,
}

pub fn parse_controlled_source_block_restriction_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ControlledSourceBlockRestrictionSpec> {
    const LABEL: &str = "grant_declaration_restriction_until_end_of_turn.controlled_source_block_version";
    require_schema_v6(schema_version, LABEL)?;
    expect_exact_object(value, CONTROLLED_SOURCE_BLOCK_EXACT_KEYS, LABEL)?;
    let spec: ControlledSourceBlockRestrictionSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"grant_declaration_restriction_until_end_of_turn\", got {:?}",
            spec.op
        )));
    }
    require_non_empty_str(&spec.card, "controlled_source_block_restriction.card")?;
    match (spec.controlled_source_block_version, spec.restriction.as_str()) {
        (1, "cant_block") | (2, "paired_goad") => Ok(spec),
        (ver, restriction) => Err(LoweringError::native(format!(
            "{LABEL}: unsupported (version={ver}, restriction={restriction:?}) pair"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 6. Rank #764: `turn_face_up`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnFaceUpV1Spec {
    pub op: String,
    pub card: String,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnFaceUpV2Spec {
    pub op: String,
    pub card: String,
    pub face_down: bool,
    pub schema_version: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "mode", rename_all = "snake_case")]
pub enum TurnFaceUpSpec {
    V1 { card: String },
    V2 { card: String, face_down: bool },
}

pub fn parse_turn_face_up_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TurnFaceUpSpec> {
    const LABEL: &str = "turn_face_up";
    require_schema_v6(schema_version, LABEL)?;
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{LABEL} must be a JSON object")))?;
    let inner_ver = map
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native(format!("{LABEL} requires integer `schema_version`"))
        })?;
    match inner_ver {
        1 => {
            expect_exact_object(value, TURN_FACE_UP_V1_EXACT_KEYS, LABEL)?;
            let spec: TurnFaceUpV1Spec = serde_json::from_value(value.clone())
                .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
            if spec.op != "turn_face_up" {
                return Err(LoweringError::native(format!(
                    "{LABEL}: expected op \"turn_face_up\", got {:?}",
                    spec.op
                )));
            }
            require_non_empty_str(&spec.card, "turn_face_up.card")?;
            Ok(TurnFaceUpSpec::V1 { card: spec.card })
        }
        2 => {
            expect_exact_object(value, TURN_FACE_UP_V2_EXACT_KEYS, LABEL)?;
            let spec: TurnFaceUpV2Spec = serde_json::from_value(value.clone())
                .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
            if spec.op != "turn_face_up" {
                return Err(LoweringError::native(format!(
                    "{LABEL}: expected op \"turn_face_up\", got {:?}",
                    spec.op
                )));
            }
            require_non_empty_str(&spec.card, "turn_face_up.card")?;
            Ok(TurnFaceUpSpec::V2 {
                card: spec.card,
                face_down: spec.face_down,
            })
        }
        other => Err(LoweringError::native(format!(
            "{LABEL}: unsupported schema_version {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 7. Rank #767: `exile` with `cast_spell_suspend_version`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileCastSpellSuspendSpec {
    pub op: String,
    pub cast_spell_suspend_version: u16,
    pub then_time_counters: u16,
    pub until: String,
}

pub fn parse_exile_cast_spell_suspend_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileCastSpellSuspendSpec> {
    const LABEL: &str = "exile.cast_spell_suspend_version";
    require_schema_v6(schema_version, LABEL)?;
    expect_exact_object(value, EXILE_CAST_SPELL_SUSPEND_EXACT_KEYS, LABEL)?;
    let spec: ExileCastSpellSuspendSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "exile" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"exile\", got {:?}",
            spec.op
        )));
    }
    if !matches!(spec.cast_spell_suspend_version, 4 | 5) {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported cast_spell_suspend_version {}",
            spec.cast_spell_suspend_version
        )));
    }
    if spec.then_time_counters == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}: then_time_counters must be >= 1"
        )));
    }
    if spec.until != "nonland" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported until {:?}",
            spec.until
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. Rank #779: `choose_cards_apnap` with `committed_sacrifice_token`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapObjectPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: Option<bool>,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedCreatureTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u16,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedAbilityTokenCharacteristicsSpec {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: u16,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum CommittedTokenCharacteristicsSpec {
    Creature(CommittedCreatureTokenCharacteristicsSpec),
    ActivatedProfile(CommittedAbilityTokenCharacteristicsSpec),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedTokenCreateSpec {
    pub op: String,
    pub name: String,
    pub controller: String,
    pub quantity: u16,
    pub characteristics: CommittedTokenCharacteristicsSpec,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedSacrificeTokenPayloadSpec {
    pub schema_version: u16,
    pub token: CommittedTokenCreateSpec,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapCommittedSacrificeTokenSpec {
    pub op: String,
    pub actor: String,
    pub players: String,
    pub count: u16,
    pub zone: String,
    pub then: String,
    pub prompt: String,
    pub predicate: ApnapObjectPredicateSpec,
    pub committed_sacrifice_token: CommittedSacrificeTokenPayloadSpec,
}

pub fn parse_choose_cards_apnap_committed_sacrifice_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnapCommittedSacrificeTokenSpec> {
    const LABEL: &str = "choose_cards_apnap.committed_sacrifice_token";
    require_schema_v6(schema_version, LABEL)?;
    let map = expect_exact_object(value, CHOOSE_CARDS_APNAP_SAC_TOKEN_EXACT_KEYS, LABEL)?;
    let pred_val = map
        .get("predicate")
        .ok_or_else(|| LoweringError::native(format!("{LABEL} missing `predicate`")))?;
    expect_exact_object(
        pred_val,
        APNAP_PREDICATE_EXACT_KEYS,
        "choose_cards_apnap.predicate",
    )?;
    let cst_val = map
        .get("committed_sacrifice_token")
        .ok_or_else(|| {
            LoweringError::native(format!("{LABEL} missing `committed_sacrifice_token`"))
        })?;
    let cst_map = expect_exact_object(
        cst_val,
        COMMITTED_SACRIFICE_TOKEN_EXACT_KEYS,
        "choose_cards_apnap.committed_sacrifice_token",
    )?;
    let token_val = cst_map
        .get("token")
        .ok_or_else(|| LoweringError::native(format!("{LABEL} missing `token`")))?;
    let token_map = expect_exact_object(
        token_val,
        COMMITTED_TOKEN_CREATE_EXACT_KEYS,
        "choose_cards_apnap.committed_sacrifice_token.token",
    )?;
    let char_val = token_map
        .get("characteristics")
        .ok_or_else(|| LoweringError::native(format!("{LABEL} missing `characteristics`")))?;
    let char_map = char_val.as_object().ok_or_else(|| {
        LoweringError::native(format!("{LABEL}.token.characteristics must be a JSON object"))
    })?;
    if !has_exact_keys(char_map, ALLOWED_COMMITTED_CREATURE_TOKEN_CHAR_KEYS)
        && !has_exact_keys(char_map, ALLOWED_COMMITTED_ABILITY_TOKEN_CHAR_KEYS)
    {
        return Err(LoweringError::native(format!(
            "{LABEL}.token.characteristics has unexpected keys"
        )));
    }

    let spec: ChooseCardsApnapCommittedSacrificeTokenSpec =
        serde_json::from_value(value.clone())
            .map_err(|err| LoweringError::native(format!("{LABEL}: {err}")))?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected op \"choose_cards_apnap\", got {:?}",
            spec.op
        )));
    }
    require_non_empty_str(&spec.actor, "choose_cards_apnap.actor")?;
    require_non_empty_str(&spec.prompt, "choose_cards_apnap.prompt")?;
    if !matches!(spec.players.as_str(), "other_players" | "opponents") {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported players scope {:?}",
            spec.players
        )));
    }
    if spec.count == 0 {
        return Err(LoweringError::native(format!("{LABEL}: count must be >= 1")));
    }
    if spec.zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported zone {:?}",
            spec.zone
        )));
    }
    if spec.then != "sacrifice" {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported then {:?}",
            spec.then
        )));
    }
    if spec.committed_sacrifice_token.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "{LABEL}: unsupported committed_sacrifice_token.schema_version {}",
            spec.committed_sacrifice_token.schema_version
        )));
    }
    if spec.committed_sacrifice_token.token.op != "create_token" {
        return Err(LoweringError::native(format!(
            "{LABEL}: expected token.op \"create_token\", got {:?}",
            spec.committed_sacrifice_token.token.op
        )));
    }
    if spec.committed_sacrifice_token.token.quantity == 0 {
        return Err(LoweringError::native(format!(
            "{LABEL}: token.quantity must be >= 1"
        )));
    }
    require_non_empty_str(
        &spec.committed_sacrifice_token.token.name,
        "committed_sacrifice_token.token.name",
    )?;
    require_non_empty_str(
        &spec.committed_sacrifice_token.token.controller,
        "committed_sacrifice_token.token.controller",
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 clusters)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let dmg = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 1,
            "groups": [{ "kind": "players", "relation": "opponents" }],
            "dealt_life_gain_version": 1
        });
        assert!(parse_damage_fixed_set_dealt_life_gain_spec(5, &dmg).is_err());
        let ok = parse_damage_fixed_set_dealt_life_gain_spec(6, &dmg).expect("dmg ok");
        assert_eq!(ok.amount, 1);

        let extra = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "groups": [{ "kind": "players", "relation": "opponents" }],
            "dealt_life_gain_version": 1,
            "extra": true
        });
        assert!(parse_damage_fixed_set_dealt_life_gain_spec(6, &extra).is_err());
    }

    #[test]
    fn parses_combat_damage_zone_result_variants() {
        let recruit = json!({
            "op": "combat_damage_zone_result",
            "action": "recruit",
            "count": 7
        });
        assert_eq!(
            parse_combat_damage_zone_result_spec(6, &recruit).expect("recruit ok"),
            CombatDamageZoneResultSpec::Recruit { count: 7 }
        );

        let grant = json!({
            "op": "combat_damage_zone_result",
            "action": "grant_artifact_cast"
        });
        assert_eq!(
            parse_combat_damage_zone_result_spec(6, &grant).expect("grant ok"),
            CombatDamageZoneResultSpec::GrantArtifactCast
        );

        let bad = json!({
            "op": "combat_damage_zone_result",
            "action": "recruit",
            "count": 0
        });
        assert!(parse_combat_damage_zone_result_spec(6, &bad).is_err());
    }

    #[test]
    fn parses_bounce_return_draw_and_announced_revealed_permanents() {
        let bounce = json!({
            "op": "bounce",
            "card": "$target.0",
            "return_draw_if_controlled_version": 1
        });
        let b = parse_bounce_return_draw_if_controlled_spec(6, &bounce).expect("bounce ok");
        assert_eq!(b.card, "$target.0");

        let wave = json!({
            "op": "announced_revealed_permanents",
            "player": "$controller",
            "schema_version": 2,
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        });
        let w = parse_announced_revealed_permanents_spec(6, &wave).expect("wave ok");
        assert_eq!(w.schema_version, 2);
        assert_eq!(w.amount.coefficient, 1);

        let bad_wave = json!({
            "op": "announced_revealed_permanents",
            "player": "$controller",
            "schema_version": 3,
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        });
        assert!(parse_announced_revealed_permanents_spec(6, &bad_wave).is_err());
    }

    #[test]
    fn parses_controlled_source_block_turn_face_up_and_exile_suspend() {
        let cant_block = json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": "cant_block",
            "controlled_source_block_version": 1
        });
        assert!(parse_controlled_source_block_restriction_spec(6, &cant_block).is_ok());

        let goad = json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": "paired_goad",
            "controlled_source_block_version": 2
        });
        assert!(parse_controlled_source_block_restriction_spec(6, &goad).is_ok());

        let flip_v1 = json!({
            "op": "turn_face_up",
            "card": "$target.0",
            "schema_version": 1
        });
        assert!(matches!(
            parse_turn_face_up_spec(6, &flip_v1).expect("flip v1 ok"),
            TurnFaceUpSpec::V1 { .. }
        ));

        let flip_v2 = json!({
            "op": "turn_face_up",
            "card": "$source.zone_object",
            "face_down": true,
            "schema_version": 2
        });
        assert!(matches!(
            parse_turn_face_up_spec(6, &flip_v2).expect("flip v2 ok"),
            TurnFaceUpSpec::V2 { face_down: true, .. }
        ));

        let suspend = json!({
            "op": "exile",
            "cast_spell_suspend_version": 5,
            "then_time_counters": 3,
            "until": "nonland"
        });
        let s = parse_exile_cast_spell_suspend_spec(6, &suspend).expect("suspend ok");
        assert_eq!(s.then_time_counters, 3);
    }

    #[test]
    fn parses_choose_cards_apnap_committed_sacrifice_token_variants() {
        let zombie = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": "other_players",
            "count": 1,
            "zone": "battlefield",
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "committed_sacrifice_token": {
                "schema_version": 1,
                "token": {
                    "op": "create_token",
                    "name": "Zombie Token",
                    "controller": "$controller",
                    "quantity": 1,
                    "characteristics": {
                        "colors": ["B"],
                        "literal_token_name_version": 1,
                        "power": "2",
                        "toughness": "2",
                        "type_line": "Token Creature — Zombie"
                    }
                }
            }
        });
        assert!(parse_choose_cards_apnap_committed_sacrifice_token_spec(6, &zombie).is_ok());

        let food = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": "opponents",
            "count": 1,
            "zone": "battlefield",
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            },
            "committed_sacrifice_token": {
                "schema_version": 1,
                "token": {
                    "op": "create_token",
                    "name": "Food Token",
                    "controller": "$controller",
                    "quantity": 1,
                    "characteristics": {
                        "activated_ability_profile": "two_tap_sac_gain_three_life_v1",
                        "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.",
                        "literal_token_name_version": 1,
                        "type_line": "Token Artifact — Food"
                    }
                }
            }
        });
        assert!(parse_choose_cards_apnap_committed_sacrifice_token_spec(6, &food).is_ok());
    }
}
