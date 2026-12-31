//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule providing strict closed typed specs,
//! exact-key validators, `schema_version >= 6` gating, and focused unit tests for
//! the two cycling-boundary lowering diagnostics:
//!
//! Corpus audit (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//! - Reason 1: `"card.cycled.self trigger requires a dedicated cycling trigger event"`
//!     * results.jsonl: 50 distinct cards (`blocked_native`: 50, `active_zone`: `"hand"`,
//!       `handlers`: `[]`, `event_condition`: `null`, `destination`: `null`,
//!       `semantic_schema_version`: 3, `version`: 1).
//!     * Templates:
//!       - `fixed-typed-effect-public-cycle-trigger-v1` (40 cards: 18 `offer_optional_effect`,
//!         5 `modify_all_matching_permanents_until_end_of_turn`, 2 `destroy_all`,
//!         2 `modify_stats_until_end_of_turn`, 2 `create_token`, 11 singletons).
//!       - `fixed-counter-public-cycle-trigger-v1` (6 cards: 5 keyword counter `place_counters`,
//!         1 `place_counters_on_targets` + `apply_source_characteristics_until_end_of_turn`).
//!       - `fixed-counter-public-cycle-trigger-optional-v1` (2 cards: `offer_optional_counter_placement`).
//!       - `self-cycled-announced-x-shark-token-v1` (1 card: `cycling_x_token_version: 1`).
//!       - `self-cycled-announced-x-pilot-tokens-v1` (1 card: `cycling_x_token_version: 2`).
//! - Reason 2: `"only fixed ordinary Cycling from the payer's hand is supported"`
//!     * results.jsonl: 51 distinct cards (`blocked_native`: 39, `blocked_upstream`: 12,
//!       0 overlap with Reason 1, all `active_zone`: `"hand"`, all hit the `lower_cycling`
//!       fallthrough at `activations.rs:4095`).
//!     * Templates / handler families:
//!       - `fixed-ninjutsu-activation-v1` (38 cards: 26 `blocked_native`, 12 `blocked_upstream`;
//!         `ability.activated.ninjutsu.v1`, `commander: false`, `effect_ops: ["ninjutsu_entry"]`).
//!       - `fixed-commander-ninjutsu-activation-v1` (1 card: `blocked_native`;
//!         `ability.activated.ninjutsu.v1`, `commander: true`, `effect_ops: ["ninjutsu_entry"]`).
//!       - `fixed-reinforce-activation-v1` (9 cards: `blocked_native`;
//!         `ability.activated.fixed-counter-keyword.v1`, `mechanic: "reinforce"`, `amount` in 1..=3;
//!         cross-reference `w8_kindred_ext.rs:452` for kindred card *Hunting Triad*).
//!       - `activated-mana-hand-exile-source-v6` (2 cards: `blocked_native`;
//!         `ability.activated.mana.hand-exile-source.v6`, `schema_version: 6`, `effect_ops: []`).
//!       - `activated-revealed-hand-land-entry-v1` (1 card: `blocked_native`;
//!         `ability.activated.self-zone-move.v1`, `move.schema_version: 4`, `source_form: "land"`).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_cycling_ext;
//!    ```
//!
//! 2. Hook site for Reason 1 in `rust/rules-runtime/src/game/lowering/triggers.rs` (~line 184):
//!    - Existing fail-closed gate:
//!      `if matches!(ability.event.as_str(), "card.cycled" | "card.cycled.self")`
//!    - Validate envelope via `w8_cycling_ext::validate_card_cycled_self_envelope(...)` and
//!      specialized bodies via `parse_cycling_x_token_spec` / `parse_optional_counter_placement_spec`.
//!
//! 3. Hook sites for Reason 2 in `rust/rules-runtime/src/game/lowering/activations.rs`:
//!    - `lower_cycling` definition: line 3392 (diagnostic at line 3406).
//!    - Call site 1 (ordinary cycling / pre-v6): line 4036.
//!    - Call site 2 (v6+ non-cycling hand activation fallthrough): line 4095.
//!      Before falling through to `lower_cycling`, classify the handler via
//!      `w8_cycling_ext::parse_hand_activation_fallthrough(schema_version, handlers)` so each
//!      non-cycling hand activation family routes to its own typed lowering path (or fails closed
//!      with a family-specific diagnostic instead of the misleading ordinary-Cycling message).
//!
//! 4. Runtime unlocks required outside this standalone submodule:
//!    - Dedicated `Timing::Cycled` / cycling trigger event separate from `Timing::Discard` so
//!      cycling triggers never double-trigger on ordinary discards (CR 702.29a).
//!    - Announced-X cycling payment capture for `cycling_x_token_version` 1 and 2.
//!    - Dedicated hand-activation runtime paths for Ninjutsu / Commander Ninjutsu
//!      (unblocked-attacker return cost + tapped-and-attacking entry), Reinforce (discard-self +
//!      targeted `+1/+1` counters), hand-exile mana ability (`exile_source_from_hand`), and
//!      revealed-hand land entry (`self_zone_move` from hand to battlefield).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Schema & handler constants
// ---------------------------------------------------------------------------

pub const MIN_CYCLING_EXT_SCHEMA_VERSION: u16 = 6;

pub const EVENT_CARD_CYCLED_SELF: &str = "card.cycled.self";
pub const EVENT_ACTIVATE: &str = "activate";
pub const ZONE_HAND: &str = "hand";
pub const ZONE_BATTLEFIELD: &str = "battlefield";

pub const CAP_TRIGGER_PUBLIC_ACTION: &str = "trigger.event.normalized_public_action";
pub const CAP_TRIGGER_APNAP: &str = "trigger.placement.apnap";

pub const TPL_CYCLE_TYPED_EFFECT: &str = "fixed-typed-effect-public-cycle-trigger-v1";
pub const TPL_CYCLE_COUNTER: &str = "fixed-counter-public-cycle-trigger-v1";
pub const TPL_CYCLE_COUNTER_OPTIONAL: &str = "fixed-counter-public-cycle-trigger-optional-v1";
pub const TPL_CYCLE_X_SHARK_TOKEN: &str = "self-cycled-announced-x-shark-token-v1";
pub const TPL_CYCLE_X_PILOT_TOKENS: &str = "self-cycled-announced-x-pilot-tokens-v1";

pub const HANDLER_NINJUTSU: &str = "ability.activated.ninjutsu.v1";
pub const HANDLER_FIXED_COUNTER_KEYWORD: &str = "ability.activated.fixed-counter-keyword.v1";
pub const HANDLER_HAND_EXILE_MANA_V6: &str = "ability.activated.mana.hand-exile-source.v6";
pub const HANDLER_SELF_ZONE_MOVE: &str = "ability.activated.self-zone-move.v1";

pub const OP_CREATE_TOKEN: &str = "create_token";
pub const OP_OFFER_OPTIONAL_COUNTER_PLACEMENT: &str = "offer_optional_counter_placement";
pub const OP_PLACE_COUNTERS: &str = "place_counters";

const MANA_VECTOR_KEYS: &[&str] = &["W", "U", "B", "R", "G", "C", "GENERIC"];
const MANA_BUNDLE_KEYS: &[&str] = &["W", "U", "B", "R", "G", "C"];

const NINJUTSU_ENVELOPE_KEYS: &[&str] = &[
    "ability",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];
const NINJUTSU_ABILITY_KEYS: &[&str] = &[
    "ability_id",
    "commander",
    "cost_text",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];

const REINFORCE_ENVELOPE_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REINFORCE_ABILITY_KEYS: &[&str] = &[
    "ability_id",
    "amount",
    "cost_text",
    "line_index",
    "mana_cost",
    "mechanic",
    "oracle_line",
];

const HAND_EXILE_MANA_ENVELOPE_KEYS: &[&str] =
    &["ability", "event", "handler_id", "schema_version"];
const HAND_EXILE_MANA_ABILITY_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "exile_source_from_hand",
    "life_payment",
    "line_index",
    "mana_cost",
    "modes",
    "oracle_line",
    "sacrifice_source",
    "tap_source",
];
const HAND_EXILE_MANA_MODE_KEYS: &[&str] = &["bundle"];

const SELF_ZONE_MOVE_ENVELOPE_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "move",
    "requires_complete_card_program",
    "schema_version",
];
const SELF_ZONE_MOVE_INNER_KEYS: &[&str] = &[
    "ability",
    "destination",
    "origin",
    "requires_complete_card_program",
    "schema_version",
    "source_form",
    "tapped",
];

const CYCLING_X_TOKEN_KEYS: &[&str] = &["cycling_x_token_version", "op"];
const OPTIONAL_COUNTER_PLACEMENT_KEYS: &[&str] = &["effect", "op", "player"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];

// ---------------------------------------------------------------------------
// Strict local helpers
// ---------------------------------------------------------------------------

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_CYCLING_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_CYCLING_EXT_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let exact = map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key));
    if !exact {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_eq_str<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    expected: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let raw = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing field `{key}`")))?;
    let val = exact_str(raw, &format!("{label}.{key}"))?;
    if val != expected {
        return Err(LoweringError::native(format!(
            "{label}.{key} expected `{expected}`, got `{val}`"
        )));
    }
    Ok(val)
}

fn require_nonempty_field(
    map: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<String> {
    let raw = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing field `{key}`")))?;
    exact_nonempty_str(raw, &format!("{label}.{key}")).map(str::to_owned)
}

fn require_bool_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    let raw = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing field `{key}`")))?;
    exact_bool(raw, &format!("{label}.{key}"))
}

fn require_u32_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing field `{key}`")))?;
    exact_u32(raw, &format!("{label}.{key}"))
}

fn require_u16_field(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    let raw = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing field `{key}`")))?;
    exact_u16(raw, &format!("{label}.{key}"))
}

// ---------------------------------------------------------------------------
// Shared mana structs
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaVectorSpec {
    #[serde(rename = "W")]
    pub w: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "C")]
    pub c: u32,
    #[serde(rename = "GENERIC")]
    pub generic: u32,
}

impl ManaVectorSpec {
    pub fn is_zero(&self) -> bool {
        self.w == 0
            && self.u == 0
            && self.b == 0
            && self.r == 0
            && self.g == 0
            && self.c == 0
            && self.generic == 0
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaBundleSpec {
    #[serde(rename = "W")]
    pub w: u32,
    #[serde(rename = "U")]
    pub u: u32,
    #[serde(rename = "B")]
    pub b: u32,
    #[serde(rename = "R")]
    pub r: u32,
    #[serde(rename = "G")]
    pub g: u32,
    #[serde(rename = "C")]
    pub c: u32,
}

impl ManaBundleSpec {
    pub fn total(&self) -> u32 {
        self.w
            .saturating_add(self.u)
            .saturating_add(self.b)
            .saturating_add(self.r)
            .saturating_add(self.g)
            .saturating_add(self.c)
    }
}

pub fn parse_mana_vector(value: &Value, label: &str) -> LoweringResult<ManaVectorSpec> {
    let map = require_object(value, label)?;
    require_exact_map_keys(map, MANA_VECTOR_KEYS, label)?;
    Ok(ManaVectorSpec {
        w: require_u32_field(map, "W", label)?,
        u: require_u32_field(map, "U", label)?,
        b: require_u32_field(map, "B", label)?,
        r: require_u32_field(map, "R", label)?,
        g: require_u32_field(map, "G", label)?,
        c: require_u32_field(map, "C", label)?,
        generic: require_u32_field(map, "GENERIC", label)?,
    })
}

pub fn parse_mana_bundle(value: &Value, label: &str) -> LoweringResult<ManaBundleSpec> {
    let map = require_object(value, label)?;
    require_exact_map_keys(map, MANA_BUNDLE_KEYS, label)?;
    Ok(ManaBundleSpec {
        w: require_u32_field(map, "W", label)?,
        u: require_u32_field(map, "U", label)?,
        b: require_u32_field(map, "B", label)?,
        r: require_u32_field(map, "R", label)?,
        g: require_u32_field(map, "G", label)?,
        c: require_u32_field(map, "C", label)?,
    })
}

// ---------------------------------------------------------------------------
// Part 1: `card.cycled.self` trigger specs (50 corpus cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CardCycledSelfTemplate {
    FixedTypedEffect,
    FixedCounter,
    FixedCounterOptional,
    AnnouncedXSharkToken,
    AnnouncedXPilotTokens,
}

impl CardCycledSelfTemplate {
    pub fn from_template_id(template_id: &str) -> LoweringResult<Self> {
        match template_id {
            TPL_CYCLE_TYPED_EFFECT => Ok(Self::FixedTypedEffect),
            TPL_CYCLE_COUNTER => Ok(Self::FixedCounter),
            TPL_CYCLE_COUNTER_OPTIONAL => Ok(Self::FixedCounterOptional),
            TPL_CYCLE_X_SHARK_TOKEN => Ok(Self::AnnouncedXSharkToken),
            TPL_CYCLE_X_PILOT_TOKENS => Ok(Self::AnnouncedXPilotTokens),
            other => Err(LoweringError::native(format!(
                "unsupported `card.cycled.self` template_id `{other}`"
            ))),
        }
    }

    pub fn as_template_id(self) -> &'static str {
        match self {
            Self::FixedTypedEffect => TPL_CYCLE_TYPED_EFFECT,
            Self::FixedCounter => TPL_CYCLE_COUNTER,
            Self::FixedCounterOptional => TPL_CYCLE_COUNTER_OPTIONAL,
            Self::AnnouncedXSharkToken => TPL_CYCLE_X_SHARK_TOKEN,
            Self::AnnouncedXPilotTokens => TPL_CYCLE_X_PILOT_TOKENS,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CardCycledSelfTriggerSpec {
    pub event: String,
    pub active_zone: String,
    pub template: CardCycledSelfTemplate,
    pub handler_count: usize,
    pub has_event_condition: bool,
    pub has_destination: bool,
    pub has_trigger_limit: bool,
}

/// Strict closed envelope validator for `card.cycled.self` triggers (`schema_version >= 6`).
pub fn validate_card_cycled_self_envelope(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    template_id: &str,
    handlers_len: usize,
    has_event_condition: bool,
    has_destination: bool,
    has_trigger_limit: bool,
    capabilities: &[&str],
) -> LoweringResult<CardCycledSelfTriggerSpec> {
    require_schema_v6(schema_version, EVENT_CARD_CYCLED_SELF)?;
    if event != EVENT_CARD_CYCLED_SELF {
        return Err(LoweringError::native(format!(
            "expected trigger event `{EVENT_CARD_CYCLED_SELF}`, got `{event}`"
        )));
    }
    if active_zone != ZONE_HAND {
        return Err(LoweringError::native(format!(
            "`{EVENT_CARD_CYCLED_SELF}` requires active_zone `hand`, got `{active_zone}`"
        )));
    }
    if handlers_len != 0 {
        return Err(LoweringError::native(format!(
            "`{EVENT_CARD_CYCLED_SELF}` forbids handler envelopes, got {handlers_len}"
        )));
    }
    if has_event_condition || has_destination || has_trigger_limit {
        return Err(LoweringError::native(
            "`card.cycled.self` forbids event_condition, destination, and trigger_limit",
        ));
    }
    if !capabilities.contains(&CAP_TRIGGER_PUBLIC_ACTION)
        || !capabilities.contains(&CAP_TRIGGER_APNAP)
    {
        return Err(LoweringError::native(format!(
            "`{EVENT_CARD_CYCLED_SELF}` requires `{CAP_TRIGGER_PUBLIC_ACTION}` and `{CAP_TRIGGER_APNAP}`"
        )));
    }
    let template = CardCycledSelfTemplate::from_template_id(template_id)?;
    Ok(CardCycledSelfTriggerSpec {
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        template,
        handler_count: 0,
        has_event_condition: false,
        has_destination: false,
        has_trigger_limit: false,
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CyclingXTokenSpec {
    pub op: String,
    pub cycling_x_token_version: u16,
}

pub fn parse_cycling_x_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CyclingXTokenSpec> {
    require_schema_v6(schema_version, "cycling_x_token")?;
    let map = require_object(value, "cycling_x_token")?;
    require_exact_map_keys(map, CYCLING_X_TOKEN_KEYS, "cycling_x_token")?;
    let op = require_eq_str(map, "op", OP_CREATE_TOKEN, "cycling_x_token")?;
    let version = require_u16_field(map, "cycling_x_token_version", "cycling_x_token")?;
    if !matches!(version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "cycling_x_token_version must be 1 or 2, got {version}"
        )));
    }
    Ok(CyclingXTokenSpec {
        op: op.to_owned(),
        cycling_x_token_version: version,
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersPayload {
    pub op: String,
    pub amount: u32,
    pub card: String,
    pub counter: String,
    pub source: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalCounterPlacementSpec {
    pub op: String,
    pub player: String,
    pub effect: PlaceCountersPayload,
}

pub fn parse_optional_counter_placement_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OptionalCounterPlacementSpec> {
    require_schema_v6(schema_version, OP_OFFER_OPTIONAL_COUNTER_PLACEMENT)?;
    let map = require_object(value, OP_OFFER_OPTIONAL_COUNTER_PLACEMENT)?;
    require_exact_map_keys(
        map,
        OPTIONAL_COUNTER_PLACEMENT_KEYS,
        OP_OFFER_OPTIONAL_COUNTER_PLACEMENT,
    )?;
    let op = require_eq_str(
        map,
        "op",
        OP_OFFER_OPTIONAL_COUNTER_PLACEMENT,
        OP_OFFER_OPTIONAL_COUNTER_PLACEMENT,
    )?;
    let player = require_eq_str(
        map,
        "player",
        "$controller",
        OP_OFFER_OPTIONAL_COUNTER_PLACEMENT,
    )?;
    let effect_map = require_object(&map["effect"], "offer_optional_counter_placement.effect")?;
    require_exact_map_keys(
        effect_map,
        PLACE_COUNTERS_KEYS,
        "offer_optional_counter_placement.effect",
    )?;
    let effect_op = require_eq_str(
        effect_map,
        "op",
        OP_PLACE_COUNTERS,
        "offer_optional_counter_placement.effect",
    )?;
    let amount = require_u32_field(
        effect_map,
        "amount",
        "offer_optional_counter_placement.effect",
    )?;
    if amount == 0 {
        return Err(LoweringError::native(
            "offer_optional_counter_placement.effect.amount must be >= 1",
        ));
    }
    let card = require_eq_str(
        effect_map,
        "card",
        "$target.0",
        "offer_optional_counter_placement.effect",
    )?;
    let counter = require_nonempty_field(
        effect_map,
        "counter",
        "offer_optional_counter_placement.effect",
    )?;
    let source = require_eq_str(
        effect_map,
        "source",
        "$source",
        "offer_optional_counter_placement.effect",
    )?;
    Ok(OptionalCounterPlacementSpec {
        op: op.to_owned(),
        player: player.to_owned(),
        effect: PlaceCountersPayload {
            op: effect_op.to_owned(),
            amount,
            card: card.to_owned(),
            counter,
            source: source.to_owned(),
        },
    })
}

// ---------------------------------------------------------------------------
// Part 2: Hand-activation fallthrough specs (51 corpus cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuAbilityPayload {
    pub ability_id: String,
    pub commander: bool,
    pub cost_text: String,
    pub line_index: u32,
    pub mana_cost: ManaVectorSpec,
    pub oracle_line: String,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuHandlerSpec {
    pub handler_id: String,
    pub event: String,
    pub schema_version: u16,
    pub requires_complete_card_program: bool,
    pub ability: NinjutsuAbilityPayload,
}

pub fn parse_ninjutsu_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<NinjutsuHandlerSpec> {
    require_schema_v6(schema_version, HANDLER_NINJUTSU)?;
    let map = require_object(value, HANDLER_NINJUTSU)?;
    require_exact_map_keys(map, NINJUTSU_ENVELOPE_KEYS, HANDLER_NINJUTSU)?;
    let handler_id = require_eq_str(map, "handler_id", HANDLER_NINJUTSU, HANDLER_NINJUTSU)?;
    let event = require_eq_str(map, "event", EVENT_ACTIVATE, HANDLER_NINJUTSU)?;
    let env_sv = require_u16_field(map, "schema_version", HANDLER_NINJUTSU)?;
    if env_sv != 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_NINJUTSU}.schema_version must be 1, got {env_sv}"
        )));
    }
    let req_complete =
        require_bool_field(map, "requires_complete_card_program", HANDLER_NINJUTSU)?;
    if !req_complete {
        return Err(LoweringError::native(format!(
            "{HANDLER_NINJUTSU}.requires_complete_card_program must be true"
        )));
    }
    let ab = require_object(&map["ability"], "ninjutsu.ability")?;
    require_exact_map_keys(ab, NINJUTSU_ABILITY_KEYS, "ninjutsu.ability")?;
    let ab_sv = require_u16_field(ab, "schema_version", "ninjutsu.ability")?;
    if ab_sv != 1 {
        return Err(LoweringError::native(format!(
            "ninjutsu.ability.schema_version must be 1, got {ab_sv}"
        )));
    }
    Ok(NinjutsuHandlerSpec {
        handler_id: handler_id.to_owned(),
        event: event.to_owned(),
        schema_version: env_sv,
        requires_complete_card_program: req_complete,
        ability: NinjutsuAbilityPayload {
            ability_id: require_nonempty_field(ab, "ability_id", "ninjutsu.ability")?,
            commander: require_bool_field(ab, "commander", "ninjutsu.ability")?,
            cost_text: require_nonempty_field(ab, "cost_text", "ninjutsu.ability")?,
            line_index: require_u32_field(ab, "line_index", "ninjutsu.ability")?,
            mana_cost: parse_mana_vector(&ab["mana_cost"], "ninjutsu.ability.mana_cost")?,
            oracle_line: require_nonempty_field(ab, "oracle_line", "ninjutsu.ability")?,
            schema_version: ab_sv,
        },
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReinforceAbilityPayload {
    pub ability_id: String,
    pub amount: u32,
    pub cost_text: String,
    pub line_index: u32,
    pub mana_cost: ManaVectorSpec,
    pub mechanic: String,
    pub oracle_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReinforceHandlerSpec {
    pub handler_id: String,
    pub event: String,
    pub schema_version: u16,
    pub ability: ReinforceAbilityPayload,
}

pub fn parse_reinforce_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReinforceHandlerSpec> {
    require_schema_v6(schema_version, HANDLER_FIXED_COUNTER_KEYWORD)?;
    let map = require_object(value, HANDLER_FIXED_COUNTER_KEYWORD)?;
    require_exact_map_keys(map, REINFORCE_ENVELOPE_KEYS, HANDLER_FIXED_COUNTER_KEYWORD)?;
    let handler_id = require_eq_str(
        map,
        "handler_id",
        HANDLER_FIXED_COUNTER_KEYWORD,
        HANDLER_FIXED_COUNTER_KEYWORD,
    )?;
    let event = require_eq_str(map, "event", EVENT_ACTIVATE, HANDLER_FIXED_COUNTER_KEYWORD)?;
    let env_sv = require_u16_field(map, "schema_version", HANDLER_FIXED_COUNTER_KEYWORD)?;
    if env_sv != 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_FIXED_COUNTER_KEYWORD}.schema_version must be 1, got {env_sv}"
        )));
    }
    let ab = require_object(&map["ability"], "reinforce.ability")?;
    require_exact_map_keys(ab, REINFORCE_ABILITY_KEYS, "reinforce.ability")?;
    let mechanic = require_eq_str(ab, "mechanic", "reinforce", "reinforce.ability")?;
    let amount = require_u32_field(ab, "amount", "reinforce.ability")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "reinforce.ability.amount must be >= 1",
        ));
    }
    Ok(ReinforceHandlerSpec {
        handler_id: handler_id.to_owned(),
        event: event.to_owned(),
        schema_version: env_sv,
        ability: ReinforceAbilityPayload {
            ability_id: require_nonempty_field(ab, "ability_id", "reinforce.ability")?,
            amount,
            cost_text: require_nonempty_field(ab, "cost_text", "reinforce.ability")?,
            line_index: require_u32_field(ab, "line_index", "reinforce.ability")?,
            mana_cost: parse_mana_vector(&ab["mana_cost"], "reinforce.ability.mana_cost")?,
            mechanic: mechanic.to_owned(),
            oracle_line: require_nonempty_field(ab, "oracle_line", "reinforce.ability")?,
        },
    })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandExileManaModeSpec {
    pub bundle: ManaBundleSpec,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandExileManaAbilityPayload {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub exile_source_from_hand: bool,
    pub life_payment: u32,
    pub line_index: u32,
    pub mana_cost: ManaVectorSpec,
    pub modes: Vec<HandExileManaModeSpec>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandExileManaHandlerSpec {
    pub handler_id: String,
    pub event: String,
    pub schema_version: u16,
    pub ability: HandExileManaAbilityPayload,
}

pub fn parse_hand_exile_mana_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<HandExileManaHandlerSpec> {
    require_schema_v6(schema_version, HANDLER_HAND_EXILE_MANA_V6)?;
    let map = require_object(value, HANDLER_HAND_EXILE_MANA_V6)?;
    require_exact_map_keys(
        map,
        HAND_EXILE_MANA_ENVELOPE_KEYS,
        HANDLER_HAND_EXILE_MANA_V6,
    )?;
    let handler_id = require_eq_str(
        map,
        "handler_id",
        HANDLER_HAND_EXILE_MANA_V6,
        HANDLER_HAND_EXILE_MANA_V6,
    )?;
    let event = require_eq_str(map, "event", EVENT_ACTIVATE, HANDLER_HAND_EXILE_MANA_V6)?;
    let env_sv = require_u16_field(map, "schema_version", HANDLER_HAND_EXILE_MANA_V6)?;
    if env_sv != 6 {
        return Err(LoweringError::native(format!(
            "{HANDLER_HAND_EXILE_MANA_V6}.schema_version must be 6, got {env_sv}"
        )));
    }
    let ab = require_object(&map["ability"], "hand_exile_mana.ability")?;
    require_exact_map_keys(ab, HAND_EXILE_MANA_ABILITY_KEYS, "hand_exile_mana.ability")?;
    let exile_source_from_hand =
        require_bool_field(ab, "exile_source_from_hand", "hand_exile_mana.ability")?;
    if !exile_source_from_hand {
        return Err(LoweringError::native(
            "hand_exile_mana.ability.exile_source_from_hand must be true",
        ));
    }
    let life_payment = require_u32_field(ab, "life_payment", "hand_exile_mana.ability")?;
    let sacrifice_source = require_bool_field(ab, "sacrifice_source", "hand_exile_mana.ability")?;
    let tap_source = require_bool_field(ab, "tap_source", "hand_exile_mana.ability")?;
    if life_payment != 0 || sacrifice_source || tap_source {
        return Err(LoweringError::native(
            "hand_exile_mana.ability forbids life_payment, sacrifice_source, and tap_source",
        ));
    }
    let mana_cost = parse_mana_vector(&ab["mana_cost"], "hand_exile_mana.ability.mana_cost")?;
    if !mana_cost.is_zero() {
        return Err(LoweringError::native(
            "hand_exile_mana.ability.mana_cost must be zero",
        ));
    }
    let raw_modes = ab["modes"].as_array().ok_or_else(|| {
        LoweringError::native("hand_exile_mana.ability.modes must be a JSON array")
    })?;
    if raw_modes.is_empty() {
        return Err(LoweringError::native(
            "hand_exile_mana.ability.modes must be non-empty",
        ));
    }
    let mut modes = Vec::with_capacity(raw_modes.len());
    for (idx, item) in raw_modes.iter().enumerate() {
        let mode_label = format!("hand_exile_mana.ability.modes[{idx}]");
        let mode_map = require_object(item, &mode_label)?;
        require_exact_map_keys(mode_map, HAND_EXILE_MANA_MODE_KEYS, &mode_label)?;
        let bundle = parse_mana_bundle(&mode_map["bundle"], &format!("{mode_label}.bundle"))?;
        if bundle.total() == 0 {
            return Err(LoweringError::native(format!(
                "{mode_label}.bundle must produce positive mana"
            )));
        }
        modes.push(HandExileManaModeSpec { bundle });
    }
    Ok(HandExileManaHandlerSpec {
        handler_id: handler_id.to_owned(),
        event: event.to_owned(),
        schema_version: env_sv,
        ability: HandExileManaAbilityPayload {
            ability_id: require_nonempty_field(ab, "ability_id", "hand_exile_mana.ability")?,
            cost_text: require_nonempty_field(ab, "cost_text", "hand_exile_mana.ability")?,
            effect_text: require_nonempty_field(ab, "effect_text", "hand_exile_mana.ability")?,
            exile_source_from_hand,
            life_payment,
            line_index: require_u32_field(ab, "line_index", "hand_exile_mana.ability")?,
            mana_cost,
            modes,
            oracle_line: require_nonempty_field(ab, "oracle_line", "hand_exile_mana.ability")?,
            sacrifice_source,
            tap_source,
        },
    })
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealedHandLandMovePayload {
    pub origin: String,
    pub destination: String,
    pub source_form: String,
    pub tapped: bool,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealedHandLandEntryHandlerSpec {
    pub handler_id: String,
    pub event: String,
    pub schema_version: u16,
    pub requires_complete_card_program: bool,
    pub move_spec: RevealedHandLandMovePayload,
}

pub fn parse_revealed_hand_land_entry_handler(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealedHandLandEntryHandlerSpec> {
    require_schema_v6(schema_version, HANDLER_SELF_ZONE_MOVE)?;
    let map = require_object(value, HANDLER_SELF_ZONE_MOVE)?;
    require_exact_map_keys(map, SELF_ZONE_MOVE_ENVELOPE_KEYS, HANDLER_SELF_ZONE_MOVE)?;
    let handler_id = require_eq_str(
        map,
        "handler_id",
        HANDLER_SELF_ZONE_MOVE,
        HANDLER_SELF_ZONE_MOVE,
    )?;
    let event = require_eq_str(map, "event", EVENT_ACTIVATE, HANDLER_SELF_ZONE_MOVE)?;
    let env_sv = require_u16_field(map, "schema_version", HANDLER_SELF_ZONE_MOVE)?;
    if env_sv != 1 {
        return Err(LoweringError::native(format!(
            "{HANDLER_SELF_ZONE_MOVE}.schema_version must be 1, got {env_sv}"
        )));
    }
    let req_complete =
        require_bool_field(map, "requires_complete_card_program", HANDLER_SELF_ZONE_MOVE)?;
    if !req_complete {
        return Err(LoweringError::native(format!(
            "{HANDLER_SELF_ZONE_MOVE}.requires_complete_card_program must be true"
        )));
    }
    let mv = require_object(&map["move"], "self_zone_move.move")?;
    require_exact_map_keys(mv, SELF_ZONE_MOVE_INNER_KEYS, "self_zone_move.move")?;
    let mv_sv = require_u16_field(mv, "schema_version", "self_zone_move.move")?;
    if mv_sv != 4 {
        return Err(LoweringError::native(format!(
            "self_zone_move.move.schema_version must be 4, got {mv_sv}"
        )));
    }
    let origin = require_eq_str(mv, "origin", ZONE_HAND, "self_zone_move.move")?;
    let destination = require_eq_str(mv, "destination", ZONE_BATTLEFIELD, "self_zone_move.move")?;
    let source_form = require_eq_str(mv, "source_form", "land", "self_zone_move.move")?;
    let tapped = require_bool_field(mv, "tapped", "self_zone_move.move")?;
    if tapped {
        return Err(LoweringError::native(
            "self_zone_move.move.tapped must be false for revealed-hand land entry",
        ));
    }
    let mv_req_complete =
        require_bool_field(mv, "requires_complete_card_program", "self_zone_move.move")?;
    if !mv_req_complete {
        return Err(LoweringError::native(
            "self_zone_move.move.requires_complete_card_program must be true",
        ));
    }
    // Validate nested `ability` is an object (full catalog validation stays in activations.rs).
    let _ = require_object(&mv["ability"], "self_zone_move.move.ability")?;
    Ok(RevealedHandLandEntryHandlerSpec {
        handler_id: handler_id.to_owned(),
        event: event.to_owned(),
        schema_version: env_sv,
        requires_complete_card_program: req_complete,
        move_spec: RevealedHandLandMovePayload {
            origin: origin.to_owned(),
            destination: destination.to_owned(),
            source_form: source_form.to_owned(),
            tapped,
            requires_complete_card_program: mv_req_complete,
            schema_version: mv_sv,
        },
    })
}

/// Unified classifier for the 4 non-cycling hand-activation families that currently
/// fall through to `lower_cycling` at `activations.rs:4095`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "family", rename_all = "snake_case")]
pub enum HandActivationFallthroughSpec {
    Ninjutsu(NinjutsuHandlerSpec),
    Reinforce(ReinforceHandlerSpec),
    HandExileMana(HandExileManaHandlerSpec),
    RevealedHandLandEntry(RevealedHandLandEntryHandlerSpec),
}

pub fn parse_hand_activation_fallthrough(
    schema_version: u16,
    authority_handler: &Value,
) -> LoweringResult<HandActivationFallthroughSpec> {
    require_schema_v6(schema_version, "hand_activation_fallthrough")?;
    let map = require_object(authority_handler, "hand_activation_fallthrough")?;
    let hid = map
        .get("handler_id")
        .ok_or_else(|| LoweringError::native("hand activation handler missing `handler_id`"))?;
    match exact_str(hid, "hand_activation_fallthrough.handler_id")? {
        HANDLER_NINJUTSU => parse_ninjutsu_handler(schema_version, authority_handler)
            .map(HandActivationFallthroughSpec::Ninjutsu),
        HANDLER_FIXED_COUNTER_KEYWORD => {
            parse_reinforce_handler(schema_version, authority_handler)
                .map(HandActivationFallthroughSpec::Reinforce)
        }
        HANDLER_HAND_EXILE_MANA_V6 => {
            parse_hand_exile_mana_handler(schema_version, authority_handler)
                .map(HandActivationFallthroughSpec::HandExileMana)
        }
        HANDLER_SELF_ZONE_MOVE => {
            parse_revealed_hand_land_entry_handler(schema_version, authority_handler)
                .map(HandActivationFallthroughSpec::RevealedHandLandEntry)
        }
        other => Err(LoweringError::native(format!(
            "unsupported hand activation fallthrough handler_id `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn card_cycled_self_parses_typed_counter_and_x_token_specs_and_gates_schema_version() {
        let caps = [CAP_TRIGGER_PUBLIC_ACTION, CAP_TRIGGER_APNAP];
        assert!(
            validate_card_cycled_self_envelope(
                5,
                EVENT_CARD_CYCLED_SELF,
                ZONE_HAND,
                TPL_CYCLE_TYPED_EFFECT,
                0,
                false,
                false,
                false,
                &caps,
            )
            .is_err()
        );
        let env = validate_card_cycled_self_envelope(
            6,
            EVENT_CARD_CYCLED_SELF,
            ZONE_HAND,
            TPL_CYCLE_X_SHARK_TOKEN,
            0,
            false,
            false,
            false,
            &caps,
        )
        .expect("valid v6 card.cycled.self envelope");
        assert_eq!(env.template, CardCycledSelfTemplate::AnnouncedXSharkToken);

        let x_tok = parse_cycling_x_token_spec(
            6,
            &json!({"op": "create_token", "cycling_x_token_version": 2}),
        )
        .expect("valid cycling X token v2");
        assert_eq!(x_tok.cycling_x_token_version, 2);
        assert!(
            parse_cycling_x_token_spec(
                6,
                &json!({"op": "create_token", "cycling_x_token_version": 3}),
            )
            .is_err()
        );

        let opt_ctr = parse_optional_counter_placement_spec(
            6,
            &json!({
                "op": "offer_optional_counter_placement",
                "player": "$controller",
                "effect": {
                    "op": "place_counters",
                    "amount": 1,
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "source": "$source"
                }
            }),
        )
        .expect("valid optional counter placement");
        assert_eq!(opt_ctr.effect.counter, "+1/+1");
        assert_eq!(opt_ctr.effect.amount, 1);
    }

    #[test]
    fn ninjutsu_and_commander_ninjutsu_enforce_exact_keys_and_commander_flag() {
        let regular = json!({
            "handler_id": HANDLER_NINJUTSU,
            "event": "activate",
            "schema_version": 1,
            "requires_complete_card_program": true,
            "ability": {
                "ability_id": "ab1",
                "commander": false,
                "cost_text": "{2}{U}{U}",
                "line_index": 0,
                "mana_cost": {"W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 2},
                "oracle_line": "Ninjutsu {2}{U}{U}",
                "schema_version": 1
            }
        });
        let spec = parse_ninjutsu_handler(6, &regular).expect("valid ninjutsu");
        assert!(!spec.ability.commander);
        assert_eq!(spec.ability.mana_cost.u, 2);

        let mut commander = regular.clone();
        commander["ability"]["commander"] = json!(true);
        let cmd_spec = parse_ninjutsu_handler(6, &commander).expect("valid commander ninjutsu");
        assert!(cmd_spec.ability.commander);

        let mut extra = regular;
        extra["unexpected"] = json!(true);
        assert!(parse_ninjutsu_handler(6, &extra).is_err());
    }

    #[test]
    fn reinforce_validates_mechanic_amount_and_rejects_extra_keys() {
        let valid = json!({
            "handler_id": HANDLER_FIXED_COUNTER_KEYWORD,
            "event": "activate",
            "schema_version": 1,
            "ability": {
                "ability_id": "ab2",
                "amount": 2,
                "cost_text": "{1}{R}",
                "line_index": 1,
                "mana_cost": {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1},
                "mechanic": "reinforce",
                "oracle_line": "Reinforce 2—{1}{R}"
            }
        });
        let spec = parse_reinforce_handler(6, &valid).expect("valid reinforce");
        assert_eq!(spec.ability.amount, 2);
        assert_eq!(spec.ability.mechanic, "reinforce");

        let mut bad_mech = valid.clone();
        bad_mech["ability"]["mechanic"] = json!("scavenge");
        assert!(parse_reinforce_handler(6, &bad_mech).is_err());

        let mut zero_amt = valid;
        zero_amt["ability"]["amount"] = json!(0);
        assert!(parse_reinforce_handler(6, &zero_amt).is_err());
    }

    #[test]
    fn hand_exile_mana_v6_validates_bundle_and_requires_exile_flag() {
        let valid = json!({
            "handler_id": HANDLER_HAND_EXILE_MANA_V6,
            "event": "activate",
            "schema_version": 6,
            "ability": {
                "ability_id": "ab1",
                "cost_text": "Exile this card from your hand",
                "effect_text": "Add {R}.",
                "exile_source_from_hand": true,
                "life_payment": 0,
                "line_index": 0,
                "mana_cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0},
                "modes": [{"bundle": {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}}],
                "oracle_line": "Exile this card from your hand: Add {R}.",
                "sacrifice_source": false,
                "tap_source": false
            }
        });
        let spec = parse_hand_exile_mana_handler(6, &valid).expect("valid hand exile mana");
        assert_eq!(spec.ability.modes[0].bundle.r, 1);

        let mut no_exile = valid.clone();
        no_exile["ability"]["exile_source_from_hand"] = json!(false);
        assert!(parse_hand_exile_mana_handler(6, &no_exile).is_err());

        let mut empty_bundle = valid;
        empty_bundle["ability"]["modes"] =
            json!([{"bundle": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}}]);
        assert!(parse_hand_exile_mana_handler(6, &empty_bundle).is_err());
    }

    #[test]
    fn revealed_hand_land_entry_and_fallthrough_classifier_reject_malformed_shapes() {
        let land_entry = json!({
            "handler_id": HANDLER_SELF_ZONE_MOVE,
            "event": "activate",
            "schema_version": 1,
            "requires_complete_card_program": true,
            "move": {
                "ability": {"ability_id": "ab4"},
                "destination": "battlefield",
                "origin": "hand",
                "requires_complete_card_program": true,
                "schema_version": 4,
                "source_form": "land",
                "tapped": false
            }
        });
        match parse_hand_activation_fallthrough(6, &land_entry).expect("valid land entry") {
            HandActivationFallthroughSpec::RevealedHandLandEntry(spec) => {
                assert_eq!(spec.move_spec.source_form, "land");
                assert_eq!(spec.move_spec.destination, "battlefield");
            }
            other => panic!("unexpected variant: {other:?}"),
        }

        let mut tapped = land_entry;
        tapped["move"]["tapped"] = json!(true);
        assert!(parse_hand_activation_fallthrough(6, &tapped).is_err());

        let unknown = json!({"handler_id": "ability.activated.unknown.v1"});
        assert!(parse_hand_activation_fallthrough(6, &unknown).is_err());
    }
}
