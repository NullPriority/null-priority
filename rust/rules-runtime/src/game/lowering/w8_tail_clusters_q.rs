//! W8_HOOKLIST:
//! Additive Wave 8P zero-compile submodule covering the top 8 uncovered native
//! error clusters mined from `np_project_v6_wave7_final/results.jsonl` ranks
//! #1201..#1260 (excluding `lowered`/`blocked_upstream` and already-covered
//! wave 8 clusters), joined against `corpus_enriched_jsonl` (24/24 blocked
//! cards in window matched; 202 unique `blocked_native` cards across the full
//! `results.jsonl` with zero inter-cluster overlap; see
//! `w8_reports/w8p_05_tail_q.json`).
//!
//! Covered clusters (202 total `blocked_native` cards across `results.jsonl`):
//! 1. Rank #1202 (12 cards): `fixed-transmute-activation-v1` — hand transmute
//!    activation with `discard_source`, nonzero mana cost, and library `search`
//!    (`TransmuteHandActivationSpec`).
//! 2. Rank #1204 (1 card): `damage.dealt.controlled_power_seven_combat_player`
//!    (`grouped-powerful-combat-damage-untap-extra-first-v1`) — untap all
//!    controlled creatures + extra combat phase on first own combat
//!    (`PowerSevenCombatDamageUntapSpec`).
//! 3. Rank #1208 (92 cards): `fixed-counter-step-trigger-v1` — `step.begin`
//!    trigger placing counters gated by a `history_count_at_least` public-state
//!    condition (`CounterStepTriggerSpec`).
//! 4. Rank #1225 (4 cards): `choose_objects` with `player` field and
//!    `revealed_library_cast_by_mana_value` (`ChooseObjectsRevealedLibraryCastSpec`).
//! 5. Rank #1229 (80 cards): `fixed-resolution-characteristics-v2` —
//!    `apply_source_characteristics_until_end_of_turn` carrying the typed
//!    `characteristics` sub-object (`SourceCharacteristicsUntilEotSpec`).
//! 6. Rank #1238 (1 card): `place_controller_power_above_base_counters` opcode
//!    (`PlaceControllerPowerAboveBaseCountersSpec`).
//! 7. Rank #1242 (11 cards): `qualified-graveyard-exile-v1` — `zone.change`
//!    battlefield replacement handler `replacement.zone.graveyard-exile.v1`
//!    (`QualifiedGraveyardExileHandlerSpec`).
//! 8. Rank #1256 (1 card): `counter_stack_target` with
//!    `cast_reveal_mana_value_counter` (`CastRevealManaValueCounterSpec`).
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks
//! via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_tail_clusters_q;` alongside sibling `w8_*` modules.
//! 2. Rank #1202 (`fixed-transmute-activation-v1`): in hand-activation lowering
//!    when `ctx.schema_version >= 6` and capability `activation.transmute.hand`
//!    is declared, validate via
//!    `super::w8_tail_clusters_q::parse_transmute_hand_activation_spec(ctx.schema_version, node)`.
//! 3. Rank #1204 (`damage.dealt.controlled_power_seven_combat_player`): in
//!    triggered ability envelope dispatch when `ctx.schema_version >= 6`,
//!    validate via
//!    `super::w8_tail_clusters_q::parse_power_seven_combat_damage_untap_spec(ctx.schema_version, node)`.
//! 4. Rank #1208 (`fixed-counter-step-trigger-v1`): in `step.begin` trigger
//!    lowering when `ctx.schema_version >= 6`, validate via
//!    `super::w8_tail_clusters_q::parse_counter_step_trigger_spec(ctx.schema_version, node)`.
//! 5. Rank #1225 (`choose_objects` + `player`): in `choose_objects` lowering
//!    when `ctx.schema_version >= 6` and `player` +
//!    `revealed_library_cast_by_mana_value` are present, validate via
//!    `super::w8_tail_clusters_q::parse_choose_objects_revealed_library_cast_spec(ctx.schema_version, node)`.
//! 6. Rank #1229 (`fixed-resolution-characteristics-v2`): in
//!    `apply_source_characteristics_until_end_of_turn` lowering when
//!    `ctx.schema_version >= 6` and `characteristics` is present, validate via
//!    `super::w8_tail_clusters_q::parse_source_characteristics_until_eot_spec(ctx.schema_version, node)`.
//! 7. Rank #1238 (`place_controller_power_above_base_counters`): in
//!    `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    validate via
//!    `super::w8_tail_clusters_q::parse_place_controller_power_above_base_counters_spec(ctx.schema_version, node)`.
//! 8. Rank #1242 (`qualified-graveyard-exile-v1`): in `zone.change`
//!    replacement lowering when `ctx.schema_version >= 6` and
//!    `handler_id == "replacement.zone.graveyard-exile.v1"`, validate via
//!    `super::w8_tail_clusters_q::parse_qualified_graveyard_exile_handler_spec(ctx.schema_version, node)`.
//! 9. Rank #1256 (`cast_reveal_mana_value_counter`): in `counter_stack_target`
//!    lowering when `ctx.schema_version >= 6` and
//!    `cast_reveal_mana_value_counter` is present, validate via
//!    `super::w8_tail_clusters_q::parse_cast_reveal_mana_value_counter_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_TAIL_Q_SCHEMA_VERSION: u16 = 6;

const TRANSMUTE_ACTIVATION_EXACT_KEYS: &[&str] = &["costs", "effect_node"];
const TRANSMUTE_MANA_EXACT_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];
const TRANSMUTE_COSTS_EXACT_KEYS: &[&str] = &["discard_source", "mana", "text"];
const TRANSMUTE_SEARCH_EXACT_KEYS: &[&str] = &[
    "count",
    "destination",
    "op",
    "reveal",
    "selector",
    "shuffle_after",
    "zone",
];
const TRANSMUTE_COUNT_EXACT_KEYS: &[&str] = &["maximum", "minimum"];
const TRANSMUTE_SELECTOR_EXACT_KEYS: &[&str] = &["mana_value"];
const TRANSMUTE_MV_EXACT_KEYS: &[&str] = &["equal"];

const POWER_SEVEN_UNTAP_EXACT_KEYS: &[&str] = &["extra_combat_after_untap", "op", "tapped"];
const EXTRA_COMBAT_AFTER_UNTAP_EXACT_KEYS: &[&str] = &[
    "power_damage_controlled_untap_and_first_own_combat",
    "schema_version",
];

const COUNTER_STEP_TRIGGER_EXACT_KEYS: &[&str] = &["effect_node", "event_condition"];
const PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const HISTORY_COND_EXACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "history_query",
    "kind",
    "schema_version",
];
const HISTORY_QUERY_EXACT_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

const CHOOSE_OBJECTS_REVEALED_CAST_EXACT_KEYS: &[&str] = &[
    "op",
    "player",
    "revealed_library_cast_by_mana_value",
];

const SOURCE_CHARS_EOT_EXACT_KEYS: &[&str] = &[
    "card",
    "characteristics",
    "op",
    "schema_version",
];
const SOURCE_CHARS_INNER_EXACT_KEYS: &[&str] = &[
    "base_power",
    "base_toughness",
    "card_types",
    "colors",
    "creature_subtypes",
    "keywords",
    "remove_all_abilities",
    "retain_creature_subtypes",
    "retain_types",
    "schema_version",
];

const POWER_ABOVE_BASE_EXACT_KEYS: &[&str] = &["op", "schema_version"];

const QUALIFIED_GY_EXILE_EXACT_KEYS: &[&str] = &[
    "destination",
    "event",
    "handler_id",
    "schema_version",
    "subject",
];
const QUALIFIED_GY_EXILE_SUBJECT_EXACT_KEYS: &[&str] = &["schema_version", "scope"];

const CAST_REVEAL_MV_COUNTER_EXACT_KEYS: &[&str] = &[
    "cast_reveal_mana_value_counter",
    "op",
    "stack",
];
const CAST_REVEAL_MV_INNER_EXACT_KEYS: &[&str] = &["mana_value", "schema_version"];

/// Checks that `obj` contains every key in `expected` and no extra keys.
fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    if obj.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| obj.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, context: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_TAIL_Q_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{context} requires schema_version >= {MIN_W8_TAIL_Q_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, context: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{context} must be a JSON object")))
}

fn require_exact_keys(
    obj: &Map<String, Value>,
    expected: &[&str],
    context: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(obj, expected) {
        let mut actual: Vec<&str> = obj.keys().map(String::as_str).collect();
        actual.sort_unstable();
        let mut want: Vec<&str> = expected.to_vec();
        want.sort_unstable();
        return Err(LoweringError::native(format!(
            "{context} exact-key mismatch: got {actual:?}, expected {want:?}"
        )));
    }
    Ok(())
}

fn deserialize_strict<T: for<'de> Deserialize<'de>>(
    value: &Value,
    context: &str,
) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{context} failed strict decode: {err}")))
}

// ---------------------------------------------------------------------------
// 1. Rank #1202: fixed-transmute-activation-v1
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteManaCostSpec {
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "W")]
    pub w: u32,
}

impl TransmuteManaCostSpec {
    pub fn total_mana(&self) -> u32 {
        self.b + self.c + self.g + self.generic + self.r + self.u + self.w
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteCostSpec {
    pub discard_source: bool,
    pub mana: TransmuteManaCostSpec,
    pub text: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteCountSpec {
    pub minimum: u32,
    pub maximum: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteManaValueMatchSpec {
    pub equal: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteSelectorSpec {
    pub mana_value: TransmuteManaValueMatchSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteSearchEffectSpec {
    pub op: String,
    pub zone: String,
    pub destination: String,
    pub count: TransmuteCountSpec,
    pub reveal: bool,
    pub shuffle_after: bool,
    pub selector: TransmuteSelectorSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransmuteHandActivationSpec {
    pub costs: TransmuteCostSpec,
    pub effect_node: TransmuteSearchEffectSpec,
}

pub fn parse_transmute_hand_activation_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TransmuteHandActivationSpec> {
    ensure_schema_v6(schema_version, "fixed-transmute-activation-v1")?;
    let root = expect_object(value, "fixed-transmute-activation-v1")?;
    require_exact_keys(root, TRANSMUTE_ACTIVATION_EXACT_KEYS, "fixed-transmute-activation-v1")?;

    let costs_obj = expect_object(&root["costs"], "fixed-transmute-activation-v1.costs")?;
    require_exact_keys(
        costs_obj,
        TRANSMUTE_COSTS_EXACT_KEYS,
        "fixed-transmute-activation-v1.costs",
    )?;
    let mana_obj = expect_object(&costs_obj["mana"], "fixed-transmute-activation-v1.costs.mana")?;
    require_exact_keys(
        mana_obj,
        TRANSMUTE_MANA_EXACT_KEYS,
        "fixed-transmute-activation-v1.costs.mana",
    )?;

    let effect_obj = expect_object(
        &root["effect_node"],
        "fixed-transmute-activation-v1.effect_node",
    )?;
    require_exact_keys(
        effect_obj,
        TRANSMUTE_SEARCH_EXACT_KEYS,
        "fixed-transmute-activation-v1.effect_node",
    )?;
    let count_obj = expect_object(
        &effect_obj["count"],
        "fixed-transmute-activation-v1.effect_node.count",
    )?;
    require_exact_keys(
        count_obj,
        TRANSMUTE_COUNT_EXACT_KEYS,
        "fixed-transmute-activation-v1.effect_node.count",
    )?;
    let selector_obj = expect_object(
        &effect_obj["selector"],
        "fixed-transmute-activation-v1.effect_node.selector",
    )?;
    require_exact_keys(
        selector_obj,
        TRANSMUTE_SELECTOR_EXACT_KEYS,
        "fixed-transmute-activation-v1.effect_node.selector",
    )?;
    let mv_obj = expect_object(
        &selector_obj["mana_value"],
        "fixed-transmute-activation-v1.effect_node.selector.mana_value",
    )?;
    require_exact_keys(
        mv_obj,
        TRANSMUTE_MV_EXACT_KEYS,
        "fixed-transmute-activation-v1.effect_node.selector.mana_value",
    )?;

    let spec: TransmuteHandActivationSpec =
        deserialize_strict(value, "fixed-transmute-activation-v1")?;
    if !spec.costs.discard_source {
        return Err(LoweringError::native(
            "fixed-transmute-activation-v1 requires discard_source = true",
        ));
    }
    if spec.costs.mana.total_mana() == 0 {
        return Err(LoweringError::native(
            "fixed-transmute-activation-v1 requires a nonzero mana cost",
        ));
    }
    if spec.effect_node.op != "search"
        || spec.effect_node.zone != "library"
        || spec.effect_node.destination != "hand"
        || !spec.effect_node.reveal
        || !spec.effect_node.shuffle_after
    {
        return Err(LoweringError::native(
            "fixed-transmute-activation-v1 requires search library -> hand with reveal and shuffle_after",
        ));
    }
    if spec.effect_node.count.minimum != 1 || spec.effect_node.count.maximum != 1 {
        return Err(LoweringError::native(
            "fixed-transmute-activation-v1 requires count { minimum: 1, maximum: 1 }",
        ));
    }
    if spec.effect_node.selector.mana_value.equal != "$source.discarded_mana_value" {
        return Err(LoweringError::native(
            "fixed-transmute-activation-v1 requires selector.mana_value.equal == \"$source.discarded_mana_value\"",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 2. Rank #1204: damage.dealt.controlled_power_seven_combat_player
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraCombatAfterUntapSpec {
    pub power_damage_controlled_untap_and_first_own_combat: bool,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PowerSevenCombatDamageUntapSpec {
    pub op: String,
    pub tapped: bool,
    pub extra_combat_after_untap: ExtraCombatAfterUntapSpec,
}

pub fn parse_power_seven_combat_damage_untap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PowerSevenCombatDamageUntapSpec> {
    ensure_schema_v6(
        schema_version,
        "damage.dealt.controlled_power_seven_combat_player",
    )?;
    let root = expect_object(value, "power_seven_combat_damage_untap")?;
    require_exact_keys(
        root,
        POWER_SEVEN_UNTAP_EXACT_KEYS,
        "power_seven_combat_damage_untap",
    )?;
    let inner = expect_object(
        &root["extra_combat_after_untap"],
        "power_seven_combat_damage_untap.extra_combat_after_untap",
    )?;
    require_exact_keys(
        inner,
        EXTRA_COMBAT_AFTER_UNTAP_EXACT_KEYS,
        "power_seven_combat_damage_untap.extra_combat_after_untap",
    )?;

    let spec: PowerSevenCombatDamageUntapSpec =
        deserialize_strict(value, "power_seven_combat_damage_untap")?;
    if spec.op != "set_public_tap_state" || spec.tapped {
        return Err(LoweringError::native(
            "power_seven_combat_damage_untap requires op=\"set_public_tap_state\" and tapped=false",
        ));
    }
    if !spec
        .extra_combat_after_untap
        .power_damage_controlled_untap_and_first_own_combat
    {
        return Err(LoweringError::native(
            "power_seven_combat_damage_untap requires power_damage_controlled_untap_and_first_own_combat=true",
        ));
    }
    if spec.extra_combat_after_untap.schema_version < 10 {
        return Err(LoweringError::native(format!(
            "power_seven_combat_damage_untap requires extra_combat_after_untap.schema_version >= 10, got {}",
            spec.extra_combat_after_untap.schema_version
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 3. Rank #1208: fixed-counter-step-trigger-v1
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersEffectSpec {
    pub op: String,
    pub card: String,
    pub counter: String,
    pub amount: u32,
    pub source: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HistoryQuerySpec {
    pub event: String,
    pub excluded_types: Vec<String>,
    pub reduction: String,
    pub relation: String,
    pub schema_version: u32,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HistoryCountAtLeastSpec {
    pub amount: u32,
    pub counter_name: Option<String>,
    pub history_query: HistoryQuerySpec,
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStepTriggerSpec {
    pub effect_node: PlaceCountersEffectSpec,
    pub event_condition: HistoryCountAtLeastSpec,
}

pub fn parse_counter_step_trigger_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterStepTriggerSpec> {
    ensure_schema_v6(schema_version, "fixed-counter-step-trigger-v1")?;
    let root = expect_object(value, "fixed-counter-step-trigger-v1")?;
    require_exact_keys(
        root,
        COUNTER_STEP_TRIGGER_EXACT_KEYS,
        "fixed-counter-step-trigger-v1",
    )?;
    let effect_obj = expect_object(
        &root["effect_node"],
        "fixed-counter-step-trigger-v1.effect_node",
    )?;
    require_exact_keys(
        effect_obj,
        PLACE_COUNTERS_EXACT_KEYS,
        "fixed-counter-step-trigger-v1.effect_node",
    )?;
    let cond_obj = expect_object(
        &root["event_condition"],
        "fixed-counter-step-trigger-v1.event_condition",
    )?;
    require_exact_keys(
        cond_obj,
        HISTORY_COND_EXACT_KEYS,
        "fixed-counter-step-trigger-v1.event_condition",
    )?;
    let query_obj = expect_object(
        &cond_obj["history_query"],
        "fixed-counter-step-trigger-v1.event_condition.history_query",
    )?;
    require_exact_keys(
        query_obj,
        HISTORY_QUERY_EXACT_KEYS,
        "fixed-counter-step-trigger-v1.event_condition.history_query",
    )?;

    let spec: CounterStepTriggerSpec =
        deserialize_strict(value, "fixed-counter-step-trigger-v1")?;
    if spec.effect_node.op != "place_counters" || spec.effect_node.amount == 0 {
        return Err(LoweringError::native(
            "fixed-counter-step-trigger-v1 requires op=\"place_counters\" and amount >= 1",
        ));
    }
    if spec.event_condition.kind != "history_count_at_least"
        || spec.event_condition.schema_version < 8
    {
        return Err(LoweringError::native(
            "fixed-counter-step-trigger-v1 requires kind=\"history_count_at_least\" and schema_version >= 8",
        ));
    }
    if spec.event_condition.amount == 0
        || spec.event_condition.history_query.event.is_empty()
        || spec.event_condition.history_query.reduction != "count"
    {
        return Err(LoweringError::native(
            "fixed-counter-step-trigger-v1 requires nonzero amount, non-empty history event, and reduction=\"count\"",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 4. Rank #1225: choose_objects with player + revealed_library_cast_by_mana_value
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsRevealedLibraryCastSpec {
    pub op: String,
    pub player: String,
    pub revealed_library_cast_by_mana_value: u32,
}

pub fn parse_choose_objects_revealed_library_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseObjectsRevealedLibraryCastSpec> {
    ensure_schema_v6(
        schema_version,
        "choose_objects.revealed_library_cast_by_mana_value",
    )?;
    let root = expect_object(value, "choose_objects.revealed_library_cast_by_mana_value")?;
    require_exact_keys(
        root,
        CHOOSE_OBJECTS_REVEALED_CAST_EXACT_KEYS,
        "choose_objects.revealed_library_cast_by_mana_value",
    )?;

    let spec: ChooseObjectsRevealedLibraryCastSpec = deserialize_strict(
        value,
        "choose_objects.revealed_library_cast_by_mana_value",
    )?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(
            "choose_objects.revealed_library_cast_by_mana_value requires op=\"choose_objects\"",
        ));
    }
    if !spec.player.starts_with('$') {
        return Err(LoweringError::native(
            "choose_objects.revealed_library_cast_by_mana_value requires a ref player binding (starting with '$')",
        ));
    }
    if spec.revealed_library_cast_by_mana_value == 0 {
        return Err(LoweringError::native(
            "choose_objects.revealed_library_cast_by_mana_value version must be >= 1",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 5. Rank #1229: fixed-resolution-characteristics-v2
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCharacteristicsPayloadSpec {
    pub base_power: Option<i32>,
    pub base_toughness: Option<i32>,
    pub card_types: Vec<String>,
    pub colors: Option<Vec<String>>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<String>,
    pub remove_all_abilities: bool,
    pub retain_creature_subtypes: bool,
    pub retain_types: bool,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCharacteristicsUntilEotSpec {
    pub op: String,
    pub card: String,
    pub schema_version: u32,
    pub characteristics: SourceCharacteristicsPayloadSpec,
}

pub fn parse_source_characteristics_until_eot_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SourceCharacteristicsUntilEotSpec> {
    ensure_schema_v6(schema_version, "fixed-resolution-characteristics-v2")?;
    let root = expect_object(value, "fixed-resolution-characteristics-v2")?;
    require_exact_keys(
        root,
        SOURCE_CHARS_EOT_EXACT_KEYS,
        "fixed-resolution-characteristics-v2",
    )?;
    let inner = expect_object(
        &root["characteristics"],
        "fixed-resolution-characteristics-v2.characteristics",
    )?;
    require_exact_keys(
        inner,
        SOURCE_CHARS_INNER_EXACT_KEYS,
        "fixed-resolution-characteristics-v2.characteristics",
    )?;

    let spec: SourceCharacteristicsUntilEotSpec =
        deserialize_strict(value, "fixed-resolution-characteristics-v2")?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(
            "fixed-resolution-characteristics-v2 requires op=\"apply_source_characteristics_until_end_of_turn\"",
        ));
    }
    if spec.card != "$source.zone_object" {
        return Err(LoweringError::native(
            "fixed-resolution-characteristics-v2 requires card == \"$source.zone_object\"",
        ));
    }
    if spec.schema_version < 2 || spec.characteristics.schema_version < 2 {
        return Err(LoweringError::native(
            "fixed-resolution-characteristics-v2 requires outer and inner schema_version >= 2",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 6. Rank #1238: place_controller_power_above_base_counters
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceControllerPowerAboveBaseCountersSpec {
    pub op: String,
    pub schema_version: u32,
}

pub fn parse_place_controller_power_above_base_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceControllerPowerAboveBaseCountersSpec> {
    ensure_schema_v6(
        schema_version,
        "place_controller_power_above_base_counters",
    )?;
    let root = expect_object(value, "place_controller_power_above_base_counters")?;
    require_exact_keys(
        root,
        POWER_ABOVE_BASE_EXACT_KEYS,
        "place_controller_power_above_base_counters",
    )?;

    let spec: PlaceControllerPowerAboveBaseCountersSpec =
        deserialize_strict(value, "place_controller_power_above_base_counters")?;
    if spec.op != "place_controller_power_above_base_counters" || spec.schema_version < 1 {
        return Err(LoweringError::native(
            "place_controller_power_above_base_counters requires matching op and schema_version >= 1",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 7. Rank #1242: qualified-graveyard-exile-v1
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedGraveyardExileSubjectSpec {
    pub schema_version: u32,
    pub scope: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedGraveyardExileHandlerSpec {
    pub destination: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u32,
    pub subject: QualifiedGraveyardExileSubjectSpec,
}

pub fn parse_qualified_graveyard_exile_handler_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<QualifiedGraveyardExileHandlerSpec> {
    ensure_schema_v6(schema_version, "qualified-graveyard-exile-v1")?;
    let root = expect_object(value, "qualified-graveyard-exile-v1")?;
    require_exact_keys(
        root,
        QUALIFIED_GY_EXILE_EXACT_KEYS,
        "qualified-graveyard-exile-v1",
    )?;
    let subject = expect_object(
        &root["subject"],
        "qualified-graveyard-exile-v1.subject",
    )?;
    require_exact_keys(
        subject,
        QUALIFIED_GY_EXILE_SUBJECT_EXACT_KEYS,
        "qualified-graveyard-exile-v1.subject",
    )?;

    let spec: QualifiedGraveyardExileHandlerSpec =
        deserialize_strict(value, "qualified-graveyard-exile-v1")?;
    if spec.handler_id != "replacement.zone.graveyard-exile.v1"
        || spec.event != "zone.change"
        || spec.destination != "exile"
    {
        return Err(LoweringError::native(
            "qualified-graveyard-exile-v1 requires handler_id=\"replacement.zone.graveyard-exile.v1\", event=\"zone.change\", destination=\"exile\"",
        ));
    }
    if spec.subject.schema_version < 1 || spec.subject.scope.is_empty() {
        return Err(LoweringError::native(
            "qualified-graveyard-exile-v1 requires subject.schema_version >= 1 and non-empty scope",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// 8. Rank #1256: cast_reveal_mana_value_counter
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastRevealManaValueInnerSpec {
    pub mana_value: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastRevealManaValueCounterSpec {
    pub op: String,
    pub stack: String,
    pub cast_reveal_mana_value_counter: CastRevealManaValueInnerSpec,
}

pub fn parse_cast_reveal_mana_value_counter_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastRevealManaValueCounterSpec> {
    ensure_schema_v6(schema_version, "cast_reveal_mana_value_counter")?;
    let root = expect_object(value, "cast_reveal_mana_value_counter")?;
    require_exact_keys(
        root,
        CAST_REVEAL_MV_COUNTER_EXACT_KEYS,
        "cast_reveal_mana_value_counter",
    )?;
    let inner = expect_object(
        &root["cast_reveal_mana_value_counter"],
        "cast_reveal_mana_value_counter.cast_reveal_mana_value_counter",
    )?;
    require_exact_keys(
        inner,
        CAST_REVEAL_MV_INNER_EXACT_KEYS,
        "cast_reveal_mana_value_counter.cast_reveal_mana_value_counter",
    )?;

    let spec: CastRevealManaValueCounterSpec =
        deserialize_strict(value, "cast_reveal_mana_value_counter")?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(
            "cast_reveal_mana_value_counter requires op=\"counter_stack_target\"",
        ));
    }
    if spec.stack != "$context.stack" {
        return Err(LoweringError::native(
            "cast_reveal_mana_value_counter requires stack == \"$context.stack\"",
        ));
    }
    if spec.cast_reveal_mana_value_counter.mana_value != "$context.mana_value"
        || spec.cast_reveal_mana_value_counter.schema_version < 1
    {
        return Err(LoweringError::native(
            "cast_reveal_mana_value_counter requires mana_value == \"$context.mana_value\" and schema_version >= 1",
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5 tests covering all 8 clusters + negative paths)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_transmute_hand_activation_and_rejects_zero_mana_or_v5() {
        let valid = json!({
            "costs": {
                "discard_source": true,
                "mana": { "B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 2, "W": 0 },
                "text": "{1}{U}{U}"
            },
            "effect_node": {
                "op": "search",
                "zone": "library",
                "destination": "hand",
                "count": { "minimum": 1, "maximum": 1 },
                "reveal": true,
                "shuffle_after": true,
                "selector": { "mana_value": { "equal": "$source.discarded_mana_value" } }
            }
        });
        let parsed = parse_transmute_hand_activation_spec(6, &valid).expect("transmute ok");
        assert_eq!(parsed.costs.mana.total_mana(), 3);
        assert!(parse_transmute_hand_activation_spec(5, &valid).is_err());

        let zero_mana = json!({
            "costs": {
                "discard_source": true,
                "mana": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0 },
                "text": "{0}"
            },
            "effect_node": valid["effect_node"]
        });
        assert!(parse_transmute_hand_activation_spec(6, &zero_mana).is_err());
    }

    #[test]
    fn parses_power_seven_untap_and_counter_step_trigger() {
        let untap = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "power_damage_controlled_untap_and_first_own_combat": true,
                "schema_version": 10
            }
        });
        let parsed_untap =
            parse_power_seven_combat_damage_untap_spec(6, &untap).expect("untap spec ok");
        assert_eq!(parsed_untap.extra_combat_after_untap.schema_version, 10);

        let step = json!({
            "effect_node": {
                "op": "place_counters",
                "card": "$source.zone_object",
                "counter": "+1/+1",
                "amount": 1,
                "source": "$source"
            },
            "event_condition": {
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "permanent_arrived_graveyard",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": ["artifact", "creature"]
                },
                "kind": "history_count_at_least",
                "schema_version": 8
            }
        });
        let parsed_step = parse_counter_step_trigger_spec(6, &step).expect("step trigger ok");
        assert_eq!(parsed_step.effect_node.amount, 1);
        assert_eq!(parsed_step.event_condition.history_query.types_any.len(), 2);
    }

    #[test]
    fn parses_choose_objects_revealed_cast_and_source_characteristics() {
        let choose = json!({
            "op": "choose_objects",
            "player": "$controller",
            "revealed_library_cast_by_mana_value": 2
        });
        let parsed_choose =
            parse_choose_objects_revealed_library_cast_spec(6, &choose).expect("choose ok");
        assert_eq!(parsed_choose.revealed_library_cast_by_mana_value, 2);

        let chars = json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "schema_version": 2,
            "characteristics": {
                "base_power": 5,
                "base_toughness": 3,
                "card_types": ["Creature"],
                "colors": null,
                "creature_subtypes": ["Werewolf"],
                "keywords": ["Trample"],
                "remove_all_abilities": false,
                "retain_creature_subtypes": false,
                "retain_types": true,
                "schema_version": 2
            }
        });
        let parsed_chars =
            parse_source_characteristics_until_eot_spec(6, &chars).expect("chars ok");
        assert_eq!(parsed_chars.characteristics.base_power, Some(5));
        assert_eq!(parsed_chars.characteristics.base_toughness, Some(3));
    }

    #[test]
    fn parses_power_above_base_and_qualified_graveyard_exile() {
        let above = json!({
            "op": "place_controller_power_above_base_counters",
            "schema_version": 1
        });
        let parsed_above =
            parse_place_controller_power_above_base_counters_spec(6, &above).expect("above ok");
        assert_eq!(parsed_above.schema_version, 1);

        let gy_exile = json!({
            "destination": "exile",
            "event": "zone.change",
            "handler_id": "replacement.zone.graveyard-exile.v1",
            "schema_version": 1,
            "subject": {
                "schema_version": 1,
                "scope": "card_or_token"
            }
        });
        let parsed_gy =
            parse_qualified_graveyard_exile_handler_spec(6, &gy_exile).expect("gy exile ok");
        assert_eq!(parsed_gy.subject.scope, "card_or_token");
    }

    #[test]
    fn parses_cast_reveal_mv_counter_and_rejects_extra_keys() {
        let counter = json!({
            "op": "counter_stack_target",
            "stack": "$context.stack",
            "cast_reveal_mana_value_counter": {
                "mana_value": "$context.mana_value",
                "schema_version": 1
            }
        });
        let parsed =
            parse_cast_reveal_mana_value_counter_spec(6, &counter).expect("counter ok");
        assert_eq!(parsed.cast_reveal_mana_value_counter.mana_value, "$context.mana_value");

        let extra = json!({
            "op": "counter_stack_target",
            "stack": "$context.stack",
            "unexpected": true,
            "cast_reveal_mana_value_counter": {
                "mana_value": "$context.mana_value",
                "schema_version": 1
            }
        });
        assert!(parse_cast_reveal_mana_value_counter_spec(6, &extra).is_err());
    }
}
