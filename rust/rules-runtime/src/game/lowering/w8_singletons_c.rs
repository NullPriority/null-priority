//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule covering 15 uncovered singleton
//! (1-card) `blocked_native` opcode families starting with letters `E-H` (by
//! card name), mined from `np_project_v6_wave7_final/results.jsonl` and joined
//! against `corpus_enriched_jsonl` (15/15 cards matched; see
//! `w8_reports/w8q_02_singletons_c.json`).
//!
//! Covered singleton families (15 findings across 15 unique cards):
//! 1. `restrict_permanent_actions_until_next_turn` (`RestrictPermanentActionsUntilNextTurnSpec`)
//! 2. `attack_look_top_power_permanent` (`AttackLookTopPowerPermanentSpec`)
//! 3. `return_linked_exile_to_owner_hand` (`ReturnLinkedExileToOwnerHandSpec`)
//! 4. `etb_or_attack_draw_exile_foretell` (`EtbOrAttackDrawExileForetellSpec`)
//! 5. `exchange_text_boxes_duration` (`ExchangeTextBoxesDurationSpec`)
//! 6. `choose_creature_mana_parity_exile` (`ChooseCreatureManaParityExileSpec`)
//! 7. `turn_died_gy_batch_return` (`TurnDiedGyBatchReturnSpec`)
//! 8. `put_counters_on_grouped_targets` (`PutCountersOnGroupedTargetsSpec`)
//! 9. `search_cast_x_library_or_graveyard` (`SearchCastXLibraryOrGraveyardSpec`)
//! 10. `opponent_life_loss_top_exile_choice` (`OpponentLifeLossTopExileChoiceSpec`)
//! 11. `cast_x_nonland_entry` (`CastXNonlandEntrySpec`)
//! 12. `reanimate_each_player_decayed_zombie` (`ReanimateEachPlayerDecayedZombieSpec`)
//! 13. `optional_entry_tap_proliferate` (`OptionalEntryTapProliferateSpec`)
//! 14. `cloak_library_cards` (`CloakLibraryCardsSpec`)
//! 15. `return_linked_death_copy_card` (`ReturnLinkedDeathCopyCardSpec`)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_singletons_c;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!    - `"restrict_permanent_actions_until_next_turn"` -> `super::w8_singletons_c::parse_restrict_permanent_actions_until_next_turn_spec(ctx.schema_version, node)`
//!    - `"attack_look_top_power_permanent"` -> `super::w8_singletons_c::parse_attack_look_top_power_permanent_spec(ctx.schema_version, node)`
//!    - `"return_linked_exile_to_owner_hand"` -> `super::w8_singletons_c::parse_return_linked_exile_to_owner_hand_spec(ctx.schema_version, node)`
//!    - `"etb_or_attack_draw_exile_foretell"` -> `super::w8_singletons_c::parse_etb_or_attack_draw_exile_foretell_spec(ctx.schema_version, node)`
//!    - `"exchange_text_boxes_duration"` -> `super::w8_singletons_c::parse_exchange_text_boxes_duration_spec(ctx.schema_version, node)`
//!    - `"choose_creature_mana_parity_exile"` -> `super::w8_singletons_c::parse_choose_creature_mana_parity_exile_spec(ctx.schema_version, node)`
//!    - `"turn_died_gy_batch_return"` -> `super::w8_singletons_c::parse_turn_died_gy_batch_return_spec(ctx.schema_version, node)`
//!    - `"put_counters_on_grouped_targets"` -> `super::w8_singletons_c::parse_put_counters_on_grouped_targets_spec(ctx.schema_version, node)`
//!    - `"search_cast_x_library_or_graveyard"` -> `super::w8_singletons_c::parse_search_cast_x_library_or_graveyard_spec(ctx.schema_version, node)`
//!    - `"opponent_life_loss_top_exile_choice"` -> `super::w8_singletons_c::parse_opponent_life_loss_top_exile_choice_spec(ctx.schema_version, node)`
//!    - `"cast_x_nonland_entry"` -> `super::w8_singletons_c::parse_cast_x_nonland_entry_spec(ctx.schema_version, node)`
//!    - `"reanimate_each_player_decayed_zombie"` -> `super::w8_singletons_c::parse_reanimate_each_player_decayed_zombie_spec(ctx.schema_version, node)`
//!    - `"optional_entry_tap_proliferate"` -> `super::w8_singletons_c::parse_optional_entry_tap_proliferate_spec(ctx.schema_version, node)`
//!    - `"cloak_library_cards"` -> `super::w8_singletons_c::parse_cloak_library_cards_spec(ctx.schema_version, node)`
//!    - `"return_linked_death_copy_card"` -> `super::w8_singletons_c::parse_return_linked_death_copy_card_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SINGLETONS_C_SCHEMA_VERSION: u16 = 6;

const RESTRICT_PERMANENT_ACTIONS_KEYS: &[&str] = &["card", "op", "schema_version"];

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

const RETURN_LINKED_EXILE_KEYS: &[&str] = &[
    "ability_pair",
    "attack_return_linked_exile_version",
    "card_types_any",
    "op",
];

const ETB_OR_ATTACK_DRAW_EXILE_FORETELL_KEYS: &[&str] = &[
    "controller",
    "etb_or_attack_draw_exile_foretell_v1",
    "op",
];
const FORETELL_DRAW_INNER_KEYS: &[&str] = &["draw_count", "generic_reduction", "schema_version"];

const EXCHANGE_TEXT_BOXES_KEYS: &[&str] =
    &["duration", "left", "mode", "op", "right", "schema_version"];

const CHOOSE_CREATURE_MANA_PARITY_KEYS: &[&str] = &["op", "player", "schema_version"];

const TURN_DIED_GY_BATCH_RETURN_KEYS: &[&str] = &[
    "op",
    "turn_died_gy_batch_return",
    "turn_died_gy_batch_return_version",
];
const TURN_DIED_GY_INNER_KEYS: &[&str] = &["card_types", "controller", "optional", "origin"];

const PUT_COUNTERS_GROUPED_KEYS: &[&str] =
    &["etb_grouped_target_counters_version", "groups", "op"];
const COUNTER_GROUP_INNER_KEYS: &[&str] = &["amount", "counter_name", "group_id", "target_type"];

const SEARCH_CAST_X_LIB_OR_GY_KEYS: &[&str] = &["op", "player", "search"];
const SEARCH_CAST_X_INNER_KEYS: &[&str] = &["maximum_mana_value", "schema_version"];
const MAX_MV_CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const OPPONENT_LIFE_LOSS_TOP_EXILE_KEYS: &[&str] = &["op", "player", "schema_version"];

const CAST_X_NONLAND_ENTRY_KEYS: &[&str] = &["op", "player", "schema_version"];

const REANIMATE_DECAYED_ZOMBIE_KEYS: &[&str] = &["op", "player", "version"];

const OPTIONAL_ENTRY_TAP_PROLIFERATE_KEYS: &[&str] =
    &["card", "incarnation", "op", "player", "version"];

const CLOAK_LIBRARY_CARDS_KEYS: &[&str] = &["form", "op", "player", "schema_version"];

const RETURN_LINKED_DEATH_COPY_KEYS: &[&str] = &["op", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SINGLETONS_C_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_SINGLETONS_C_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    node: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let obj = node
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(obj, expected) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(obj)
}

fn require_non_empty_str(val: &str, field: &str, label: &str) -> LoweringResult<()> {
    if val.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.{field} must be non-empty"
        )));
    }
    Ok(())
}

fn require_eq_str(actual: &str, expected: &str, field: &str, label: &str) -> LoweringResult<()> {
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{label}.{field} must be `{expected}`, got `{actual}`"
        )));
    }
    Ok(())
}

fn require_eq_u64(actual: u64, expected: u64, field: &str, label: &str) -> LoweringResult<()> {
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{label}.{field} must be {expected}, got {actual}"
        )));
    }
    Ok(())
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(node: &Value, label: &str) -> LoweringResult<T> {
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("{label} deserialization failed: {err}")))
}

// ---------------------------------------------------------------------------
// 1. restrict_permanent_actions_until_next_turn
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RestrictPermanentActionsUntilNextTurnSpec {
    pub op: String,
    pub card: String,
    pub schema_version: u64,
}

pub fn parse_restrict_permanent_actions_until_next_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RestrictPermanentActionsUntilNextTurnSpec> {
    let label = "restrict_permanent_actions_until_next_turn";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, RESTRICT_PERMANENT_ACTIONS_KEYS, label)?;
    let spec: RestrictPermanentActionsUntilNextTurnSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.card, "card", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. attack_look_top_power_permanent
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackLookTopPowerPermanentSpec {
    pub op: String,
    pub attack_look_top_power_version: u64,
    pub destination: String,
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
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, ATTACK_LOOK_TOP_POWER_KEYS, label)?;
    let spec: AttackLookTopPowerPermanentSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_eq_u64(
        spec.attack_look_top_power_version,
        1,
        "attack_look_top_power_version",
        label,
    )?;
    require_eq_str(&spec.destination, "battlefield", "destination", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_str(
        &spec.remainder_destination,
        "library_bottom",
        "remainder_destination",
        label,
    )?;
    require_non_empty_str(&spec.remainder_order, "remainder_order", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. return_linked_exile_to_owner_hand
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnLinkedExileToOwnerHandSpec {
    pub op: String,
    pub ability_pair: String,
    pub attack_return_linked_exile_version: u64,
    pub card_types_any: Vec<String>,
}

pub fn parse_return_linked_exile_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnLinkedExileToOwnerHandSpec> {
    let label = "return_linked_exile_to_owner_hand";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, RETURN_LINKED_EXILE_KEYS, label)?;
    let spec: ReturnLinkedExileToOwnerHandSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.ability_pair, "ability_pair", label)?;
    require_eq_u64(
        spec.attack_return_linked_exile_version,
        1,
        "attack_return_linked_exile_version",
        label,
    )?;
    if spec.card_types_any.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.card_types_any must be non-empty"
        )));
    }
    for ct in &spec.card_types_any {
        require_non_empty_str(ct, "card_types_any[]", label)?;
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. etb_or_attack_draw_exile_foretell
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbOrAttackDrawExileForetellInner {
    pub draw_count: u64,
    pub generic_reduction: u64,
    pub schema_version: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbOrAttackDrawExileForetellSpec {
    pub op: String,
    pub controller: String,
    pub etb_or_attack_draw_exile_foretell_v1: EtbOrAttackDrawExileForetellInner,
}

pub fn parse_etb_or_attack_draw_exile_foretell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbOrAttackDrawExileForetellSpec> {
    let label = "etb_or_attack_draw_exile_foretell";
    require_schema_v6(schema_version, label)?;
    let obj = expect_exact_object(node, ETB_OR_ATTACK_DRAW_EXILE_FORETELL_KEYS, label)?;
    let _inner = expect_exact_object(
        &obj["etb_or_attack_draw_exile_foretell_v1"],
        FORETELL_DRAW_INNER_KEYS,
        "etb_or_attack_draw_exile_foretell.etb_or_attack_draw_exile_foretell_v1",
    )?;
    let spec: EtbOrAttackDrawExileForetellSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.controller, "controller", label)?;
    let inner = &spec.etb_or_attack_draw_exile_foretell_v1;
    if inner.draw_count == 0 {
        return Err(LoweringError::native(format!(
            "{label}.draw_count must be >= 1"
        )));
    }
    require_eq_u64(inner.schema_version, 1, "inner.schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. exchange_text_boxes_duration
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangeTextBoxesDurationSpec {
    pub op: String,
    pub duration: String,
    pub left: String,
    pub mode: String,
    pub right: String,
    pub schema_version: u64,
}

pub fn parse_exchange_text_boxes_duration_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExchangeTextBoxesDurationSpec> {
    let label = "exchange_text_boxes_duration";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, EXCHANGE_TEXT_BOXES_KEYS, label)?;
    let spec: ExchangeTextBoxesDurationSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.duration, "duration", label)?;
    require_non_empty_str(&spec.left, "left", label)?;
    require_eq_str(&spec.mode, "exchange_boxes", "mode", label)?;
    require_non_empty_str(&spec.right, "right", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. choose_creature_mana_parity_exile
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureManaParityExileSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_choose_creature_mana_parity_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureManaParityExileSpec> {
    let label = "choose_creature_mana_parity_exile";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, CHOOSE_CREATURE_MANA_PARITY_KEYS, label)?;
    let spec: ChooseCreatureManaParityExileSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. turn_died_gy_batch_return
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnDiedGyBatchReturnInner {
    pub card_types: Vec<String>,
    pub controller: String,
    pub optional: bool,
    pub origin: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnDiedGyBatchReturnSpec {
    pub op: String,
    pub turn_died_gy_batch_return: TurnDiedGyBatchReturnInner,
    pub turn_died_gy_batch_return_version: u64,
}

pub fn parse_turn_died_gy_batch_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TurnDiedGyBatchReturnSpec> {
    let label = "turn_died_gy_batch_return";
    require_schema_v6(schema_version, label)?;
    let obj = expect_exact_object(node, TURN_DIED_GY_BATCH_RETURN_KEYS, label)?;
    let _inner = expect_exact_object(
        &obj["turn_died_gy_batch_return"],
        TURN_DIED_GY_INNER_KEYS,
        "turn_died_gy_batch_return.turn_died_gy_batch_return",
    )?;
    let spec: TurnDiedGyBatchReturnSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_eq_u64(
        spec.turn_died_gy_batch_return_version,
        1,
        "turn_died_gy_batch_return_version",
        label,
    )?;
    if spec.turn_died_gy_batch_return.card_types.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.card_types must be non-empty"
        )));
    }
    require_non_empty_str(
        &spec.turn_died_gy_batch_return.controller,
        "inner.controller",
        label,
    )?;
    require_eq_str(
        &spec.turn_died_gy_batch_return.origin,
        "battlefield",
        "inner.origin",
        label,
    )?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. put_counters_on_grouped_targets
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterGroupSpec {
    pub amount: u64,
    pub counter_name: String,
    pub group_id: String,
    pub target_type: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCountersOnGroupedTargetsSpec {
    pub op: String,
    pub etb_grouped_target_counters_version: u64,
    pub groups: Vec<CounterGroupSpec>,
}

pub fn parse_put_counters_on_grouped_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutCountersOnGroupedTargetsSpec> {
    let label = "put_counters_on_grouped_targets";
    require_schema_v6(schema_version, label)?;
    let obj = expect_exact_object(node, PUT_COUNTERS_GROUPED_KEYS, label)?;
    let groups_val = obj["groups"]
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label}.groups must be an array")))?;
    if groups_val.is_empty() {
        return Err(LoweringError::native(format!(
            "{label}.groups must be non-empty"
        )));
    }
    for (idx, g) in groups_val.iter().enumerate() {
        let g_label = format!("{label}.groups[{idx}]");
        let _g_obj = expect_exact_object(g, COUNTER_GROUP_INNER_KEYS, &g_label)?;
    }
    let spec: PutCountersOnGroupedTargetsSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_eq_u64(
        spec.etb_grouped_target_counters_version,
        1,
        "etb_grouped_target_counters_version",
        label,
    )?;
    for g in &spec.groups {
        if g.amount == 0 {
            return Err(LoweringError::native(format!(
                "{label}.groups[].amount must be >= 1"
            )));
        }
        require_non_empty_str(&g.counter_name, "groups[].counter_name", label)?;
        require_non_empty_str(&g.group_id, "groups[].group_id", label)?;
        require_non_empty_str(&g.target_type, "groups[].target_type", label)?;
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 9. search_cast_x_library_or_graveyard
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MaxManaValueCastXSpec {
    pub coefficient: u64,
    pub kind: String,
    pub schema_version: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCastXInnerSpec {
    pub maximum_mana_value: MaxManaValueCastXSpec,
    pub schema_version: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchCastXLibraryOrGraveyardSpec {
    pub op: String,
    pub player: String,
    pub search: SearchCastXInnerSpec,
}

pub fn parse_search_cast_x_library_or_graveyard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchCastXLibraryOrGraveyardSpec> {
    let label = "search_cast_x_library_or_graveyard";
    require_schema_v6(schema_version, label)?;
    let obj = expect_exact_object(node, SEARCH_CAST_X_LIB_OR_GY_KEYS, label)?;
    let search_obj = expect_exact_object(
        &obj["search"],
        SEARCH_CAST_X_INNER_KEYS,
        "search_cast_x_library_or_graveyard.search",
    )?;
    let _mv_obj = expect_exact_object(
        &search_obj["maximum_mana_value"],
        MAX_MV_CAST_X_KEYS,
        "search_cast_x_library_or_graveyard.search.maximum_mana_value",
    )?;
    let spec: SearchCastXLibraryOrGraveyardSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(
        spec.search.schema_version,
        1,
        "search.schema_version",
        label,
    )?;
    require_eq_str(
        &spec.search.maximum_mana_value.kind,
        "cast_x_effect_amount",
        "search.maximum_mana_value.kind",
        label,
    )?;
    require_eq_u64(
        spec.search.maximum_mana_value.schema_version,
        1,
        "search.maximum_mana_value.schema_version",
        label,
    )?;
    if spec.search.maximum_mana_value.coefficient == 0 {
        return Err(LoweringError::native(format!(
            "{label}.search.maximum_mana_value.coefficient must be >= 1"
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 10. opponent_life_loss_top_exile_choice
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentLifeLossTopExileChoiceSpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_opponent_life_loss_top_exile_choice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentLifeLossTopExileChoiceSpec> {
    let label = "opponent_life_loss_top_exile_choice";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, OPPONENT_LIFE_LOSS_TOP_EXILE_KEYS, label)?;
    let spec: OpponentLifeLossTopExileChoiceSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 11. cast_x_nonland_entry
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXNonlandEntrySpec {
    pub op: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_cast_x_nonland_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastXNonlandEntrySpec> {
    let label = "cast_x_nonland_entry";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, CAST_X_NONLAND_ENTRY_KEYS, label)?;
    let spec: CastXNonlandEntrySpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 12. reanimate_each_player_decayed_zombie
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateEachPlayerDecayedZombieSpec {
    pub op: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_reanimate_each_player_decayed_zombie_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateEachPlayerDecayedZombieSpec> {
    let label = "reanimate_each_player_decayed_zombie";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, REANIMATE_DECAYED_ZOMBIE_KEYS, label)?;
    let spec: ReanimateEachPlayerDecayedZombieSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.version, 1, "version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 13. optional_entry_tap_proliferate
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalEntryTapProliferateSpec {
    pub op: String,
    pub card: String,
    pub incarnation: String,
    pub player: String,
    pub version: u64,
}

pub fn parse_optional_entry_tap_proliferate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OptionalEntryTapProliferateSpec> {
    let label = "optional_entry_tap_proliferate";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, OPTIONAL_ENTRY_TAP_PROLIFERATE_KEYS, label)?;
    let spec: OptionalEntryTapProliferateSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.card, "card", label)?;
    require_non_empty_str(&spec.incarnation, "incarnation", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.version, 1, "version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 14. cloak_library_cards
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CloakLibraryCardsSpec {
    pub op: String,
    pub form: String,
    pub player: String,
    pub schema_version: u64,
}

pub fn parse_cloak_library_cards_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CloakLibraryCardsSpec> {
    let label = "cloak_library_cards";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, CLOAK_LIBRARY_CARDS_KEYS, label)?;
    let spec: CloakLibraryCardsSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_non_empty_str(&spec.form, "form", label)?;
    require_non_empty_str(&spec.player, "player", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 15. return_linked_death_copy_card
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnLinkedDeathCopyCardSpec {
    pub op: String,
    pub schema_version: u64,
}

pub fn parse_return_linked_death_copy_card_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnLinkedDeathCopyCardSpec> {
    let label = "return_linked_death_copy_card";
    require_schema_v6(schema_version, label)?;
    let _obj = expect_exact_object(node, RETURN_LINKED_DEATH_COPY_KEYS, label)?;
    let spec: ReturnLinkedDeathCopyCardSpec = deserialize_strict(node, label)?;
    require_eq_str(&spec.op, label, "op", label)?;
    require_eq_u64(spec.schema_version, 1, "schema_version", label)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_v6() {
        let node = json!({
            "op": "return_linked_death_copy_card",
            "schema_version": 1
        });
        assert!(parse_return_linked_death_copy_card_spec(5, &node).is_err());
        assert!(parse_return_linked_death_copy_card_spec(6, &node).is_ok());
    }

    #[test]
    fn parses_flat_singleton_specs() {
        let restrict = json!({
            "card": "$target.0",
            "op": "restrict_permanent_actions_until_next_turn",
            "schema_version": 1
        });
        assert!(parse_restrict_permanent_actions_until_next_turn_spec(6, &restrict).is_ok());

        let look_top = json!({
            "attack_look_top_power_version": 1,
            "destination": "battlefield",
            "op": "attack_look_top_power_permanent",
            "optional": true,
            "player": "$controller",
            "public_reveal": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        });
        assert!(parse_attack_look_top_power_permanent_spec(6, &look_top).is_ok());

        let exchange = json!({
            "duration": "until_source_battlefield_exit",
            "left": "$target.0",
            "mode": "exchange_boxes",
            "op": "exchange_text_boxes_duration",
            "right": "$target.1",
            "schema_version": 1
        });
        assert!(parse_exchange_text_boxes_duration_spec(6, &exchange).is_ok());

        let parity = json!({
            "op": "choose_creature_mana_parity_exile",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_choose_creature_mana_parity_exile_spec(6, &parity).is_ok());

        let cloak = json!({
            "form": "top_five_choose_two",
            "op": "cloak_library_cards",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_cloak_library_cards_spec(6, &cloak).is_ok());
    }

    #[test]
    fn parses_nested_singleton_specs() {
        let foretell = json!({
            "controller": "$controller",
            "etb_or_attack_draw_exile_foretell_v1": {
                "draw_count": 1,
                "generic_reduction": 2,
                "schema_version": 1
            },
            "op": "etb_or_attack_draw_exile_foretell"
        });
        assert!(parse_etb_or_attack_draw_exile_foretell_spec(6, &foretell).is_ok());

        let gy_batch = json!({
            "op": "turn_died_gy_batch_return",
            "turn_died_gy_batch_return": {
                "card_types": ["creature"],
                "controller": "$controller",
                "optional": true,
                "origin": "battlefield"
            },
            "turn_died_gy_batch_return_version": 1
        });
        assert!(parse_turn_died_gy_batch_return_spec(6, &gy_batch).is_ok());

        let grouped = json!({
            "etb_grouped_target_counters_version": 1,
            "groups": [
                {"amount": 1, "counter_name": "+1/+1", "group_id": "creatures", "target_type": "creature"},
                {"amount": 1, "counter_name": "charge", "group_id": "artifacts", "target_type": "artifact"}
            ],
            "op": "put_counters_on_grouped_targets"
        });
        assert!(parse_put_counters_on_grouped_targets_spec(6, &grouped).is_ok());

        let search_x = json!({
            "op": "search_cast_x_library_or_graveyard",
            "player": "$controller",
            "search": {
                "maximum_mana_value": {
                    "coefficient": 1,
                    "kind": "cast_x_effect_amount",
                    "schema_version": 1
                },
                "schema_version": 1
            }
        });
        assert!(parse_search_cast_x_library_or_graveyard_spec(6, &search_x).is_ok());
    }

    #[test]
    fn parses_remaining_singleton_specs() {
        let linked = json!({
            "ability_pair": "ability-exile:dd3121245e0245cd63d1eee3",
            "attack_return_linked_exile_version": 1,
            "card_types_any": ["instant", "sorcery"],
            "op": "return_linked_exile_to_owner_hand"
        });
        assert!(parse_return_linked_exile_to_owner_hand_spec(6, &linked).is_ok());

        let life_loss = json!({
            "op": "opponent_life_loss_top_exile_choice",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_opponent_life_loss_top_exile_choice_spec(6, &life_loss).is_ok());

        let cast_x = json!({
            "op": "cast_x_nonland_entry",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_cast_x_nonland_entry_spec(6, &cast_x).is_ok());

        let zombie = json!({
            "op": "reanimate_each_player_decayed_zombie",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_reanimate_each_player_decayed_zombie_spec(6, &zombie).is_ok());

        let proliferate = json!({
            "card": "$context.card",
            "incarnation": "$context.card_object_identity",
            "op": "optional_entry_tap_proliferate",
            "player": "$controller",
            "version": 1
        });
        assert!(parse_optional_entry_tap_proliferate_spec(6, &proliferate).is_ok());
    }

    #[test]
    fn rejects_unknown_and_missing_keys() {
        let extra = json!({
            "op": "cloak_library_cards",
            "form": "top_five_choose_two",
            "player": "$controller",
            "schema_version": 1,
            "extra": true
        });
        assert!(parse_cloak_library_cards_spec(6, &extra).is_err());

        let missing = json!({
            "op": "cloak_library_cards",
            "player": "$controller",
            "schema_version": 1
        });
        assert!(parse_cloak_library_cards_spec(6, &missing).is_err());

        let bad_group_amount = json!({
            "etb_grouped_target_counters_version": 1,
            "groups": [
                {"amount": 0, "counter_name": "charge", "group_id": "artifacts", "target_type": "artifact"}
            ],
            "op": "put_counters_on_grouped_targets"
        });
        assert!(parse_put_counters_on_grouped_targets_spec(6, &bad_group_amount).is_err());
    }
}
