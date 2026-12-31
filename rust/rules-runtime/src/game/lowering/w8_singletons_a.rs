//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering 15 uncovered singleton
//! (1-card) `blocked_native` effect instruction opcode families mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8p_11_singletons_a.json`).
//!
//! Covered singleton opcode families (18 total blocked_native findings across 15 unique cards):
//! 1. `attack_copy_attacking_modified_creatures` (2 findings, 1 card):
//!    `AttackCopyAttackingModifiedCreaturesSpec` + `CreatedTokenCleanupSpec`.
//! 2. `attack_look_top_power_permanent` (2 findings, 1 card):
//!    `AttackLookTopPowerPermanentSpec`.
//! 3. `izzet_guildmage_copy_instant_or_sorcery` (2 findings, 1 card):
//!    `CopySpellByMaxManaValueSpec`.
//! 4. `adjust_time_counters` (1 finding, 1 card):
//!    `AdjustTimeCountersSpec`.
//! 5. `announced_x_create_and_destroy_other_creatures` (1 finding, 1 card):
//!    `AnnouncedXCreateAndDestroyOtherCreaturesSpec` + `CastXEffectAmountSpec`.
//! 6. `anthousa_heroic_animate_lands` (1 finding, 1 card):
//!    `HeroicAnimateLandsSpec`.
//! 7. `apostles_blessing_protection_choice_eot` (1 finding, 1 card):
//!    `ProtectionChoiceEotSpec`.
//! 8. `artifact_reanimate` (1 finding, 1 card):
//!    `ArtifactReanimateSpec`.
//! 9. `artifact_search_exchange` (1 finding, 1 card):
//!    `ArtifactSearchExchangeSpec`.
//! 10. `attached_attacker_opponent_pump_or_controller_loss` (1 finding, 1 card):
//!     `AttachedAttackerOpponentChoiceSpec` + `OccurrenceControllerInfoSpec`.
//! 11. `attack_defender_graveyard_reanimate` (1 finding, 1 card):
//!     `AttackDefenderGraveyardReanimateSpec`.
//! 12. `become_saddled` (1 finding, 1 card):
//!     `BecomeSaddledSpec`.
//! 13. `bioshift_move_plus_one_counters` (1 finding, 1 card):
//!     `MovePlusOneCountersSpec`.
//! 14. `boonweaver_search_aura_attach` (1 finding, 1 card):
//!     `SearchAuraAttachSpec`.
//! 15. `bounce_nonland_then_owner_discards_if_zombie` (1 finding, 1 card):
//!     `BounceNonlandThenConditionalDiscardSpec`.
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_a;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!    - `"attack_copy_attacking_modified_creatures"` ->
//!      `super::w8_singletons_a::parse_attack_copy_attacking_modified_creatures_spec(ctx.schema_version, node)`
//!    - `"attack_look_top_power_permanent"` ->
//!      `super::w8_singletons_a::parse_attack_look_top_power_permanent_spec(ctx.schema_version, node)`
//!    - `"izzet_guildmage_copy_instant_or_sorcery"` ->
//!      `super::w8_singletons_a::parse_copy_spell_by_max_mana_value_spec(ctx.schema_version, node)`
//!    - `"adjust_time_counters"` ->
//!      `super::w8_singletons_a::parse_adjust_time_counters_spec(ctx.schema_version, node)`
//!    - `"announced_x_create_and_destroy_other_creatures"` ->
//!      `super::w8_singletons_a::parse_announced_x_create_and_destroy_other_creatures_spec(ctx.schema_version, node)`
//!    - `"anthousa_heroic_animate_lands"` ->
//!      `super::w8_singletons_a::parse_heroic_animate_lands_spec(ctx.schema_version, node)`
//!    - `"apostles_blessing_protection_choice_eot"` ->
//!      `super::w8_singletons_a::parse_protection_choice_eot_spec(ctx.schema_version, node)`
//!    - `"artifact_reanimate"` ->
//!      `super::w8_singletons_a::parse_artifact_reanimate_spec(ctx.schema_version, node)`
//!    - `"artifact_search_exchange"` ->
//!      `super::w8_singletons_a::parse_artifact_search_exchange_spec(ctx.schema_version, node)`
//!    - `"attached_attacker_opponent_pump_or_controller_loss"` ->
//!      `super::w8_singletons_a::parse_attached_attacker_opponent_choice_spec(ctx.schema_version, node)`
//!    - `"attack_defender_graveyard_reanimate"` ->
//!      `super::w8_singletons_a::parse_attack_defender_graveyard_reanimate_spec(ctx.schema_version, node)`
//!    - `"become_saddled"` ->
//!      `super::w8_singletons_a::parse_become_saddled_spec(ctx.schema_version, node)`
//!    - `"bioshift_move_plus_one_counters"` ->
//!      `super::w8_singletons_a::parse_move_plus_one_counters_spec(ctx.schema_version, node)`
//!    - `"boonweaver_search_aura_attach"` ->
//!      `super::w8_singletons_a::parse_search_aura_attach_spec(ctx.schema_version, node)`
//!    - `"bounce_nonland_then_owner_discards_if_zombie"` ->
//!      `super::w8_singletons_a::parse_bounce_nonland_then_conditional_discard_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_A_SCHEMA_VERSION: u16 = 6;

const ATTACK_COPY_MODIFIED_KEYS: &[&str] = &[
    "attack_copy_modified_version",
    "attacking",
    "cleanup",
    "controller",
    "op",
    "tapped",
];
const CREATED_TOKEN_CLEANUP_KEYS: &[&str] = &["action", "kind", "schema_version", "timing"];

const ATTACK_LOOK_TOP_POWER_KEYS: &[&str] = &[
    "attack_look_top_power_version",
    "destination",
    "op",
    "optional",
    "player",
    "public_reveal",
    "remainder_destination",
    "remainder_order",
];

const COPY_SPELL_MAX_MV_KEYS: &[&str] = &[
    "max_mana_value",
    "op",
    "player",
    "required_spell_type",
    "version",
];

const ADJUST_TIME_COUNTERS_KEYS: &[&str] = &[
    "amount",
    "direction",
    "op",
    "schema_version",
    "scope",
    "source",
];

const ANNOUNCED_X_CREATE_DESTROY_KEYS: &[&str] = &[
    "amount",
    "controller",
    "minimum",
    "op",
    "schema_version",
    "source",
    "token",
    "token_mechanics",
];
const CAST_X_EFFECT_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const VERSIONED_PLAYER_OP_KEYS: &[&str] = &["op", "player", "version"];
const PLAYER_ONLY_OP_KEYS: &[&str] = &["op", "player"];
const SCHEMA_ONLY_OP_KEYS: &[&str] = &["op", "schema_version"];
const SCHEMA_PLAYER_OP_KEYS: &[&str] = &["op", "player", "schema_version"];

const ATTACHED_ATTACKER_CHOICE_KEYS: &[&str] = &[
    "attacker_controller",
    "op",
    "player",
    "schema_version",
];
const OCCURRENCE_CONTROLLER_INFO_KEYS: &[&str] = &["kind", "schema_version"];

const BECOME_SADDLED_KEYS: &[&str] = &["card", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_A_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_A_SCHEMA_VERSION}, got {schema_version}"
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

fn exact_nonempty_str(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<String> {
    let raw = map
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a string")))?;
    if raw.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    Ok(raw.to_string())
}

fn exact_op(
    map: &Map<String, Value>,
    expected_op: &str,
    label: &str,
) -> LoweringResult<String> {
    let op = exact_nonempty_str(map, "op", label)?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "{label}.op must be {expected_op:?}, got {op:?}"
        )));
    }
    Ok(op)
}

fn exact_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be a boolean")))
}

fn exact_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u16::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u16")))
}

fn exact_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an unsigned integer")))?;
    u32::try_from(n).map_err(|_| LoweringError::native(format!("{label}.{key} overflows u32")))
}

fn exact_positive_u32(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let n = exact_u32(map, key, label)?;
    if n == 0 {
        return Err(LoweringError::native(format!("{label}.{key} must be >= 1")));
    }
    Ok(n)
}

fn exact_version_eq(
    map: &Map<String, Value>,
    key: &str,
    expected: u16,
    label: &str,
) -> LoweringResult<u16> {
    let v = exact_u16(map, key, label)?;
    if v != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be {expected}, got {v}"
        )));
    }
    Ok(v)
}

fn exact_nonempty_str_list(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = map
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} must be an array")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be non-empty"
        )));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{label}.{key}[{idx}] must be a string"))
        })?;
        if s.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label}.{key}[{idx}] must be non-empty"
            )));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

fn exact_object_value(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<Value> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label}.{key} is missing")))?;
    if !val.is_object() {
        return Err(LoweringError::native(format!(
            "{label}.{key} must be a JSON object"
        )));
    }
    Ok(val.clone())
}

// ---------------------------------------------------------------------------
// 1. `attack_copy_attacking_modified_creatures`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatedTokenCleanupSpec {
    pub action: String,
    pub kind: String,
    pub schema_version: u16,
    pub timing: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackCopyAttackingModifiedCreaturesSpec {
    pub attack_copy_modified_version: u16,
    pub attacking: bool,
    pub cleanup: CreatedTokenCleanupSpec,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

pub fn parse_attack_copy_attacking_modified_creatures_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttackCopyAttackingModifiedCreaturesSpec> {
    let label = "attack_copy_attacking_modified_creatures";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, ATTACK_COPY_MODIFIED_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let attack_copy_modified_version =
        exact_version_eq(map, "attack_copy_modified_version", 1, label)?;
    let attacking = exact_bool(map, "attacking", label)?;
    let tapped = exact_bool(map, "tapped", label)?;
    let controller = exact_nonempty_str(map, "controller", label)?;

    let cleanup_val = map
        .get("cleanup")
        .ok_or_else(|| LoweringError::native(format!("{label}.cleanup is missing")))?;
    let cleanup_map = expect_exact_object(
        cleanup_val,
        CREATED_TOKEN_CLEANUP_KEYS,
        "attack_copy_attacking_modified_creatures.cleanup",
    )?;
    let action = exact_nonempty_str(cleanup_map, "action", "cleanup")?;
    if !matches!(action.as_str(), "exile" | "sacrifice") {
        return Err(LoweringError::native(format!(
            "{label}.cleanup.action unsupported value {action:?}"
        )));
    }
    let kind = exact_nonempty_str(cleanup_map, "kind", "cleanup")?;
    if kind != "created_token_cleanup" {
        return Err(LoweringError::native(format!(
            "{label}.cleanup.kind must be \"created_token_cleanup\", got {kind:?}"
        )));
    }
    let cleanup_version = exact_version_eq(cleanup_map, "schema_version", 1, "cleanup")?;
    let timing = exact_nonempty_str(cleanup_map, "timing", "cleanup")?;
    if !matches!(timing.as_str(), "end_of_combat" | "end_step") {
        return Err(LoweringError::native(format!(
            "{label}.cleanup.timing unsupported value {timing:?}"
        )));
    }

    Ok(AttackCopyAttackingModifiedCreaturesSpec {
        attack_copy_modified_version,
        attacking,
        cleanup: CreatedTokenCleanupSpec {
            action,
            kind,
            schema_version: cleanup_version,
            timing,
        },
        controller,
        op,
        tapped,
    })
}

// ---------------------------------------------------------------------------
// 2. `attack_look_top_power_permanent`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackLookTopPowerPermanentSpec {
    pub attack_look_top_power_version: u16,
    pub destination: String,
    pub op: String,
    pub optional: bool,
    pub player: String,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
}

pub fn parse_attack_look_top_power_permanent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttackLookTopPowerPermanentSpec> {
    let label = "attack_look_top_power_permanent";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, ATTACK_LOOK_TOP_POWER_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let attack_look_top_power_version =
        exact_version_eq(map, "attack_look_top_power_version", 1, label)?;
    let destination = exact_nonempty_str(map, "destination", label)?;
    if !matches!(destination.as_str(), "battlefield" | "hand") {
        return Err(LoweringError::native(format!(
            "{label}.destination unsupported value {destination:?}"
        )));
    }
    let remainder_destination = exact_nonempty_str(map, "remainder_destination", label)?;
    if remainder_destination != "library_bottom" {
        return Err(LoweringError::native(format!(
            "{label}.remainder_destination must be \"library_bottom\", got {remainder_destination:?}"
        )));
    }
    let remainder_order = exact_nonempty_str(map, "remainder_order", label)?;
    if !matches!(remainder_order.as_str(), "random" | "any") {
        return Err(LoweringError::native(format!(
            "{label}.remainder_order unsupported value {remainder_order:?}"
        )));
    }
    Ok(AttackLookTopPowerPermanentSpec {
        attack_look_top_power_version,
        destination,
        op,
        optional: exact_bool(map, "optional", label)?,
        player: exact_nonempty_str(map, "player", label)?,
        public_reveal: exact_bool(map, "public_reveal", label)?,
        remainder_destination,
        remainder_order,
    })
}

// ---------------------------------------------------------------------------
// 3. `izzet_guildmage_copy_instant_or_sorcery`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopySpellByMaxManaValueSpec {
    pub max_mana_value: u32,
    pub op: String,
    pub player: String,
    pub required_spell_type: String,
    pub version: u16,
}

pub fn parse_copy_spell_by_max_mana_value_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopySpellByMaxManaValueSpec> {
    let label = "izzet_guildmage_copy_instant_or_sorcery";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, COPY_SPELL_MAX_MV_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let required_spell_type = exact_nonempty_str(map, "required_spell_type", label)?;
    if !matches!(required_spell_type.as_str(), "instant" | "sorcery") {
        return Err(LoweringError::native(format!(
            "{label}.required_spell_type must be \"instant\" or \"sorcery\", got {required_spell_type:?}"
        )));
    }
    Ok(CopySpellByMaxManaValueSpec {
        max_mana_value: exact_u32(map, "max_mana_value", label)?,
        op,
        player: exact_nonempty_str(map, "player", label)?,
        required_spell_type,
        version: exact_version_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 4. `adjust_time_counters`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdjustTimeCountersSpec {
    pub amount: u32,
    pub direction: String,
    pub op: String,
    pub schema_version: u16,
    pub scope: String,
    pub source: String,
}

pub fn parse_adjust_time_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AdjustTimeCountersSpec> {
    let label = "adjust_time_counters";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, ADJUST_TIME_COUNTERS_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let direction = exact_nonempty_str(map, "direction", label)?;
    if !matches!(direction.as_str(), "add" | "remove") {
        return Err(LoweringError::native(format!(
            "{label}.direction must be \"add\" or \"remove\", got {direction:?}"
        )));
    }
    let scope = exact_nonempty_str(map, "scope", label)?;
    if scope != "each" {
        return Err(LoweringError::native(format!(
            "{label}.scope must be \"each\", got {scope:?}"
        )));
    }
    Ok(AdjustTimeCountersSpec {
        amount: exact_positive_u32(map, "amount", label)?,
        direction,
        op,
        schema_version: exact_version_eq(map, "schema_version", 1, label)?,
        scope,
        source: exact_nonempty_str(map, "source", label)?,
    })
}

// ---------------------------------------------------------------------------
// 5. `announced_x_create_and_destroy_other_creatures`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXEffectAmountSpec {
    pub coefficient: u32,
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXCreateAndDestroyOtherCreaturesSpec {
    pub amount: CastXEffectAmountSpec,
    pub controller: String,
    pub minimum: u32,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub token: Value,
    pub token_mechanics: Vec<String>,
}

pub fn parse_announced_x_create_and_destroy_other_creatures_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AnnouncedXCreateAndDestroyOtherCreaturesSpec> {
    let label = "announced_x_create_and_destroy_other_creatures";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, ANNOUNCED_X_CREATE_DESTROY_KEYS, label)?;
    let op = exact_op(map, label, label)?;

    let amount_val = map
        .get("amount")
        .ok_or_else(|| LoweringError::native(format!("{label}.amount is missing")))?;
    let amount_map = expect_exact_object(
        amount_val,
        CAST_X_EFFECT_AMOUNT_KEYS,
        "announced_x_create_and_destroy_other_creatures.amount",
    )?;
    let kind = exact_nonempty_str(amount_map, "kind", "amount")?;
    if kind != "cast_x_effect_amount" {
        return Err(LoweringError::native(format!(
            "{label}.amount.kind must be \"cast_x_effect_amount\", got {kind:?}"
        )));
    }
    let amount = CastXEffectAmountSpec {
        coefficient: exact_positive_u32(amount_map, "coefficient", "amount")?,
        kind,
        schema_version: exact_version_eq(amount_map, "schema_version", 1, "amount")?,
    };

    Ok(AnnouncedXCreateAndDestroyOtherCreaturesSpec {
        amount,
        controller: exact_nonempty_str(map, "controller", label)?,
        minimum: exact_u32(map, "minimum", label)?,
        op,
        schema_version: exact_version_eq(map, "schema_version", 1, label)?,
        source: exact_nonempty_str(map, "source", label)?,
        token: exact_object_value(map, "token", label)?,
        token_mechanics: exact_nonempty_str_list(map, "token_mechanics", label)?,
    })
}

// ---------------------------------------------------------------------------
// 6. `anthousa_heroic_animate_lands`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HeroicAnimateLandsSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_heroic_animate_lands_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<HeroicAnimateLandsSpec> {
    let label = "anthousa_heroic_animate_lands";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, VERSIONED_PLAYER_OP_KEYS, label)?;
    Ok(HeroicAnimateLandsSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        version: exact_version_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 7. `apostles_blessing_protection_choice_eot`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionChoiceEotSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_protection_choice_eot_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProtectionChoiceEotSpec> {
    let label = "apostles_blessing_protection_choice_eot";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, VERSIONED_PLAYER_OP_KEYS, label)?;
    Ok(ProtectionChoiceEotSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        version: exact_version_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 8. `artifact_reanimate`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArtifactReanimateSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_artifact_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ArtifactReanimateSpec> {
    let label = "artifact_reanimate";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, PLAYER_ONLY_OP_KEYS, label)?;
    Ok(ArtifactReanimateSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
    })
}

// ---------------------------------------------------------------------------
// 9. `artifact_search_exchange`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArtifactSearchExchangeSpec {
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_artifact_search_exchange_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ArtifactSearchExchangeSpec> {
    let label = "artifact_search_exchange";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, SCHEMA_ONLY_OP_KEYS, label)?;
    Ok(ArtifactSearchExchangeSpec {
        op: exact_op(map, label, label)?,
        schema_version: exact_version_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 10. `attached_attacker_opponent_pump_or_controller_loss`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OccurrenceControllerInfoSpec {
    pub kind: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentChoiceSpec {
    pub attacker_controller: OccurrenceControllerInfoSpec,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_attached_attacker_opponent_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttachedAttackerOpponentChoiceSpec> {
    let label = "attached_attacker_opponent_pump_or_controller_loss";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, ATTACHED_ATTACKER_CHOICE_KEYS, label)?;
    let op = exact_op(map, label, label)?;
    let ctrl_val = map
        .get("attacker_controller")
        .ok_or_else(|| LoweringError::native(format!("{label}.attacker_controller is missing")))?;
    let ctrl_map = expect_exact_object(
        ctrl_val,
        OCCURRENCE_CONTROLLER_INFO_KEYS,
        "attached_attacker_opponent_pump_or_controller_loss.attacker_controller",
    )?;
    let kind = exact_nonempty_str(ctrl_map, "kind", "attacker_controller")?;
    if kind != "occurrence_controller_information" {
        return Err(LoweringError::native(format!(
            "{label}.attacker_controller.kind must be \"occurrence_controller_information\", got {kind:?}"
        )));
    }
    Ok(AttachedAttackerOpponentChoiceSpec {
        attacker_controller: OccurrenceControllerInfoSpec {
            kind,
            schema_version: exact_version_eq(
                ctrl_map,
                "schema_version",
                1,
                "attacker_controller",
            )?,
        },
        op,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_version_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 11. `attack_defender_graveyard_reanimate`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackDefenderGraveyardReanimateSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_attack_defender_graveyard_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AttackDefenderGraveyardReanimateSpec> {
    let label = "attack_defender_graveyard_reanimate";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, VERSIONED_PLAYER_OP_KEYS, label)?;
    Ok(AttackDefenderGraveyardReanimateSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        version: exact_version_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 12. `become_saddled`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeSaddledSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_become_saddled_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BecomeSaddledSpec> {
    let label = "become_saddled";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, BECOME_SADDLED_KEYS, label)?;
    Ok(BecomeSaddledSpec {
        card: exact_nonempty_str(map, "card", label)?,
        op: exact_op(map, label, label)?,
    })
}

// ---------------------------------------------------------------------------
// 13. `bioshift_move_plus_one_counters`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePlusOneCountersSpec {
    pub op: String,
    pub player: String,
    pub version: u16,
}

pub fn parse_move_plus_one_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePlusOneCountersSpec> {
    let label = "bioshift_move_plus_one_counters";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, VERSIONED_PLAYER_OP_KEYS, label)?;
    Ok(MovePlusOneCountersSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        version: exact_version_eq(map, "version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 14. `boonweaver_search_aura_attach`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchAuraAttachSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_search_aura_attach_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchAuraAttachSpec> {
    let label = "boonweaver_search_aura_attach";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, SCHEMA_PLAYER_OP_KEYS, label)?;
    Ok(SearchAuraAttachSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
        schema_version: exact_version_eq(map, "schema_version", 1, label)?,
    })
}

// ---------------------------------------------------------------------------
// 15. `bounce_nonland_then_owner_discards_if_zombie`
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceNonlandThenConditionalDiscardSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_bounce_nonland_then_conditional_discard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BounceNonlandThenConditionalDiscardSpec> {
    let label = "bounce_nonland_then_owner_discards_if_zombie";
    ensure_schema_version(schema_version, label)?;
    let map = expect_exact_object(node, PLAYER_ONLY_OP_KEYS, label)?;
    Ok(BounceNonlandThenConditionalDiscardSpec {
        op: exact_op(map, label, label)?,
        player: exact_nonempty_str(map, "player", label)?,
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (5 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6() {
        let node = json!({
            "op": "become_saddled",
            "card": "$event.entry_object"
        });
        assert!(parse_become_saddled_spec(5, &node).is_err());
        assert!(parse_become_saddled_spec(6, &node).is_ok());
    }

    #[test]
    fn parses_attack_copy_and_attack_look_top_specs() {
        let copy_node = json!({
            "op": "attack_copy_attacking_modified_creatures",
            "attack_copy_modified_version": 1,
            "attacking": true,
            "tapped": true,
            "controller": "$controller",
            "cleanup": {
                "action": "exile",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "end_of_combat"
            }
        });
        let parsed_copy =
            parse_attack_copy_attacking_modified_creatures_spec(6, &copy_node).expect("copy ok");
        assert_eq!(parsed_copy.cleanup.action, "exile");
        assert_eq!(parsed_copy.cleanup.timing, "end_of_combat");

        let look_node = json!({
            "op": "attack_look_top_power_permanent",
            "attack_look_top_power_version": 1,
            "destination": "battlefield",
            "optional": true,
            "player": "$controller",
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        let parsed_look =
            parse_attack_look_top_power_permanent_spec(6, &look_node).expect("look ok");
        assert_eq!(parsed_look.destination, "battlefield");
        assert_eq!(parsed_look.remainder_order, "random");
    }

    #[test]
    fn parses_copy_spell_and_adjust_time_counters() {
        let copy_spell = json!({
            "op": "izzet_guildmage_copy_instant_or_sorcery",
            "max_mana_value": 2,
            "player": "$controller",
            "required_spell_type": "instant",
            "version": 1
        });
        let parsed_spell =
            parse_copy_spell_by_max_mana_value_spec(6, &copy_spell).expect("copy spell ok");
        assert_eq!(parsed_spell.max_mana_value, 2);
        assert_eq!(parsed_spell.required_spell_type, "instant");

        let time_node = json!({
            "op": "adjust_time_counters",
            "amount": 2,
            "direction": "remove",
            "schema_version": 1,
            "scope": "each",
            "source": "$source"
        });
        let parsed_time = parse_adjust_time_counters_spec(6, &time_node).expect("time ok");
        assert_eq!(parsed_time.direction, "remove");
        assert_eq!(parsed_time.amount, 2);
    }

    #[test]
    fn parses_announced_x_token_destroy_and_attached_attacker_choice() {
        let x_node = json!({
            "op": "announced_x_create_and_destroy_other_creatures",
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "controller": "$controller",
            "minimum": 5,
            "schema_version": 1,
            "source": "$source",
            "token": {
                "op": "create_token",
                "name": "Phyrexian Mite Token",
                "controller": "$controller",
                "quantity": 1
            },
            "token_mechanics": ["cr-111-tokens", "toxic"]
        });
        let parsed_x =
            parse_announced_x_create_and_destroy_other_creatures_spec(6, &x_node).expect("x ok");
        assert_eq!(parsed_x.minimum, 5);
        assert_eq!(parsed_x.amount.coefficient, 1);

        let attached_node = json!({
            "op": "attached_attacker_opponent_pump_or_controller_loss",
            "attacker_controller": {
                "kind": "occurrence_controller_information",
                "schema_version": 1
            },
            "player": "$controller",
            "schema_version": 1
        });
        let parsed_att =
            parse_attached_attacker_opponent_choice_spec(6, &attached_node).expect("attached ok");
        assert_eq!(
            parsed_att.attacker_controller.kind,
            "occurrence_controller_information"
        );
    }

    #[test]
    fn parses_remaining_singletons_and_rejects_unknown_keys() {
        let heroic = json!({"op": "anthousa_heroic_animate_lands", "player": "$controller", "version": 1});
        assert!(parse_heroic_animate_lands_spec(6, &heroic).is_ok());

        let prot = json!({"op": "apostles_blessing_protection_choice_eot", "player": "$controller", "version": 1});
        assert!(parse_protection_choice_eot_spec(6, &prot).is_ok());

        let reanim = json!({"op": "artifact_reanimate", "player": "$controller"});
        assert!(parse_artifact_reanimate_spec(6, &reanim).is_ok());

        let exch = json!({"op": "artifact_search_exchange", "schema_version": 1});
        assert!(parse_artifact_search_exchange_spec(6, &exch).is_ok());

        let atk_reanim = json!({"op": "attack_defender_graveyard_reanimate", "player": "$controller", "version": 1});
        assert!(parse_attack_defender_graveyard_reanimate_spec(6, &atk_reanim).is_ok());

        let bioshift = json!({"op": "bioshift_move_plus_one_counters", "player": "$controller", "version": 1});
        assert!(parse_move_plus_one_counters_spec(6, &bioshift).is_ok());

        let aura = json!({"op": "boonweaver_search_aura_attach", "player": "$controller", "schema_version": 1});
        assert!(parse_search_aura_attach_spec(6, &aura).is_ok());

        let bounce = json!({"op": "bounce_nonland_then_owner_discards_if_zombie", "player": "$controller"});
        assert!(parse_bounce_nonland_then_conditional_discard_spec(6, &bounce).is_ok());

        let extra_key = json!({"op": "artifact_reanimate", "player": "$controller", "extra": true});
        assert!(parse_artifact_reanimate_spec(6, &extra_key).is_err());
    }
}
