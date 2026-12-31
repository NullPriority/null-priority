//! W8_HOOKLIST:
//! Additive zero-compile Wave 8G submodule for mined `np_project_v6_wave7_final/results.jsonl`
//! + `corpus_enriched_jsonl` ability envelopes across 7 non-overlapping event families
//! (204 findings / 199 cards after delegating `permanent.graveyard` to `w8_trig_dies_combat.rs`):
//! - `state.condition` (38 findings / 38 cards, triggered — unique)
//! - `permanent.tap` (34 findings / 34 cards, triggered — unique residual shapes)
//! - `draw` (31 findings / 31 cards, static replacement handlers in `ability.handlers` — unique)
//! - `creature.enter` (32 findings / 31 cards, triggered — unique evolve/noncast/attached/count shapes)
//! - `permanent.exerted` (24 findings / 24 cards, triggered — unique)
//! - `token.create` (22 findings / 22 cards, static replacement handlers in `ability.handlers` — unique)
//! - `combat.player_attacked` (23 findings / 21 cards, triggered — unique)
//!
//! `permanent.graveyard` is intentionally excluded here and owned by live
//! `super::w8_trig_dies_combat` in `lowering/triggers.rs`.
//!
//! ### Exact hooks for `src/game/lowering/mod.rs` (already declared)
//! ```rust,ignore
//! #[allow(dead_code)]
//! pub mod w8_trig_misc_events;
//! ```
//!
//! ### Exact minimal hook for `src/game/lowering/triggers.rs` (DO NOT apply automatically)
//! Note: every entrypoint in this module returns typed specs / diagnostics awaiting
//! Wave 9 runtime variants (none emit a real `TriggerEvent` yet). Only wire
//! `classify_w8_trig_misc_missing` when fail-closed diagnostics are desired for the
//! unique families (`state.condition`, `permanent.tap`, `permanent.exerted`,
//! `combat.player_attacked`, residual `creature.enter`), **after** existing matchers
//! and `w8_trig_dies_combat`:
//! ```rust,ignore
//! // Inside `pub fn lower_trigger(...)` after `w8_trig_dies_combat` (and after legacy
//! // matchers for `permanent.tap` / `creature.enter`), before final `Ok(None)`:
//! if schema_version >= 6
//!     && let Some(diag) =
//!         super::w8_trig_misc_events::classify_w8_trig_misc_missing(schema_version, ability)?
//! {
//!     return Err(super::context::LoweringError::native(format!(
//!         "unsupported {} trigger envelope (w8g_variant={}): {}",
//!         diag.event, diag.variant, diag.reason
//!     )));
//! }
//! ```
//!
//! ### Exact hooks for static replacement lowering (DO NOT apply automatically)
//! Where static abilities with `event == "draw"` or `event == "token.create"` and non-empty
//! `ability.handlers` are dispatched:
//! ```rust,ignore
//! if schema_version >= 6 {
//!     if let Some(specs) =
//!         super::w8_trig_misc_events::parse_w8_replacement_misc_event(schema_version, ability)?
//!     {
//!         // Lower each typed `MiscReplacementSpec` into the replacement pipeline.
//!         let _ = specs;
//!     }
//! }
//! ```
//!
//! ### Strict invariants
//! - Every entrypoint gates strictly on `schema_version >= 6` (returns `Ok(None)` otherwise).
//! - All typed spec structs use `#[serde(deny_unknown_fields)]`.
//! - Every JSON object parser validates exact key sets via `ensure_exact_keys` / `ensure_allowed_keys`.
//! - Zero card-name dispatch, zero shortcuts, zero `todo!`/`unimplemented!`/`panic!`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};
use super::input::AbilityIR;

/// Unified typed spec for the 5 non-overlapping triggered event families in Wave 8G.
/// (`permanent.graveyard` is delegated to `super::w8_trig_dies_combat`.)
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(tag = "event", content = "spec", deny_unknown_fields)]
pub enum MiscTriggerSpec {
    #[serde(rename = "state.condition")]
    StateCondition(StateConditionSpec),
    #[serde(rename = "permanent.tap")]
    PermanentTap(PermanentTapSpec),
    #[serde(rename = "creature.enter")]
    CreatureEnter(CreatureEnterSpec),
    #[serde(rename = "permanent.exerted")]
    PermanentExerted(PermanentExertedSpec),
    #[serde(rename = "combat.player_attacked")]
    CombatPlayerAttacked(CombatPlayerAttackedSpec),
}

/// Unified typed spec for the 2 static replacement handler families in Wave 8G.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "event", content = "spec", deny_unknown_fields)]
pub enum MiscReplacementSpec {
    #[serde(rename = "draw")]
    Draw(DrawReplacementSpec),
    #[serde(rename = "token.create")]
    TokenCreate(TokenCreateReplacementSpec),
}

/// Fail-closed diagnostic payload identifying the exact typed variant required at runtime.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MiscTriggerDiagnostic {
    pub event: String,
    pub variant: String,
    pub active_zone: String,
    pub reason: String,
}

// ===========================================================================
// 1. state.condition (38 findings / 38 cards)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StateConditionSpec {
    pub active_zone: String,
    pub trigger_schema_version: u32,
    pub condition: StateTriggerBody,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_guard: Option<SourceMatchesQueryGuard>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum StateTriggerBody {
    #[serde(rename = "query_count_at_most")]
    QueryCountAtMost {
        schema_version: u32,
        amount: i64,
        counter_name: Option<String>,
        predicate: Option<Value>,
        quantity: Value,
    },
    #[serde(rename = "query_count_at_least")]
    QueryCountAtLeast {
        schema_version: u32,
        amount: i64,
        counter_name: Option<String>,
        predicate: Option<Value>,
        quantity: Value,
    },
    #[serde(rename = "source_counter_at_least")]
    SourceCounterAtLeast {
        schema_version: u32,
        amount: i64,
        counter_name: String,
    },
    #[serde(rename = "controller_life_at_most")]
    ControllerLifeAtMost {
        schema_version: u32,
        amount: i64,
        counter_name: Option<String>,
    },
    #[serde(rename = "opponent_life_at_most")]
    OpponentLifeAtMost {
        schema_version: u32,
        amount: i64,
        counter_name: Option<String>,
    },
    #[serde(rename = "any_player_hand_count_at_most")]
    AnyPlayerHandCountAtMost {
        schema_version: u32,
        amount: i64,
        counter_name: Option<String>,
    },
    #[serde(rename = "source_matches_query")]
    SourceMatchesQuery {
        schema_version: u32,
        amount: Option<i64>,
        counter_name: Option<String>,
        predicate: Value,
        quantity: Option<Value>,
    },
    #[serde(rename = "controller_creature_numeric_exists")]
    ControllerCreatureNumericExists {
        schema_version: u32,
        amount: Option<i64>,
        counter_name: Option<String>,
        predicate: Value,
        quantity: Option<Value>,
    },
    #[serde(rename = "opponent_power_at_least")]
    OpponentPowerAtLeast {
        opponent_power_at_least: i64,
    },
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceMatchesQueryGuard {
    pub field: String,
    pub op: String,
    pub value: bool,
    pub condition: Value,
}

// ===========================================================================
// 2. permanent.tap (34 findings / 34 cards)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "variant", deny_unknown_fields)]
pub enum PermanentTapSpec {
    #[serde(rename = "self_tapped")]
    SelfTapped { active_zone: String },
    #[serde(rename = "self_tapped_for_power_cost")]
    SelfTappedForPowerCost {
        active_zone: String,
        power_cost_kinds: Vec<String>,
        main_phase_power_cost: bool,
    },
    #[serde(rename = "non_attacking_opponent_creature_tapped")]
    NonAttackingOpponentCreatureTapped {
        active_zone: String,
        types: Vec<String>,
        declared_attacker: bool,
    },
    #[serde(rename = "controlled_artifact_tapped")]
    ControlledArtifactTapped {
        active_zone: String,
        types: Vec<String>,
    },
    #[serde(rename = "any_permanent_tapped")]
    AnyPermanentTapped { active_zone: String },
}

// ===========================================================================
// 3. draw (31 findings / 31 cards — static replacement handlers)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "handler_id", deny_unknown_fields)]
pub enum DrawReplacementSpec {
    #[serde(rename = "replacement.draw.dredge.v1")]
    Dredge {
        schema_version: u32,
        mill_count: u32,
    },
    #[serde(rename = "replacement.draw.result.multiply.v1")]
    Multiply {
        schema_version: u32,
        affected_player_relation: String,
        factor: u32,
    },
    #[serde(rename = "replacement.draw.result.multiply_after_first.v1")]
    MultiplyAfterFirst {
        schema_version: u32,
        affected_player_relation: String,
        factor: u32,
    },
    #[serde(rename = "replacement.draw.result.multiply.empty_hand.v1")]
    MultiplyEmptyHand {
        schema_version: u32,
        affected_player_relation: String,
        factor: u32,
    },
    #[serde(rename = "replacement.draw.discard_or_mill_after_first.v1")]
    DiscardOrMillAfterFirst {
        schema_version: u32,
        affected_player_relation: String,
        operation: String,
    },
    #[serde(rename = "replacement.draw.result.win_empty_library.v1")]
    WinEmptyLibrary {
        schema_version: u32,
        affected_player_relation: String,
        library_size: u32,
        operation: String,
        requires_complete_card_program: bool,
    },
    #[serde(rename = "replacement.draw.controller_library_choice.v1")]
    ControllerLibraryChoice {
        schema_version: u32,
        affected_player_relation: String,
        operation: String,
        requires_complete_card_program: bool,
    },
    #[serde(rename = "replacement.draw.controller_library_random_bottom.v2")]
    ControllerLibraryRandomBottom {
        schema_version: u32,
        affected_player_relation: String,
        operation: String,
        remainder_order: String,
        requires_complete_card_program: bool,
    },
    #[serde(rename = "replacement.draw.result.exile_top_turn_play.v1")]
    ExileTopTurnPlay {
        schema_version: u32,
        affected_player_relation: String,
        operation: String,
    },
    #[serde(rename = "replacement.draw.result.linked_exile_turn_play.v1")]
    LinkedExileTurnPlay {
        schema_version: u32,
        affected_player_relation: String,
        ability_pair: String,
        operation: String,
    },
    #[serde(rename = "replacement.draw.result.opponent_top_face_down_linked_play.v1")]
    OpponentTopFaceDownLinkedPlay {
        schema_version: u32,
        affected_player_relation: String,
        ability_pair: String,
        operation: String,
        requires_complete_card_program: bool,
    },
    #[serde(rename = "replacement.draw.result.redirect_after_first.v1")]
    RedirectAfterFirst {
        schema_version: u32,
        affected_player_relation: String,
        recipient: String,
    },
}

// ===========================================================================
// 4. creature.enter (32 findings / 31 cards)
//    Note: `permanent.graveyard` is owned by `super::w8_trig_dies_combat`.
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "variant", deny_unknown_fields)]
pub enum CreatureEnterSpec {
    #[serde(rename = "evolve_entered_creature_is_larger")]
    EvolveLarger { active_zone: String },
    #[serde(rename = "noncast_controlled_other_creature_copy")]
    NoncastControlledOtherCreatureCopy { active_zone: String },
    #[serde(rename = "attached_player_creature_entered")]
    AttachedPlayerCreatureEntered { active_zone: String },
    #[serde(rename = "other_creatures_on_battlefield_at_least")]
    OtherCreaturesOnBattlefieldAtLeast { active_zone: String, minimum: u32 },
}

// ===========================================================================
// 6. permanent.exerted (24 findings / 24 cards)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "variant", deny_unknown_fields)]
pub enum PermanentExertedSpec {
    #[serde(rename = "self_linked_exert_program")]
    SelfLinkedExertProgram {
        active_zone: String,
        linked_exert_program: String,
    },
    #[serde(rename = "any_permanent_exerted")]
    AnyPermanentExerted { active_zone: String },
}

// ===========================================================================
// 7. token.create (22 findings / 22 cards — static replacement handlers)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenTemplateDescriptor {
    pub name: String,
    pub type_line: String,
    pub literal_token_name_version: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ability_profile: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub display_text: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "handler_id", deny_unknown_fields)]
pub enum TokenCreateReplacementSpec {
    #[serde(rename = "replacement.token.additional.v2")]
    AdditionalV2 {
        schema_version: u32,
        event_controller: String,
        created_types_all: Vec<String>,
        created_subtypes_all: Vec<String>,
        quantity: u32,
        token: TokenTemplateDescriptor,
    },
    #[serde(rename = "replacement.token.additional.v3")]
    AdditionalV3 {
        schema_version: u32,
        event_controller: String,
        created_types_all: Vec<String>,
        created_subtypes_all: Vec<String>,
        quantity_mode: String,
        token: TokenTemplateDescriptor,
    },
    #[serde(rename = "replacement.token.quantity.v1")]
    QuantityV1 {
        schema_version: u32,
        event_controller: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        effect_generated: Option<bool>,
        multiplier: u32,
    },
    #[serde(rename = "replacement.token.global_quantity.v1")]
    GlobalQuantityV1 {
        schema_version: u32,
        multiplier: u32,
    },
    #[serde(rename = "replacement.token.creature-definition.v1")]
    CreatureDefinitionV1 {
        schema_version: u32,
        event_controller: String,
        created_types: Vec<String>,
        definition: TokenTemplateDescriptor,
    },
    #[serde(rename = "replacement.token.choose_creature_definition.v1")]
    ChooseCreatureDefinitionV1 {
        schema_version: u32,
        event_controller: String,
    },
    #[serde(rename = "replacement.token.predefined-artifact-set.v1")]
    PredefinedArtifactSetV1 {
        schema_version: u32,
        event_controller: String,
    },
}

// ===========================================================================
// 8. combat.player_attacked (23 findings / 21 cards)
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "variant", deny_unknown_fields)]
pub enum CombatPlayerAttackedSpec {
    #[serde(rename = "attached_player_attacked")]
    AttachedPlayerAttacked { active_zone: String },
    #[serde(rename = "neither_attacker_nor_defender_is_controller")]
    NeitherAttackerNorDefenderIsController { active_zone: String },
    #[serde(rename = "defender_is_source_opponent")]
    DefenderIsSourceOpponent { active_zone: String },
}

// ===========================================================================
// Public Entrypoints
// ===========================================================================

/// Parse a triggered Wave 8G ability envelope into a strict typed spec.
/// Returns `Ok(None)` when `schema_version < 6` or `ability.event` is outside
/// the 5 non-overlapping triggered event families (`permanent.graveyard` is
/// delegated to `super::w8_trig_dies_combat`).
pub fn parse_w8_trig_misc_event(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<MiscTriggerSpec>> {
    if schema_version < 6 {
        return Ok(None);
    }
    if ability.trigger_limit.is_some() {
        return Err(LoweringError::native(format!(
            "w8g {} trigger unexpectedly carries trigger_limit",
            ability.event
        )));
    }
    match ability.event.as_str() {
        "state.condition" => Ok(Some(MiscTriggerSpec::StateCondition(
            parse_state_condition(ability)?,
        ))),
        "permanent.tap" => Ok(Some(MiscTriggerSpec::PermanentTap(parse_permanent_tap(
            ability,
        )?))),
        "creature.enter" => Ok(Some(MiscTriggerSpec::CreatureEnter(parse_creature_enter(
            ability,
        )?))),
        "permanent.exerted" => Ok(Some(MiscTriggerSpec::PermanentExerted(
            parse_permanent_exerted(ability)?,
        ))),
        "combat.player_attacked" => Ok(Some(MiscTriggerSpec::CombatPlayerAttacked(
            parse_combat_player_attacked(ability)?,
        ))),
        _ => Ok(None),
    }
}

/// Parse static replacement handlers for `draw` and `token.create`.
/// Returns `Ok(None)` when `schema_version < 6` or `ability.event` is outside
/// those two replacement families.
pub fn parse_w8_replacement_misc_event(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<MiscReplacementSpec>>> {
    if schema_version < 6 {
        return Ok(None);
    }
    match ability.event.as_str() {
        "draw" => {
            if ability.handlers.is_empty() {
                return Err(LoweringError::native(
                    "w8g draw replacement ability has empty handlers",
                ));
            }
            let mut specs = Vec::with_capacity(ability.handlers.len());
            for handler in &ability.handlers {
                specs.push(MiscReplacementSpec::Draw(parse_draw_handler(handler)?));
            }
            Ok(Some(specs))
        }
        "token.create" => {
            if ability.handlers.is_empty() {
                return Err(LoweringError::native(
                    "w8g token.create replacement ability has empty handlers",
                ));
            }
            let mut specs = Vec::with_capacity(ability.handlers.len());
            for handler in &ability.handlers {
                specs.push(MiscReplacementSpec::TokenCreate(parse_token_create_handler(
                    handler,
                )?));
            }
            Ok(Some(specs))
        }
        _ => Ok(None),
    }
}

/// Classify a Wave 8G triggered ability into a fail-closed diagnostic naming
/// the exact typed variant that the runtime trigger engine must implement.
pub fn classify_w8_trig_misc_missing(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<MiscTriggerDiagnostic>> {
    let Some(spec) = parse_w8_trig_misc_event(schema_version, ability)? else {
        return Ok(None);
    };
    let (variant, reason) = match &spec {
        MiscTriggerSpec::StateCondition(_) => (
            "state_condition_fixed_public_trigger",
            "requires runtime Timing::StateCondition evaluation with exact snapshot semantics",
        ),
        MiscTriggerSpec::PermanentTap(_) => (
            "permanent_tap_trigger",
            "requires runtime Timing::PermanentTapped with power-cost and declared_attacker filters",
        ),
        MiscTriggerSpec::CreatureEnter(_) => (
            "creature_enter_trigger",
            "requires runtime evolve comparison, noncast entry copy, attached-player, and battlefield-count qualifiers",
        ),
        MiscTriggerSpec::PermanentExerted(_) => (
            "permanent_exerted_trigger",
            "requires runtime Timing::PermanentExerted with linked_exert_program identity matching",
        ),
        MiscTriggerSpec::CombatPlayerAttacked(_) => (
            "combat_player_attacked_trigger",
            "requires runtime Timing::PlayerAttacked with attached-player and attacker/defender seat relations",
        ),
    };
    Ok(Some(MiscTriggerDiagnostic {
        event: ability.event.clone(),
        variant: variant.to_string(),
        active_zone: ability.active_zone.clone(),
        reason: reason.to_string(),
    }))
}

// ===========================================================================
// Strict JSON Helpers
// ===========================================================================

fn as_object<'a>(val: &'a Value, ctx: &str) -> LoweringResult<&'a Map<String, Value>> {
    val.as_object()
        .ok_or_else(|| LoweringError::native(format!("{ctx} must be a JSON object")))
}

fn ensure_exact_keys(obj: &Map<String, Value>, expected: &[&str], ctx: &str) -> LoweringResult<()> {
    for key in obj.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{ctx} contains unexpected key `{key}` (expected {expected:?})"
            )));
        }
    }
    for &key in expected {
        if !obj.contains_key(key) {
            return Err(LoweringError::native(format!(
                "{ctx} missing required key `{key}`"
            )));
        }
    }
    Ok(())
}

fn ensure_allowed_keys(obj: &Map<String, Value>, allowed: &[&str], ctx: &str) -> LoweringResult<()> {
    for key in obj.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{ctx} contains unexpected key `{key}` (allowed {allowed:?})"
            )));
        }
    }
    Ok(())
}

fn req_str(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<String> {
    obj.get(key)
        .and_then(Value::as_str)
        .map(str::to_string)
        .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must be a string")))
}

fn opt_str(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<Option<String>> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(s)) => Ok(Some(s.clone())),
        Some(_) => Err(LoweringError::native(format!(
            "{ctx}.{key} must be a string or null"
        ))),
    }
}

fn req_bool(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<bool> {
    obj.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must be a boolean")))
}

fn req_u32(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<u32> {
    let n = obj
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must be an unsigned integer")))?;
    u32::try_from(n)
        .map_err(|_| LoweringError::native(format!("{ctx}.{key} overflows u32")))
}

fn req_i64(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<i64> {
    obj.get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must be an integer")))
}

fn opt_i64(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<Option<i64>> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Number(n)) => n
            .as_i64()
            .map(Some)
            .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must fit in i64"))),
        Some(_) => Err(LoweringError::native(format!(
            "{ctx}.{key} must be an integer or null"
        ))),
    }
}

fn req_str_vec(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<Vec<String>> {
    let arr = obj
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} must be an array of strings")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item
            .as_str()
            .ok_or_else(|| LoweringError::native(format!("{ctx}.{key} elements must be strings")))?;
        out.push(s.to_string());
    }
    Ok(out)
}

fn opt_str_vec(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<Vec<String>> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Vec::new()),
        Some(_) => req_str_vec(obj, key, ctx),
    }
}

fn parse_clause(val: &Value, ctx: &str) -> LoweringResult<(String, String, Option<Value>)> {
    let obj = as_object(val, ctx)?;
    ensure_allowed_keys(obj, &["field", "op", "value"], ctx)?;
    let field = req_str(obj, "field", ctx)?;
    let op = req_str(obj, "op", ctx)?;
    let value = obj.get("value").cloned();
    Ok((field, op, value))
}

fn flatten_all(val: &Value, out: &mut Vec<Value>, depth: usize) -> LoweringResult<()> {
    if depth > 8 {
        return Err(LoweringError::native(
            "w8g condition `all` nesting exceeded max depth 8",
        ));
    }
    let obj = as_object(val, "condition")?;
    if obj.len() == 1 && obj.contains_key("all") {
        let arr = obj["all"]
            .as_array()
            .ok_or_else(|| LoweringError::native("condition.all must be an array"))?;
        for child in arr {
            flatten_all(child, out, depth + 1)?;
        }
        return Ok(());
    }
    out.push(val.clone());
    Ok(())
}

// ===========================================================================
// Per-Event Parsers
// ===========================================================================

fn parse_state_condition(ability: &AbilityIR) -> LoweringResult<StateConditionSpec> {
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("state.condition missing event_condition"))?;
    let outer = as_object(cond, "state.condition")?;

    let (trigger_val, source_guard) = if outer.contains_key("all") {
        ensure_exact_keys(outer, &["all"], "state.condition")?;
        let arr = outer["all"]
            .as_array()
            .ok_or_else(|| LoweringError::native("state.condition.all must be an array"))?;
        if arr.len() != 2 {
            return Err(LoweringError::native(format!(
                "state.condition.all expected 2 elements, got {}",
                arr.len()
            )));
        }
        let guard_obj = as_object(&arr[1], "state.condition.all[1]")?;
        ensure_exact_keys(
            guard_obj,
            &["condition", "field", "op", "value"],
            "state.condition.all[1]",
        )?;
        let guard = SourceMatchesQueryGuard {
            field: req_str(guard_obj, "field", "state.condition.all[1]")?,
            op: req_str(guard_obj, "op", "state.condition.all[1]")?,
            value: req_bool(guard_obj, "value", "state.condition.all[1]")?,
            condition: guard_obj["condition"].clone(),
        };
        (&arr[0], Some(guard))
    } else {
        (cond, None)
    };

    let trig_obj = as_object(trigger_val, "state.condition.trigger")?;
    ensure_exact_keys(
        trig_obj,
        &["field", "op", "state_trigger", "value"],
        "state.condition.trigger",
    )?;
    if req_str(trig_obj, "field", "state.condition.trigger")? != "fixed_public_state_trigger" {
        return Err(LoweringError::native(
            "state.condition trigger field must be `fixed_public_state_trigger`",
        ));
    }
    if req_str(trig_obj, "op", "state.condition.trigger")? != "truthy" {
        return Err(LoweringError::native(
            "state.condition trigger op must be `truthy`",
        ));
    }
    if !req_bool(trig_obj, "value", "state.condition.trigger")? {
        return Err(LoweringError::native(
            "state.condition trigger value must be `true`",
        ));
    }

    let st_obj = as_object(&trig_obj["state_trigger"], "state.condition.state_trigger")?;
    if st_obj.contains_key("opponent_power_at_least") {
        ensure_exact_keys(
            st_obj,
            &["opponent_power_at_least", "schema_version"],
            "state.condition.state_trigger",
        )?;
        return Ok(StateConditionSpec {
            active_zone: ability.active_zone.clone(),
            trigger_schema_version: req_u32(st_obj, "schema_version", "state_trigger")?,
            condition: StateTriggerBody::OpponentPowerAtLeast {
                opponent_power_at_least: req_i64(
                    st_obj,
                    "opponent_power_at_least",
                    "state_trigger",
                )?,
            },
            source_guard,
        });
    }

    ensure_exact_keys(
        st_obj,
        &["condition", "schema_version"],
        "state.condition.state_trigger",
    )?;
    let trigger_schema_version = req_u32(st_obj, "schema_version", "state_trigger")?;
    let c_obj = as_object(&st_obj["condition"], "state_trigger.condition")?;
    let kind = req_str(c_obj, "kind", "state_trigger.condition")?;
    let condition = match kind.as_str() {
        "query_count_at_most" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "predicate", "quantity", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::QueryCountAtMost {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
                predicate: match c_obj.get("predicate") {
                    None | Some(Value::Null) => None,
                    Some(v) => Some(v.clone()),
                },
                quantity: c_obj["quantity"].clone(),
            }
        }
        "query_count_at_least" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "predicate", "quantity", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::QueryCountAtLeast {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
                predicate: match c_obj.get("predicate") {
                    None | Some(Value::Null) => None,
                    Some(v) => Some(v.clone()),
                },
                quantity: c_obj["quantity"].clone(),
            }
        }
        "source_counter_at_least" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::SourceCounterAtLeast {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: req_str(c_obj, "counter_name", "state_trigger.condition")?,
            }
        }
        "controller_life_at_most" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::ControllerLifeAtMost {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
            }
        }
        "opponent_life_at_most" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::OpponentLifeAtMost {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
            }
        }
        "any_player_hand_count_at_most" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::AnyPlayerHandCountAtMost {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: req_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
            }
        }
        "source_matches_query" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "predicate", "quantity", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::SourceMatchesQuery {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: opt_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
                predicate: c_obj["predicate"].clone(),
                quantity: match c_obj.get("quantity") {
                    None | Some(Value::Null) => None,
                    Some(v) => Some(v.clone()),
                },
            }
        }
        "controller_creature_numeric_exists" => {
            ensure_exact_keys(
                c_obj,
                &["amount", "counter_name", "kind", "predicate", "quantity", "schema_version"],
                "state_trigger.condition",
            )?;
            StateTriggerBody::ControllerCreatureNumericExists {
                schema_version: req_u32(c_obj, "schema_version", "state_trigger.condition")?,
                amount: opt_i64(c_obj, "amount", "state_trigger.condition")?,
                counter_name: opt_str(c_obj, "counter_name", "state_trigger.condition")?,
                predicate: c_obj["predicate"].clone(),
                quantity: match c_obj.get("quantity") {
                    None | Some(Value::Null) => None,
                    Some(v) => Some(v.clone()),
                },
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported state.condition kind `{other}`"
            )));
        }
    };

    Ok(StateConditionSpec {
        active_zone: ability.active_zone.clone(),
        trigger_schema_version,
        condition,
        source_guard,
    })
}

fn parse_permanent_tap(ability: &AbilityIR) -> LoweringResult<PermanentTapSpec> {
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("permanent.tap missing event_condition"))?;
    let mut clauses = Vec::new();
    flatten_all(cond, &mut clauses, 0)?;

    if clauses.is_empty() {
        return Ok(PermanentTapSpec::AnyPermanentTapped {
            active_zone: ability.active_zone.clone(),
        });
    }

    let mut is_self = false;
    let mut power_cost_kinds = Vec::new();
    let mut main_phase_power_cost = None;
    let mut types = Vec::new();
    let mut controller_eq_source = None;
    let mut declared_attacker = None;

    for clause in &clauses {
        let (field, op, val) = parse_clause(clause, "permanent.tap.clause")?;
        match (field.as_str(), op.as_str()) {
            ("card", "eq") => {
                if val.as_ref().and_then(Value::as_str) != Some("$source.ref") {
                    return Err(LoweringError::native(
                        "permanent.tap card eq value must be `$source.ref`",
                    ));
                }
                is_self = true;
            }
            ("power_cost_kind", "in") => {
                let arr = val
                    .as_ref()
                    .and_then(Value::as_array)
                    .ok_or_else(|| LoweringError::native("power_cost_kind must be array"))?;
                for item in arr {
                    let s = item.as_str().ok_or_else(|| {
                        LoweringError::native("power_cost_kind entries must be strings")
                    })?;
                    power_cost_kinds.push(s.to_string());
                }
            }
            ("main_phase_power_cost", "eq") => {
                main_phase_power_cost = Some(
                    val.as_ref()
                        .and_then(Value::as_bool)
                        .ok_or_else(|| LoweringError::native("main_phase_power_cost must be bool"))?,
                );
            }
            ("types", "contains_any") => {
                let arr = val
                    .as_ref()
                    .and_then(Value::as_array)
                    .ok_or_else(|| LoweringError::native("types must be array"))?;
                for item in arr {
                    let s = item
                        .as_str()
                        .ok_or_else(|| LoweringError::native("types entries must be strings"))?;
                    types.push(s.to_string());
                }
            }
            ("controller", "eq") => {
                if val.as_ref().and_then(Value::as_str) != Some("$source.controller") {
                    return Err(LoweringError::native(
                        "permanent.tap controller eq must be `$source.controller`",
                    ));
                }
                controller_eq_source = Some(true);
            }
            ("controller", "ne") => {
                if val.as_ref().and_then(Value::as_str) != Some("$source.controller") {
                    return Err(LoweringError::native(
                        "permanent.tap controller ne must be `$source.controller`",
                    ));
                }
                controller_eq_source = Some(false);
            }
            ("declared_attacker", "eq") => {
                declared_attacker = Some(
                    val.as_ref()
                        .and_then(Value::as_bool)
                        .ok_or_else(|| LoweringError::native("declared_attacker must be bool"))?,
                );
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported permanent.tap clause ({field}, {op})"
                )));
            }
        }
    }

    if is_self
        && power_cost_kinds.is_empty()
        && main_phase_power_cost.is_none()
        && types.is_empty()
        && controller_eq_source.is_none()
        && declared_attacker.is_none()
    {
        return Ok(PermanentTapSpec::SelfTapped {
            active_zone: ability.active_zone.clone(),
        });
    }
    if is_self
        && !power_cost_kinds.is_empty()
        && types.is_empty()
        && controller_eq_source.is_none()
        && declared_attacker.is_none()
    {
        return Ok(PermanentTapSpec::SelfTappedForPowerCost {
            active_zone: ability.active_zone.clone(),
            power_cost_kinds,
            main_phase_power_cost: main_phase_power_cost.unwrap_or(false),
        });
    }
    if !is_self
        && controller_eq_source == Some(false)
        && declared_attacker.is_some()
        && power_cost_kinds.is_empty()
        && main_phase_power_cost.is_none()
    {
        return Ok(PermanentTapSpec::NonAttackingOpponentCreatureTapped {
            active_zone: ability.active_zone.clone(),
            types,
            declared_attacker: declared_attacker.unwrap_or(false),
        });
    }
    if !is_self
        && controller_eq_source == Some(true)
        && !types.is_empty()
        && power_cost_kinds.is_empty()
        && main_phase_power_cost.is_none()
        && declared_attacker.is_none()
    {
        return Ok(PermanentTapSpec::ControlledArtifactTapped {
            active_zone: ability.active_zone.clone(),
            types,
        });
    }

    Err(LoweringError::native(
        "unrecognized permanent.tap clause combination",
    ))
}

fn parse_draw_handler(handler: &Value) -> LoweringResult<DrawReplacementSpec> {
    let obj = as_object(handler, "draw.handler")?;
    if req_str(obj, "event", "draw.handler")? != "draw" {
        return Err(LoweringError::native("draw.handler event must be `draw`"));
    }
    let schema_version = req_u32(obj, "schema_version", "draw.handler")?;
    let handler_id = req_str(obj, "handler_id", "draw.handler")?;
    let mod_val = obj
        .get("modification")
        .ok_or_else(|| LoweringError::native("draw.handler missing required key `modification`"))?;
    let mod_obj = as_object(mod_val, "draw.handler.modification")?;

    match handler_id.as_str() {
        "replacement.draw.dredge.v1" => {
            ensure_exact_keys(
                obj,
                &["event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            ensure_exact_keys(mod_obj, &["mill_count"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::Dredge {
                schema_version,
                mill_count: req_u32(mod_obj, "mill_count", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.multiply.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["factor"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::Multiply {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                factor: req_u32(mod_obj, "factor", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.multiply_after_first.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["factor"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::MultiplyAfterFirst {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                factor: req_u32(mod_obj, "factor", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.multiply.empty_hand.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["factor"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::MultiplyEmptyHand {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                factor: req_u32(mod_obj, "factor", "draw.handler.modification")?,
            })
        }
        "replacement.draw.discard_or_mill_after_first.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["operation"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::DiscardOrMillAfterFirst {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.win_empty_library.v1" => {
            ensure_exact_keys(
                obj,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "requires_complete_card_program",
                    "schema_version",
                ],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(
                cond,
                &["affected_player_relation", "library_size"],
                "draw.handler.condition",
            )?;
            ensure_exact_keys(mod_obj, &["operation"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::WinEmptyLibrary {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                library_size: req_u32(cond, "library_size", "draw.condition")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
                requires_complete_card_program: req_bool(
                    obj,
                    "requires_complete_card_program",
                    "draw.handler",
                )?,
            })
        }
        "replacement.draw.controller_library_choice.v1" => {
            ensure_exact_keys(
                obj,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "requires_complete_card_program",
                    "schema_version",
                ],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["operation"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::ControllerLibraryChoice {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
                requires_complete_card_program: req_bool(
                    obj,
                    "requires_complete_card_program",
                    "draw.handler",
                )?,
            })
        }
        "replacement.draw.controller_library_random_bottom.v2" => {
            ensure_exact_keys(
                obj,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "requires_complete_card_program",
                    "schema_version",
                ],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(
                mod_obj,
                &["operation", "remainder_order"],
                "draw.handler.modification",
            )?;
            Ok(DrawReplacementSpec::ControllerLibraryRandomBottom {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
                remainder_order: req_str(mod_obj, "remainder_order", "draw.handler.modification")?,
                requires_complete_card_program: req_bool(
                    obj,
                    "requires_complete_card_program",
                    "draw.handler",
                )?,
            })
        }
        "replacement.draw.result.exile_top_turn_play.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["operation"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::ExileTopTurnPlay {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.linked_exile_turn_play.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(
                mod_obj,
                &["ability_pair", "operation"],
                "draw.handler.modification",
            )?;
            Ok(DrawReplacementSpec::LinkedExileTurnPlay {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                ability_pair: req_str(mod_obj, "ability_pair", "draw.handler.modification")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
            })
        }
        "replacement.draw.result.opponent_top_face_down_linked_play.v1" => {
            ensure_exact_keys(
                obj,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "requires_complete_card_program",
                    "schema_version",
                ],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(
                mod_obj,
                &["ability_pair", "operation"],
                "draw.handler.modification",
            )?;
            Ok(DrawReplacementSpec::OpponentTopFaceDownLinkedPlay {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                ability_pair: req_str(mod_obj, "ability_pair", "draw.handler.modification")?,
                operation: req_str(mod_obj, "operation", "draw.handler.modification")?,
                requires_complete_card_program: req_bool(
                    obj,
                    "requires_complete_card_program",
                    "draw.handler",
                )?,
            })
        }
        "replacement.draw.result.redirect_after_first.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "modification", "schema_version"],
                "draw.handler",
            )?;
            let cond = as_object(&obj["condition"], "draw.handler.condition")?;
            ensure_exact_keys(cond, &["affected_player_relation"], "draw.handler.condition")?;
            ensure_exact_keys(mod_obj, &["recipient"], "draw.handler.modification")?;
            Ok(DrawReplacementSpec::RedirectAfterFirst {
                schema_version,
                affected_player_relation: req_str(cond, "affected_player_relation", "draw.condition")?,
                recipient: req_str(mod_obj, "recipient", "draw.handler.modification")?,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported draw replacement handler `{other}`"
        ))),
    }
}

fn parse_creature_enter(ability: &AbilityIR) -> LoweringResult<CreatureEnterSpec> {
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("creature.enter missing event_condition"))?;
    let obj = as_object(cond, "creature.enter")?;
    if obj.contains_key("all") {
        let mut clauses = Vec::new();
        flatten_all(cond, &mut clauses, 0)?;
        if clauses.len() == 4 {
            let mut has_ctrl = false;
            let mut has_ne_self = false;
            let mut has_non_token = false;
            let mut has_noncast_copy = false;
            for c in &clauses {
                let (f, op, v) = parse_clause(c, "creature.enter.clause")?;
                match (f.as_str(), op.as_str()) {
                    ("controller", "eq") => {
                        has_ctrl = v.as_ref().and_then(Value::as_str) == Some("$source.controller");
                    }
                    ("card", "ne") => {
                        has_ne_self = v.as_ref().and_then(Value::as_str) == Some("$source.ref");
                    }
                    ("token", "eq") => {
                        has_non_token = v.as_ref().and_then(Value::as_bool) == Some(false);
                    }
                    ("noncast_creature_entry_copy", "eq") => {
                        has_noncast_copy = v.as_ref().and_then(Value::as_bool) == Some(true);
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported creature.enter clause ({f}, {op})"
                        )));
                    }
                }
            }
            if has_ctrl && has_ne_self && has_non_token && has_noncast_copy {
                return Ok(CreatureEnterSpec::NoncastControlledOtherCreatureCopy {
                    active_zone: ability.active_zone.clone(),
                });
            }
        }
        return Err(LoweringError::native(
            "unrecognized creature.enter `all` conjunction",
        ));
    }

    let field = req_str(obj, "field", "creature.enter")?;
    match field.as_str() {
        "evolve_entered_creature_is_larger" => {
            ensure_exact_keys(obj, &["field", "op"], "creature.enter")?;
            if req_str(obj, "op", "creature.enter")? != "truthy" {
                return Err(LoweringError::native("evolve op must be `truthy`"));
            }
            Ok(CreatureEnterSpec::EvolveLarger {
                active_zone: ability.active_zone.clone(),
            })
        }
        "source_attached_player" => {
            ensure_exact_keys(obj, &["field", "op", "value"], "creature.enter")?;
            if req_str(obj, "op", "creature.enter")? != "eq"
                || req_str(obj, "value", "creature.enter")? != "$context.controller"
            {
                return Err(LoweringError::native(
                    "creature.enter source_attached_player must equal `$context.controller`",
                ));
            }
            Ok(CreatureEnterSpec::AttachedPlayerCreatureEntered {
                active_zone: ability.active_zone.clone(),
            })
        }
        "other_creatures_on_battlefield_at_least" => {
            ensure_exact_keys(obj, &["field", "minimum", "op", "value"], "creature.enter")?;
            if req_str(obj, "op", "creature.enter")? != "eq"
                || !req_bool(obj, "value", "creature.enter")?
            {
                return Err(LoweringError::native(
                    "creature.enter other_creatures_on_battlefield_at_least must be eq true",
                ));
            }
            Ok(CreatureEnterSpec::OtherCreaturesOnBattlefieldAtLeast {
                active_zone: ability.active_zone.clone(),
                minimum: req_u32(obj, "minimum", "creature.enter")?,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported creature.enter field `{other}`"
        ))),
    }
}

fn parse_permanent_exerted(ability: &AbilityIR) -> LoweringResult<PermanentExertedSpec> {
    let Some(cond) = ability.event_condition.as_ref() else {
        return Ok(PermanentExertedSpec::AnyPermanentExerted {
            active_zone: ability.active_zone.clone(),
        });
    };
    if cond.is_null() {
        return Ok(PermanentExertedSpec::AnyPermanentExerted {
            active_zone: ability.active_zone.clone(),
        });
    }
    let mut clauses = Vec::new();
    flatten_all(cond, &mut clauses, 0)?;
    if clauses.len() != 2 {
        return Err(LoweringError::native(format!(
            "permanent.exerted expected 2 clauses, got {}",
            clauses.len()
        )));
    }
    let (f0, op0, v0) = parse_clause(&clauses[0], "permanent.exerted[0]")?;
    let (f1, op1, v1) = parse_clause(&clauses[1], "permanent.exerted[1]")?;
    if f0 != "card" || op0 != "eq" || v0.as_ref().and_then(Value::as_str) != Some("$source.ref") {
        return Err(LoweringError::native(
            "permanent.exerted[0] must be card == $source.ref",
        ));
    }
    if f1 != "linked_exert_program" || op1 != "eq" {
        return Err(LoweringError::native(
            "permanent.exerted[1] must be linked_exert_program eq",
        ));
    }
    let linked = v1
        .as_ref()
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("linked_exert_program must be a string"))?
        .to_string();
    Ok(PermanentExertedSpec::SelfLinkedExertProgram {
        active_zone: ability.active_zone.clone(),
        linked_exert_program: linked,
    })
}

fn parse_token_descriptor(val: &Value, ctx: &str) -> LoweringResult<TokenTemplateDescriptor> {
    let obj = as_object(val, ctx)?;
    ensure_allowed_keys(
        obj,
        &[
            "ability_profile",
            "colors",
            "display_text",
            "keywords",
            "literal_token_name_version",
            "name",
            "power",
            "toughness",
            "type_line",
        ],
        ctx,
    )?;
    Ok(TokenTemplateDescriptor {
        name: req_str(obj, "name", ctx)?,
        type_line: req_str(obj, "type_line", ctx)?,
        literal_token_name_version: req_u32(obj, "literal_token_name_version", ctx)?,
        ability_profile: opt_str(obj, "ability_profile", ctx)?,
        display_text: opt_str(obj, "display_text", ctx)?,
        colors: opt_str_vec(obj, "colors", ctx)?,
        keywords: opt_str_vec(obj, "keywords", ctx)?,
        power: opt_str(obj, "power", ctx)?,
        toughness: opt_str(obj, "toughness", ctx)?,
    })
}

fn parse_token_create_handler(handler: &Value) -> LoweringResult<TokenCreateReplacementSpec> {
    let obj = as_object(handler, "token.create.handler")?;
    if req_str(obj, "event", "token.create.handler")? != "token.create" {
        return Err(LoweringError::native(
            "token.create.handler event must be `token.create`",
        ));
    }
    let schema_version = req_u32(obj, "schema_version", "token.create.handler")?;
    let handler_id = req_str(obj, "handler_id", "token.create.handler")?;

    match handler_id.as_str() {
        "replacement.token.additional.v2" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "quantity", "schema_version", "token"],
                "token.create.handler",
            )?;
            let cond = as_object(&obj["condition"], "token.create.condition")?;
            ensure_exact_keys(
                cond,
                &["created_subtypes_all", "created_types_all", "event_controller"],
                "token.create.condition",
            )?;
            Ok(TokenCreateReplacementSpec::AdditionalV2 {
                schema_version,
                event_controller: req_str(cond, "event_controller", "token.create.condition")?,
                created_types_all: req_str_vec(cond, "created_types_all", "token.create.condition")?,
                created_subtypes_all: req_str_vec(
                    cond,
                    "created_subtypes_all",
                    "token.create.condition",
                )?,
                quantity: req_u32(obj, "quantity", "token.create.handler")?,
                token: parse_token_descriptor(&obj["token"], "token.create.token")?,
            })
        }
        "replacement.token.additional.v3" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "quantity", "schema_version", "token"],
                "token.create.handler",
            )?;
            let cond = as_object(&obj["condition"], "token.create.condition")?;
            ensure_exact_keys(
                cond,
                &["created_subtypes_all", "created_types_all", "event_controller"],
                "token.create.condition",
            )?;
            Ok(TokenCreateReplacementSpec::AdditionalV3 {
                schema_version,
                event_controller: req_str(cond, "event_controller", "token.create.condition")?,
                created_types_all: req_str_vec(cond, "created_types_all", "token.create.condition")?,
                created_subtypes_all: req_str_vec(
                    cond,
                    "created_subtypes_all",
                    "token.create.condition",
                )?,
                quantity_mode: req_str(obj, "quantity", "token.create.handler")?,
                token: parse_token_descriptor(&obj["token"], "token.create.token")?,
            })
        }
        "replacement.token.quantity.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "multiplier", "schema_version"],
                "token.create.handler",
            )?;
            let cond = as_object(&obj["condition"], "token.create.condition")?;
            ensure_allowed_keys(
                cond,
                &["effect_generated", "event_controller"],
                "token.create.condition",
            )?;
            let effect_generated = match cond.get("effect_generated") {
                None => None,
                Some(Value::Bool(b)) => Some(*b),
                Some(_) => {
                    return Err(LoweringError::native(
                        "token.create.condition.effect_generated must be bool",
                    ));
                }
            };
            Ok(TokenCreateReplacementSpec::QuantityV1 {
                schema_version,
                event_controller: req_str(cond, "event_controller", "token.create.condition")?,
                effect_generated,
                multiplier: req_u32(obj, "multiplier", "token.create.handler")?,
            })
        }
        "replacement.token.global_quantity.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "event", "handler_id", "multiplier", "schema_version"],
                "token.create.handler",
            )?;
            let cond = as_object(&obj["condition"], "token.create.condition")?;
            ensure_exact_keys(cond, &[], "token.create.condition")?;
            Ok(TokenCreateReplacementSpec::GlobalQuantityV1 {
                schema_version,
                multiplier: req_u32(obj, "multiplier", "token.create.handler")?,
            })
        }
        "replacement.token.creature-definition.v1" => {
            ensure_exact_keys(
                obj,
                &["condition", "definition", "event", "handler_id", "schema_version"],
                "token.create.handler",
            )?;
            let cond = as_object(&obj["condition"], "token.create.condition")?;
            ensure_exact_keys(
                cond,
                &["created_types", "event_controller"],
                "token.create.condition",
            )?;
            Ok(TokenCreateReplacementSpec::CreatureDefinitionV1 {
                schema_version,
                event_controller: req_str(cond, "event_controller", "token.create.condition")?,
                created_types: req_str_vec(cond, "created_types", "token.create.condition")?,
                definition: parse_token_descriptor(&obj["definition"], "token.create.definition")?,
            })
        }
        "replacement.token.choose_creature_definition.v1" => {
            ensure_exact_keys(
                obj,
                &["event", "event_controller", "handler_id", "schema_version"],
                "token.create.handler",
            )?;
            Ok(TokenCreateReplacementSpec::ChooseCreatureDefinitionV1 {
                schema_version,
                event_controller: req_str(obj, "event_controller", "token.create.handler")?,
            })
        }
        "replacement.token.predefined-artifact-set.v1" => {
            ensure_exact_keys(
                obj,
                &["event", "event_controller", "handler_id", "schema_version"],
                "token.create.handler",
            )?;
            Ok(TokenCreateReplacementSpec::PredefinedArtifactSetV1 {
                schema_version,
                event_controller: req_str(obj, "event_controller", "token.create.handler")?,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported token.create replacement handler `{other}`"
        ))),
    }
}

fn parse_combat_player_attacked(ability: &AbilityIR) -> LoweringResult<CombatPlayerAttackedSpec> {
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("combat.player_attacked missing event_condition"))?;
    let obj = as_object(cond, "combat.player_attacked")?;

    if obj.contains_key("all") {
        ensure_exact_keys(obj, &["all"], "combat.player_attacked")?;
        let arr = obj["all"]
            .as_array()
            .ok_or_else(|| LoweringError::native("combat.player_attacked.all must be array"))?;
        if arr.len() != 2 {
            return Err(LoweringError::native(
                "combat.player_attacked.all expected 2 clauses",
            ));
        }
        let (f0, op0, v0) = parse_clause(&arr[0], "combat.player_attacked[0]")?;
        let (f1, op1, v1) = parse_clause(&arr[1], "combat.player_attacked[1]")?;
        if f0 == "player"
            && op0 == "ne"
            && v0.as_ref().and_then(Value::as_str) == Some("$source.controller")
            && f1 == "defender"
            && op1 == "ne"
            && v1.as_ref().and_then(Value::as_str) == Some("$source.controller")
        {
            return Ok(CombatPlayerAttackedSpec::NeitherAttackerNorDefenderIsController {
                active_zone: ability.active_zone.clone(),
            });
        }
        return Err(LoweringError::native(
            "unrecognized combat.player_attacked `all` clauses",
        ));
    }

    ensure_exact_keys(obj, &["field", "op", "value"], "combat.player_attacked")?;
    let field = req_str(obj, "field", "combat.player_attacked")?;
    let op = req_str(obj, "op", "combat.player_attacked")?;
    match field.as_str() {
        "source_attached_player" => {
            if op != "eq" || req_str(obj, "value", "combat.player_attacked")? != "$context.defender"
            {
                return Err(LoweringError::native(
                    "combat.player_attacked source_attached_player must equal `$context.defender`",
                ));
            }
            Ok(CombatPlayerAttackedSpec::AttachedPlayerAttacked {
                active_zone: ability.active_zone.clone(),
            })
        }
        "defender_is_source_opponent" => {
            if op != "eq" || !req_bool(obj, "value", "combat.player_attacked")? {
                return Err(LoweringError::native(
                    "combat.player_attacked defender_is_source_opponent must be eq true",
                ));
            }
            Ok(CombatPlayerAttackedSpec::DefenderIsSourceOpponent {
                active_zone: ability.active_zone.clone(),
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported combat.player_attacked field `{other}`"
        ))),
    }
}

// ===========================================================================
// Unit Tests (5 focused tests)
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn mk_ability(event: &str, active_zone: &str, event_condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition,
            ..AbilityIR::default()
        }
    }

    #[test]
    fn gates_below_schema_v6_and_rejects_unknown_fields() {
        let ab = mk_ability(
            "creature.enter",
            "battlefield",
            Some(json!({"field": "evolve_entered_creature_is_larger", "op": "truthy"})),
        );
        assert!(parse_w8_trig_misc_event(5, &ab).unwrap().is_none());

        let bad = mk_ability(
            "creature.enter",
            "battlefield",
            Some(json!({"field": "evolve_entered_creature_is_larger", "op": "truthy", "extra": 1})),
        );
        assert!(parse_w8_trig_misc_event(6, &bad).is_err());

        let mut with_limit = ab.clone();
        with_limit.trigger_limit = Some(json!({"per_turn": 1}));
        assert!(parse_w8_trig_misc_event(6, &with_limit).is_err());
    }

    #[test]
    fn parses_combat_player_attacked_and_creature_enter_shapes() {
        let curse = mk_ability(
            "combat.player_attacked",
            "battlefield",
            Some(json!({"field": "source_attached_player", "op": "eq", "value": "$context.defender"})),
        );
        assert_eq!(
            parse_w8_trig_misc_event(6, &curse).unwrap(),
            Some(MiscTriggerSpec::CombatPlayerAttacked(
                CombatPlayerAttackedSpec::AttachedPlayerAttacked {
                    active_zone: "battlefield".to_string(),
                }
            ))
        );

        let karazikar = mk_ability(
            "combat.player_attacked",
            "battlefield",
            Some(json!({"all": [
                {"field": "player", "op": "ne", "value": "$source.controller"},
                {"field": "defender", "op": "ne", "value": "$source.controller"}
            ]})),
        );
        assert_eq!(
            parse_w8_trig_misc_event(6, &karazikar).unwrap(),
            Some(MiscTriggerSpec::CombatPlayerAttacked(
                CombatPlayerAttackedSpec::NeitherAttackerNorDefenderIsController {
                    active_zone: "battlefield".to_string(),
                }
            ))
        );

        let portcullis = mk_ability(
            "creature.enter",
            "battlefield",
            Some(json!({"field": "other_creatures_on_battlefield_at_least", "minimum": 2, "op": "eq", "value": true})),
        );
        assert_eq!(
            parse_w8_trig_misc_event(6, &portcullis).unwrap(),
            Some(MiscTriggerSpec::CreatureEnter(
                CreatureEnterSpec::OtherCreaturesOnBattlefieldAtLeast {
                    active_zone: "battlefield".to_string(),
                    minimum: 2,
                }
            ))
        );
    }

    #[test]
    fn parses_permanent_tap_and_exerted_shapes() {
        let velocitaur = mk_ability(
            "permanent.tap",
            "battlefield",
            Some(json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "power_cost_kind", "op": "in", "value": ["crew", "saddle"]},
                {"field": "main_phase_power_cost", "op": "eq", "value": true}
            ]})),
        );
        assert_eq!(
            parse_w8_trig_misc_event(6, &velocitaur).unwrap(),
            Some(MiscTriggerSpec::PermanentTap(
                PermanentTapSpec::SelfTappedForPowerCost {
                    active_zone: "battlefield".to_string(),
                    power_cost_kinds: vec!["crew".to_string(), "saddle".to_string()],
                    main_phase_power_cost: true,
                }
            ))
        );

        let exert = mk_ability(
            "permanent.exerted",
            "battlefield",
            Some(json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "linked_exert_program", "op": "eq", "value": "prog:trigger:front:n2"}
            ]})),
        );
        assert_eq!(
            parse_w8_trig_misc_event(6, &exert).unwrap(),
            Some(MiscTriggerSpec::PermanentExerted(
                PermanentExertedSpec::SelfLinkedExertProgram {
                    active_zone: "battlefield".to_string(),
                    linked_exert_program: "prog:trigger:front:n2".to_string(),
                }
            ))
        );
    }

    #[test]
    fn parses_state_condition_and_delegates_permanent_graveyard() {
        let nine_lives = mk_ability(
            "state.condition",
            "battlefield",
            Some(json!({
                "field": "fixed_public_state_trigger",
                "op": "truthy",
                "value": true,
                "state_trigger": {
                    "schema_version": 3,
                    "condition": {
                        "kind": "source_counter_at_least",
                        "schema_version": 1,
                        "amount": 9,
                        "counter_name": "incarnation"
                    }
                }
            })),
        );
        let parsed = parse_w8_trig_misc_event(6, &nine_lives).unwrap().unwrap();
        assert!(matches!(
            parsed,
            MiscTriggerSpec::StateCondition(StateConditionSpec {
                trigger_schema_version: 3,
                condition: StateTriggerBody::SourceCounterAtLeast { amount: 9, .. },
                source_guard: None,
                ..
            })
        ));

        let haunted = mk_ability(
            "permanent.graveyard",
            "exile",
            Some(json!({"field": "haunted_permanent_departure", "op": "eq", "value": true})),
        );
        assert_eq!(parse_w8_trig_misc_event(6, &haunted).unwrap(), None);
    }

    #[test]
    fn parses_draw_and_token_create_replacement_handlers() {
        let mut draw_ab = mk_ability("draw", "graveyard", None);
        draw_ab.handlers = vec![json!({
            "event": "draw",
            "handler_id": "replacement.draw.dredge.v1",
            "modification": {"mill_count": 3},
            "schema_version": 1
        })];
        let draw_specs = parse_w8_replacement_misc_event(6, &draw_ab)
            .unwrap()
            .unwrap();
        assert_eq!(
            draw_specs,
            vec![MiscReplacementSpec::Draw(DrawReplacementSpec::Dredge {
                schema_version: 1,
                mill_count: 3,
            })]
        );

        let mut token_ab = mk_ability("token.create", "battlefield", None);
        token_ab.handlers = vec![json!({
            "condition": {"effect_generated": true, "event_controller": "source_controller"},
            "event": "token.create",
            "handler_id": "replacement.token.quantity.v1",
            "multiplier": 2,
            "schema_version": 1
        })];
        let token_specs = parse_w8_replacement_misc_event(6, &token_ab)
            .unwrap()
            .unwrap();
        assert_eq!(
            token_specs,
            vec![MiscReplacementSpec::TokenCreate(
                TokenCreateReplacementSpec::QuantityV1 {
                    schema_version: 1,
                    event_controller: "source_controller".to_string(),
                    effect_generated: Some(true),
                    multiplier: 2,
                }
            )]
        );
    }
}
