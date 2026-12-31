//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 singleton (1-card)
//! `blocked_native` effect instruction opcode families starting with letters
//! `A–D` (by card name) mined from `np_project_v6_wave7_final/results.jsonl`
//! (skipping all opcodes already referenced in sibling `w8_*.rs` modules),
//! joined against `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8q_01_singletons_b.json`).
//!
//! Covered singleton opcode families (15 total blocked_native findings across
//! 15 unique cards):
//! 1. `reverse_turn_order` (`ReverseTurnOrderSpec`) — Aeon Engine
//! 2. `create_token_then_offer_entry_aura_attachment`
//!    (`CreateTokenThenOfferEntryAuraAttachmentSpec`) — Ajani's Chosen
//! 3. `choose_equipment_unattachment_protection`
//!    (`ChooseEquipmentUnattachmentProtectionSpec`) — Akiri, Fearless Voyager
//! 4. `combat_damage_remove_time_counters`
//!    (`CombatDamageRemoveTimeCountersSpec`) — Amy Pond
//! 5. `search_paid_equipment_or_vehicle`
//!    (`SearchPaidEquipmentOrVehicleSpec`) — Anchor to Reality
//! 6. `choose_creature_damage_redirection_next_turn`
//!    (`ChooseCreatureDamageRedirectionNextTurnSpec`) — Ascent of the Worthy
//! 7. `repeat_player_turn_life_change`
//!    (`RepeatPlayerTurnLifeChangeSpec`) — Astarion, the Decadent
//! 8. `vivid_reveal_until_permanents_entry_bottom`
//!    (`VividRevealUntilPermanentsEntryBottomSpec`) — Aurora Awakener
//! 9. `upkeep_counter_set_pt_keyword`
//!    (`UpkeepCounterSetPtKeywordSpec`) — Aven Mimeomancer
//! 10. `optional_top_artifact_draw_or_source_counters`
//!     (`OptionalTopArtifactDrawOrSourceCountersSpec`) — B'Elanna Torres, Scrapper
//! 11. `choose_hand_or_graveyard_land_entry`
//!     (`ChooseHandOrGraveyardLandEntrySpec`) — Bonny Pall, Clearcutter
//! 12. `etb_each_may_discard_search_basic`
//!     (`EtbEachMayDiscardSearchBasicSpec`) — Borderland Explorer
//! 13. `choose_land_surplus_opponent`
//!     (`ChooseLandSurplusOpponentSpec`) — Boreas Charger
//! 14. `schedule_self_death_next_upkeep_return`
//!     (`ScheduleSelfDeathNextUpkeepReturnSpec`) — Breathkeeper Seraph
//! 15. `search_library_for_qualified_cast`
//!     (`SearchLibraryForQualifiedCastSpec`) — Bring to Light
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_b;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to its corresponding
//!    `super::w8_singletons_b::parse_<opcode>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_B_SCHEMA_VERSION: u16 = 6;

const REVERSE_TURN_ORDER_EXACT_KEYS: &[&str] = &["op", "version"];

const CREATE_TOKEN_AURA_EXACT_KEYS: &[&str] = &[
    "aura",
    "controller",
    "op",
    "schema_version",
    "token",
    "token_mechanics",
];
const NESTED_TOKEN_EXACT_KEYS: &[&str] =
    &["characteristics", "controller", "name", "op", "quantity"];
const NESTED_TOKEN_CHARS_EXACT_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];

const CHOOSE_EQUIP_UNATTACH_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const COMBAT_DAMAGE_REMOVE_TIME_EXACT_KEYS: &[&str] =
    &["amount", "op", "schema_version", "source"];
const SEARCH_PAID_EQUIP_VEHICLE_EXACT_KEYS: &[&str] = &["op", "paid", "phase", "schema_version"];
const CHOOSE_CREATURE_DMG_REDIR_EXACT_KEYS: &[&str] = &["op", "schema_version"];
const REPEAT_PLAYER_LIFE_CHANGE_EXACT_KEYS: &[&str] =
    &["mode", "op", "player", "schema_version"];
const VIVID_REVEAL_BOTTOM_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];

const UPKEEP_COUNTER_PT_KW_EXACT_KEYS: &[&str] = &[
    "op",
    "target",
    "upkeep_counter_set_pt_keyword_spec",
    "upkeep_counter_set_pt_keyword_version",
];
const UPKEEP_COUNTER_PT_KW_INNER_KEYS: &[&str] = &[
    "base_power",
    "base_toughness",
    "controller",
    "counter_name",
    "keyword",
    "optional",
];

const OPTIONAL_TOP_ARTIFACT_EXACT_KEYS: &[&str] = &["op"];
const CHOOSE_HAND_GY_LAND_ENTRY_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];

const ETB_EACH_MAY_DISCARD_EXACT_KEYS: &[&str] = &[
    "etb_each_may_discard_search_basic",
    "etb_each_may_discard_search_basic_version",
    "op",
];
const ETB_EACH_MAY_DISCARD_INNER_KEYS: &[&str] = &["card_filter", "controller"];

const CHOOSE_LAND_SURPLUS_EXACT_KEYS: &[&str] = &["op", "player"];

const SCHEDULE_SELF_DEATH_RETURN_EXACT_KEYS: &[&str] =
    &["op", "player", "self_death_next_upkeep_return"];
const SCHEDULE_SELF_DEATH_RETURN_INNER_KEYS: &[&str] = &[
    "arrivals",
    "controller_policy",
    "destination",
    "optional",
    "schema_version",
    "timing",
];

const SEARCH_QUALIFIED_CAST_EXACT_KEYS: &[&str] = &["op", "player", "search_cast"];
const SEARCH_QUALIFIED_CAST_INNER_KEYS: &[&str] = &[
    "destination",
    "mana_value",
    "schema_version",
    "shuffle_before_cast",
    "types_any",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_B_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires schema_version >= {MIN_W8_SINGLETONS_B_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_non_empty_str(value: &str, field: &str, op: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "`{op}` field `{field}` must be a non-empty string"
        )));
    }
    Ok(())
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    match map.get("op").and_then(Value::as_str) {
        Some(actual) if actual == expected_op => Ok(()),
        other => Err(LoweringError::native(format!(
            "expected opcode `{expected_op}`, got {other:?}"
        ))),
    }
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(value: &Value, op: &str) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` payload: {err}")))
}

// ---------------------------------------------------------------------------
// 1. reverse_turn_order
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReverseTurnOrderSpec {
    pub op: String,
    pub version: u32,
}

pub fn parse_reverse_turn_order_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReverseTurnOrderSpec> {
    const OP: &str = "reverse_turn_order";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, REVERSE_TURN_ORDER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {REVERSE_TURN_ORDER_EXACT_KEYS:?}"
        )));
    }
    let spec: ReverseTurnOrderSpec = deserialize_strict(node, OP)?;
    if spec.version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported version {}, expected 1",
            spec.version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. create_token_then_offer_entry_aura_attachment
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NestedTokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub literal_token_name_version: u32,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NestedCreateTokenSpec {
    pub characteristics: NestedTokenCharacteristicsSpec,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenOfferEntryAuraAttachmentSpec {
    pub aura: String,
    pub controller: String,
    pub op: String,
    pub schema_version: u32,
    pub token: NestedCreateTokenSpec,
    pub token_mechanics: Vec<String>,
}

pub fn parse_create_token_then_offer_entry_aura_attachment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenThenOfferEntryAuraAttachmentSpec> {
    const OP: &str = "create_token_then_offer_entry_aura_attachment";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, CREATE_TOKEN_AURA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {CREATE_TOKEN_AURA_EXACT_KEYS:?}"
        )));
    }
    let token_map = expect_object(&map["token"], "token")?;
    if !has_exact_keys(token_map, NESTED_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.token` unexpected keys; expected {NESTED_TOKEN_EXACT_KEYS:?}"
        )));
    }
    let chars_map = expect_object(&token_map["characteristics"], "token.characteristics")?;
    if !has_exact_keys(chars_map, NESTED_TOKEN_CHARS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.token.characteristics` unexpected keys; expected {NESTED_TOKEN_CHARS_EXACT_KEYS:?}"
        )));
    }
    let spec: CreateTokenThenOfferEntryAuraAttachmentSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.aura, "aura", OP)?;
    require_non_empty_str(&spec.controller, "controller", OP)?;
    if spec.token.op != "create_token" {
        return Err(LoweringError::native(format!(
            "`{OP}.token.op` must be `create_token`, got `{}`",
            spec.token.op
        )));
    }
    if spec.token.quantity == 0 {
        return Err(LoweringError::native(format!(
            "`{OP}.token.quantity` must be >= 1"
        )));
    }
    if spec.token.characteristics.literal_token_name_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}.token.characteristics.literal_token_name_version` must be 1"
        )));
    }
    require_non_empty_str(&spec.token.name, "token.name", OP)?;
    require_non_empty_str(&spec.token.controller, "token.controller", OP)?;
    require_non_empty_str(
        &spec.token.characteristics.type_line,
        "token.characteristics.type_line",
        OP,
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. choose_equipment_unattachment_protection
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseEquipmentUnattachmentProtectionSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_choose_equipment_unattachment_protection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseEquipmentUnattachmentProtectionSpec> {
    const OP: &str = "choose_equipment_unattachment_protection";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, CHOOSE_EQUIP_UNATTACH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {CHOOSE_EQUIP_UNATTACH_EXACT_KEYS:?}"
        )));
    }
    let spec: ChooseEquipmentUnattachmentProtectionSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. combat_damage_remove_time_counters
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageRemoveTimeCountersSpec {
    pub amount: String,
    pub op: String,
    pub schema_version: u32,
    pub source: String,
}

pub fn parse_combat_damage_remove_time_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CombatDamageRemoveTimeCountersSpec> {
    const OP: &str = "combat_damage_remove_time_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, COMBAT_DAMAGE_REMOVE_TIME_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {COMBAT_DAMAGE_REMOVE_TIME_EXACT_KEYS:?}"
        )));
    }
    let spec: CombatDamageRemoveTimeCountersSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.amount, "amount", OP)?;
    require_non_empty_str(&spec.source, "source", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. search_paid_equipment_or_vehicle
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchPaidEquipmentOrVehicleSpec {
    pub op: String,
    pub paid: String,
    pub phase: String,
    pub schema_version: u32,
}

pub fn parse_search_paid_equipment_or_vehicle_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchPaidEquipmentOrVehicleSpec> {
    const OP: &str = "search_paid_equipment_or_vehicle";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, SEARCH_PAID_EQUIP_VEHICLE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {SEARCH_PAID_EQUIP_VEHICLE_EXACT_KEYS:?}"
        )));
    }
    let spec: SearchPaidEquipmentOrVehicleSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.paid, "paid", OP)?;
    if spec.phase != "search" {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported phase `{}`, expected `search`",
            spec.phase
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. choose_creature_damage_redirection_next_turn
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureDamageRedirectionNextTurnSpec {
    pub op: String,
    pub schema_version: u32,
}

pub fn parse_choose_creature_damage_redirection_next_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureDamageRedirectionNextTurnSpec> {
    const OP: &str = "choose_creature_damage_redirection_next_turn";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, CHOOSE_CREATURE_DMG_REDIR_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {CHOOSE_CREATURE_DMG_REDIR_EXACT_KEYS:?}"
        )));
    }
    let spec: ChooseCreatureDamageRedirectionNextTurnSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. repeat_player_turn_life_change
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeChangeRepeatMode {
    Lost,
    Gained,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatPlayerTurnLifeChangeSpec {
    pub mode: LifeChangeRepeatMode,
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_repeat_player_turn_life_change_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RepeatPlayerTurnLifeChangeSpec> {
    const OP: &str = "repeat_player_turn_life_change";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, REPEAT_PLAYER_LIFE_CHANGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {REPEAT_PLAYER_LIFE_CHANGE_EXACT_KEYS:?}"
        )));
    }
    let spec: RepeatPlayerTurnLifeChangeSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. vivid_reveal_until_permanents_entry_bottom
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VividRevealUntilPermanentsEntryBottomSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_vivid_reveal_until_permanents_entry_bottom_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VividRevealUntilPermanentsEntryBottomSpec> {
    const OP: &str = "vivid_reveal_until_permanents_entry_bottom";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, VIVID_REVEAL_BOTTOM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {VIVID_REVEAL_BOTTOM_EXACT_KEYS:?}"
        )));
    }
    let spec: VividRevealUntilPermanentsEntryBottomSpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. upkeep_counter_set_pt_keyword
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepCounterSetPtKeywordInnerSpec {
    pub base_power: i32,
    pub base_toughness: i32,
    pub controller: String,
    pub counter_name: String,
    pub keyword: String,
    pub optional: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepCounterSetPtKeywordSpec {
    pub op: String,
    pub target: String,
    pub upkeep_counter_set_pt_keyword_spec: UpkeepCounterSetPtKeywordInnerSpec,
    pub upkeep_counter_set_pt_keyword_version: u32,
}

pub fn parse_upkeep_counter_set_pt_keyword_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UpkeepCounterSetPtKeywordSpec> {
    const OP: &str = "upkeep_counter_set_pt_keyword";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, UPKEEP_COUNTER_PT_KW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {UPKEEP_COUNTER_PT_KW_EXACT_KEYS:?}"
        )));
    }
    let inner_map = expect_object(
        &map["upkeep_counter_set_pt_keyword_spec"],
        "upkeep_counter_set_pt_keyword_spec",
    )?;
    if !has_exact_keys(inner_map, UPKEEP_COUNTER_PT_KW_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.upkeep_counter_set_pt_keyword_spec` unexpected keys; expected {UPKEEP_COUNTER_PT_KW_INNER_KEYS:?}"
        )));
    }
    let spec: UpkeepCounterSetPtKeywordSpec = deserialize_strict(node, OP)?;
    if spec.upkeep_counter_set_pt_keyword_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported upkeep_counter_set_pt_keyword_version {}, expected 1",
            spec.upkeep_counter_set_pt_keyword_version
        )));
    }
    require_non_empty_str(&spec.target, "target", OP)?;
    require_non_empty_str(
        &spec.upkeep_counter_set_pt_keyword_spec.controller,
        "upkeep_counter_set_pt_keyword_spec.controller",
        OP,
    )?;
    require_non_empty_str(
        &spec.upkeep_counter_set_pt_keyword_spec.counter_name,
        "upkeep_counter_set_pt_keyword_spec.counter_name",
        OP,
    )?;
    require_non_empty_str(
        &spec.upkeep_counter_set_pt_keyword_spec.keyword,
        "upkeep_counter_set_pt_keyword_spec.keyword",
        OP,
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. optional_top_artifact_draw_or_source_counters
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalTopArtifactDrawOrSourceCountersSpec {
    pub op: String,
}

pub fn parse_optional_top_artifact_draw_or_source_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OptionalTopArtifactDrawOrSourceCountersSpec> {
    const OP: &str = "optional_top_artifact_draw_or_source_counters";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, OPTIONAL_TOP_ARTIFACT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {OPTIONAL_TOP_ARTIFACT_EXACT_KEYS:?}"
        )));
    }
    deserialize_strict(node, OP)
}

// ---------------------------------------------------------------------------
// 11. choose_hand_or_graveyard_land_entry
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseHandOrGraveyardLandEntrySpec {
    pub op: String,
    pub player: String,
    pub schema_version: u32,
}

pub fn parse_choose_hand_or_graveyard_land_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseHandOrGraveyardLandEntrySpec> {
    const OP: &str = "choose_hand_or_graveyard_land_entry";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, CHOOSE_HAND_GY_LAND_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {CHOOSE_HAND_GY_LAND_ENTRY_EXACT_KEYS:?}"
        )));
    }
    let spec: ChooseHandOrGraveyardLandEntrySpec = deserialize_strict(node, OP)?;
    if spec.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported schema_version {}, expected 1",
            spec.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. etb_each_may_discard_search_basic
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachMayDiscardSearchBasicInnerSpec {
    pub card_filter: String,
    pub controller: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachMayDiscardSearchBasicSpec {
    pub etb_each_may_discard_search_basic: EtbEachMayDiscardSearchBasicInnerSpec,
    pub etb_each_may_discard_search_basic_version: u32,
    pub op: String,
}

pub fn parse_etb_each_may_discard_search_basic_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbEachMayDiscardSearchBasicSpec> {
    const OP: &str = "etb_each_may_discard_search_basic";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, ETB_EACH_MAY_DISCARD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {ETB_EACH_MAY_DISCARD_EXACT_KEYS:?}"
        )));
    }
    let inner_map = expect_object(
        &map["etb_each_may_discard_search_basic"],
        "etb_each_may_discard_search_basic",
    )?;
    if !has_exact_keys(inner_map, ETB_EACH_MAY_DISCARD_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.etb_each_may_discard_search_basic` unexpected keys; expected {ETB_EACH_MAY_DISCARD_INNER_KEYS:?}"
        )));
    }
    let spec: EtbEachMayDiscardSearchBasicSpec = deserialize_strict(node, OP)?;
    if spec.etb_each_may_discard_search_basic_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported etb_each_may_discard_search_basic_version {}, expected 1",
            spec.etb_each_may_discard_search_basic_version
        )));
    }
    if spec.etb_each_may_discard_search_basic.card_filter != "basic_land" {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported card_filter `{}`, expected `basic_land`",
            spec.etb_each_may_discard_search_basic.card_filter
        )));
    }
    require_non_empty_str(
        &spec.etb_each_may_discard_search_basic.controller,
        "etb_each_may_discard_search_basic.controller",
        OP,
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. choose_land_surplus_opponent
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseLandSurplusOpponentSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_choose_land_surplus_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseLandSurplusOpponentSpec> {
    const OP: &str = "choose_land_surplus_opponent";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, CHOOSE_LAND_SURPLUS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {CHOOSE_LAND_SURPLUS_EXACT_KEYS:?}"
        )));
    }
    let spec: ChooseLandSurplusOpponentSpec = deserialize_strict(node, OP)?;
    require_non_empty_str(&spec.player, "player", OP)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. schedule_self_death_next_upkeep_return
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfDeathNextUpkeepReturnInnerSpec {
    pub arrivals: String,
    pub controller_policy: String,
    pub destination: String,
    pub optional: bool,
    pub schema_version: u32,
    pub timing: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleSelfDeathNextUpkeepReturnSpec {
    pub op: String,
    pub player: String,
    pub self_death_next_upkeep_return: SelfDeathNextUpkeepReturnInnerSpec,
}

pub fn parse_schedule_self_death_next_upkeep_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ScheduleSelfDeathNextUpkeepReturnSpec> {
    const OP: &str = "schedule_self_death_next_upkeep_return";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, SCHEDULE_SELF_DEATH_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {SCHEDULE_SELF_DEATH_RETURN_EXACT_KEYS:?}"
        )));
    }
    let inner_map = expect_object(
        &map["self_death_next_upkeep_return"],
        "self_death_next_upkeep_return",
    )?;
    if !has_exact_keys(inner_map, SCHEDULE_SELF_DEATH_RETURN_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.self_death_next_upkeep_return` unexpected keys; expected {SCHEDULE_SELF_DEATH_RETURN_INNER_KEYS:?}"
        )));
    }
    let spec: ScheduleSelfDeathNextUpkeepReturnSpec = deserialize_strict(node, OP)?;
    if spec.self_death_next_upkeep_return.schema_version != 1 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported inner schema_version {}, expected 1",
            spec.self_death_next_upkeep_return.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    require_non_empty_str(
        &spec.self_death_next_upkeep_return.arrivals,
        "self_death_next_upkeep_return.arrivals",
        OP,
    )?;
    if spec.self_death_next_upkeep_return.destination != "battlefield" {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported destination `{}`, expected `battlefield`",
            spec.self_death_next_upkeep_return.destination
        )));
    }
    if spec.self_death_next_upkeep_return.timing != "controller_next_upkeep" {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported timing `{}`, expected `controller_next_upkeep`",
            spec.self_death_next_upkeep_return.timing
        )));
    }
    require_non_empty_str(
        &spec.self_death_next_upkeep_return.controller_policy,
        "self_death_next_upkeep_return.controller_policy",
        OP,
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 15. search_library_for_qualified_cast
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchQualifiedCastInnerSpec {
    pub destination: String,
    pub mana_value: String,
    pub schema_version: u32,
    pub shuffle_before_cast: bool,
    pub types_any: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchLibraryForQualifiedCastSpec {
    pub op: String,
    pub player: String,
    pub search_cast: SearchQualifiedCastInnerSpec,
}

pub fn parse_search_library_for_qualified_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchLibraryForQualifiedCastSpec> {
    const OP: &str = "search_library_for_qualified_cast";
    require_schema_v6(schema_version, OP)?;
    let map = expect_object(node, OP)?;
    require_exact_op(map, OP)?;
    if !has_exact_keys(map, SEARCH_QUALIFIED_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}` unexpected keys; expected {SEARCH_QUALIFIED_CAST_EXACT_KEYS:?}"
        )));
    }
    let inner_map = expect_object(&map["search_cast"], "search_cast")?;
    if !has_exact_keys(inner_map, SEARCH_QUALIFIED_CAST_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "`{OP}.search_cast` unexpected keys; expected {SEARCH_QUALIFIED_CAST_INNER_KEYS:?}"
        )));
    }
    let spec: SearchLibraryForQualifiedCastSpec = deserialize_strict(node, OP)?;
    if spec.search_cast.schema_version != 2 {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported search_cast.schema_version {}, expected 2",
            spec.search_cast.schema_version
        )));
    }
    require_non_empty_str(&spec.player, "player", OP)?;
    if spec.search_cast.destination != "exile" {
        return Err(LoweringError::native(format!(
            "`{OP}` unsupported destination `{}`, expected `exile`",
            spec.search_cast.destination
        )));
    }
    require_non_empty_str(&spec.search_cast.mana_value, "search_cast.mana_value", OP)?;
    if spec.search_cast.types_any.is_empty() {
        return Err(LoweringError::native(format!(
            "`{OP}.search_cast.types_any` must not be empty"
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 15 singleton parsers)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let rev = json!({ "op": "reverse_turn_order", "version": 1 });
        assert!(parse_reverse_turn_order_spec(5, &rev).is_err());

        let rev_extra = json!({ "op": "reverse_turn_order", "version": 1, "extra": true });
        assert!(parse_reverse_turn_order_spec(6, &rev_extra).is_err());

        let opt = json!({ "op": "optional_top_artifact_draw_or_source_counters", "x": 1 });
        assert!(parse_optional_top_artifact_draw_or_source_counters_spec(6, &opt).is_err());
    }

    #[test]
    fn parses_turn_order_aura_token_and_equip_protection() {
        let rev = json!({ "op": "reverse_turn_order", "version": 1 });
        assert_eq!(parse_reverse_turn_order_spec(6, &rev).expect("rev").version, 1);

        let aura_tok = json!({
            "aura": "$event.entry_object",
            "controller": "$controller",
            "op": "create_token_then_offer_entry_aura_attachment",
            "schema_version": 1,
            "token": {
                "characteristics": {
                    "colors": ["W"],
                    "literal_token_name_version": 1,
                    "power": "2",
                    "toughness": "2",
                    "type_line": "Token Creature — Cat"
                },
                "controller": "$controller",
                "name": "Cat Token",
                "op": "create_token",
                "quantity": 1
            },
            "token_mechanics": ["cr-111-tokens"]
        });
        let parsed =
            parse_create_token_then_offer_entry_aura_attachment_spec(6, &aura_tok).expect("aura");
        assert_eq!(parsed.token.name, "Cat Token");

        let equip = json!({
            "op": "choose_equipment_unattachment_protection",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_equipment_unattachment_protection_spec(6, &equip)
                .expect("equip")
                .player,
            "$controller"
        );
    }

    #[test]
    fn parses_combat_time_paid_search_redir_and_life_repeat() {
        let time = json!({
            "amount": "$event.amount",
            "op": "combat_damage_remove_time_counters",
            "schema_version": 1,
            "source": "$source"
        });
        assert_eq!(
            parse_combat_damage_remove_time_counters_spec(6, &time)
                .expect("time")
                .amount,
            "$event.amount"
        );

        let paid = json!({
            "op": "search_paid_equipment_or_vehicle",
            "paid": "$context.paid_sacrifice_mana_value",
            "phase": "search",
            "schema_version": 1
        });
        assert_eq!(
            parse_search_paid_equipment_or_vehicle_spec(6, &paid)
                .expect("paid")
                .phase,
            "search"
        );

        let redir = json!({
            "op": "choose_creature_damage_redirection_next_turn",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_creature_damage_redirection_next_turn_spec(6, &redir)
                .expect("redir")
                .schema_version,
            1
        );

        let lost = json!({
            "mode": "lost",
            "op": "repeat_player_turn_life_change",
            "player": "$target.0",
            "schema_version": 1
        });
        assert_eq!(
            parse_repeat_player_turn_life_change_spec(6, &lost)
                .expect("lost")
                .mode,
            LifeChangeRepeatMode::Lost
        );

        let bad_mode = json!({
            "mode": "set",
            "op": "repeat_player_turn_life_change",
            "player": "$target.0",
            "schema_version": 1
        });
        assert!(parse_repeat_player_turn_life_change_spec(6, &bad_mode).is_err());
    }

    #[test]
    fn parses_vivid_upkeep_pt_optional_top_and_land_entry() {
        let vivid = json!({
            "op": "vivid_reveal_until_permanents_entry_bottom",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_vivid_reveal_until_permanents_entry_bottom_spec(6, &vivid)
                .expect("vivid")
                .player,
            "$controller"
        );

        let upkeep = json!({
            "op": "upkeep_counter_set_pt_keyword",
            "target": "$target.0",
            "upkeep_counter_set_pt_keyword_spec": {
                "base_power": 3,
                "base_toughness": 1,
                "controller": "$source.controller",
                "counter_name": "feather",
                "keyword": "Flying",
                "optional": true
            },
            "upkeep_counter_set_pt_keyword_version": 1
        });
        assert_eq!(
            parse_upkeep_counter_set_pt_keyword_spec(6, &upkeep)
                .expect("upkeep")
                .upkeep_counter_set_pt_keyword_spec
                .counter_name,
            "feather"
        );

        let opt_top = json!({ "op": "optional_top_artifact_draw_or_source_counters" });
        assert!(parse_optional_top_artifact_draw_or_source_counters_spec(6, &opt_top).is_ok());

        let land_entry = json!({
            "op": "choose_hand_or_graveyard_land_entry",
            "player": "$controller",
            "schema_version": 1
        });
        assert_eq!(
            parse_choose_hand_or_graveyard_land_entry_spec(6, &land_entry)
                .expect("land_entry")
                .player,
            "$controller"
        );
    }

    #[test]
    fn parses_discard_search_surplus_death_return_and_qualified_cast() {
        let discard = json!({
            "etb_each_may_discard_search_basic": {
                "card_filter": "basic_land",
                "controller": "$controller"
            },
            "etb_each_may_discard_search_basic_version": 1,
            "op": "etb_each_may_discard_search_basic"
        });
        assert_eq!(
            parse_etb_each_may_discard_search_basic_spec(6, &discard)
                .expect("discard")
                .etb_each_may_discard_search_basic
                .card_filter,
            "basic_land"
        );

        let surplus = json!({
            "op": "choose_land_surplus_opponent",
            "player": "$controller"
        });
        assert_eq!(
            parse_choose_land_surplus_opponent_spec(6, &surplus)
                .expect("surplus")
                .player,
            "$controller"
        );

        let death_ret = json!({
            "op": "schedule_self_death_next_upkeep_return",
            "player": "$controller",
            "self_death_next_upkeep_return": {
                "arrivals": "$context.death_battlefield_arrivals",
                "controller_policy": "owner",
                "destination": "battlefield",
                "optional": true,
                "schema_version": 1,
                "timing": "controller_next_upkeep"
            }
        });
        assert_eq!(
            parse_schedule_self_death_next_upkeep_return_spec(6, &death_ret)
                .expect("death_ret")
                .self_death_next_upkeep_return
                .destination,
            "battlefield"
        );

        let cast = json!({
            "op": "search_library_for_qualified_cast",
            "player": "$controller",
            "search_cast": {
                "destination": "exile",
                "mana_value": "committed_spent_colors",
                "schema_version": 2,
                "shuffle_before_cast": true,
                "types_any": ["creature", "instant", "sorcery"]
            }
        });
        let parsed_cast =
            parse_search_library_for_qualified_cast_spec(6, &cast).expect("cast");
        assert_eq!(parsed_cast.search_cast.schema_version, 2);
        assert_eq!(parsed_cast.search_cast.types_any.len(), 3);
    }
}
