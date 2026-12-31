//! W8_HOOKLIST:
//! Additive zero-compile Wave 8H submodule for the 12 commander-legal combat,
//! exploit, life-change, land-play, graveyard-entry, crime, turn-step-skip,
//! miracle, counter-put, and damage-received envelopes mined from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`.
//!
//! ### Exact hook for `src/game/lowering/mod.rs` (DO NOT apply automatically)
//! ```rust,ignore
//! pub mod w8_trig_combat_crime;
//! ```
//!
//! ### Exact hooks for `src/game/lowering/triggers.rs` (DO NOT apply automatically)
//! Inside `lower_trigger(ctx, ability)` (after existing `w9_damage_filter`,
//! `w8_trig_dies_combat`, and legacy matchers, before final `Ok(None)`), for
//! `schema_version >= 6`:
//! ```rust,ignore
//! if schema_version >= 6 {
//!     if let Some(spec) =
//!         super::w8_trig_combat_crime::parse_w8_trig_combat_crime(schema_version, ability)?
//!     {
//!         return Err(super::context::LoweringError::native(format!(
//!             "w8_trig_combat_crime parsed strict spec for '{}' (requires runtime lowering arm): {}",
//!             ability.event,
//!             spec.kind_name()
//!         )));
//!     }
//! }
//! ```
//!
//! ### Exact hooks for static/replacement lowering (`src/game/lowering/entry.rs` or `continuous.rs`)
//! Three of the 12 event families appear in `corpus_enriched_jsonl` as
//! `kind == "static"` with `runtime.handlers`:
//! - `life.change` (19 findings / 19 cards) — `replacement.life.*` handlers
//! - `turn.step.skip` (19 findings / 19 cards) — `participation.turn-step.*` handlers
//! - `draw.miracle_reveal` (18 findings / 18 cards) — `action.draw.miracle-reveal.v1`
//! Call `parse_w8_trig_combat_crime(schema_version, ability)` before the final
//! unsupported-static fallback to preserve strict, validated handler specs.
//!
//! ### Covered event families (mined from Wave 7 final results + enriched corpus)
//! 1. `creature.blocks` (46 non-lowered findings / 46 cards, 35 lowered)
//! 2. `creature.exploits.self` (19 non-lowered findings / 19 cards, 0 lowered)
//! 3. `life.change` (19 non-lowered findings / 19 cards, 0 lowered; static handler)
//! 4. `land.played` (19 non-lowered findings / 18 cards, 0 lowered)
//! 5. `card.enter_graveyard` (19 non-lowered findings / 19 cards, 0 lowered)
//! 6. `player.committed_crime` (18 non-lowered findings / 18 cards, 0 lowered)
//! 7. `turn.step.skip` (19 non-lowered findings / 19 cards, 0 lowered; static handler)
//! 8. `draw.miracle_reveal` (18 non-lowered findings / 18 cards, 0 lowered; static handler)
//! 9. `card.draw.miracle_revealed.self` (18 non-lowered findings / 18 cards, 0 lowered)
//! 10. `counter.put` (23 non-lowered findings / 23 cards, 16 lowered)
//! 11. `creature.becomes_blocked` (47 non-lowered findings / 46 cards, 30 lowered)
//! 12. `damage.received` (58 non-lowered findings / 58 cards, 26 lowered)
//!
//! ### Strictness invariants
//! - Strictly gated on `schema_version >= 6` (returns `Ok(None)` for `< 6`).
//! - All exported spec structs use `#[serde(deny_unknown_fields)]`.
//! - Exact-key validation rejects unrecognized keys on condition objects,
//!   query objects, handler payloads, and trigger-limit envelopes.
//! - Never conflates JSON booleans (`true`/`false`) with integers (`1`/`0`).
//! - Zero shortcuts, zero card-name dispatch, zero `todo!`/`unimplemented!`.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};
use super::input::AbilityIR;

pub const W8_TRIG_COMBAT_CRIME_EVENTS: &[&str] = &[
    "creature.blocks",
    "creature.exploits.self",
    "life.change",
    "land.played",
    "card.enter_graveyard",
    "player.committed_crime",
    "turn.step.skip",
    "draw.miracle_reveal",
    "card.draw.miracle_revealed.self",
    "counter.put",
    "creature.becomes_blocked",
    "damage.received",
];

const MAX_CONDITION_DEPTH: usize = 8;

/// Returns `true` if `event` belongs to the Wave 8H combat/crime/miracle group.
pub fn is_w8_trig_combat_crime_event(event: &str) -> bool {
    W8_TRIG_COMBAT_CRIME_EVENTS.contains(&event)
}

/// Strict typed specification for all 12 Wave 8H trigger and static-handler families.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CombatCrimeTriggerSpec {
    CreatureBlocks(CreatureBlocksSpec),
    CreatureExploitsSelf(CreatureExploitsSelfSpec),
    LifeChange(LifeChangeReplacementSpec),
    LandPlayed(LandPlayedSpec),
    CardEnterGraveyard(CardEnterGraveyardSpec),
    PlayerCommittedCrime(PlayerCommittedCrimeSpec),
    TurnStepSkip(TurnStepSkipSpec),
    DrawMiracleReveal(MiracleRevealActionSpec),
    MiracleRevealedSelf(MiracleRevealedSelfTriggerSpec),
    CounterPut(CounterPutSpec),
    CreatureBecomesBlocked(CreatureBecomesBlockedSpec),
    DamageReceived(DamageReceivedSpec),
}

impl CombatCrimeTriggerSpec {
    pub fn kind_name(&self) -> &'static str {
        match self {
            Self::CreatureBlocks(_) => "creature.blocks",
            Self::CreatureExploitsSelf(_) => "creature.exploits.self",
            Self::LifeChange(_) => "life.change",
            Self::LandPlayed(_) => "land.played",
            Self::CardEnterGraveyard(_) => "card.enter_graveyard",
            Self::PlayerCommittedCrime(_) => "player.committed_crime",
            Self::TurnStepSkip(_) => "turn.step.skip",
            Self::DrawMiracleReveal(_) => "draw.miracle_reveal",
            Self::MiracleRevealedSelf(_) => "card.draw.miracle_revealed.self",
            Self::CounterPut(_) => "counter.put",
            Self::CreatureBecomesBlocked(_) => "creature.becomes_blocked",
            Self::DamageReceived(_) => "damage.received",
        }
    }
}

/// Typed `trigger_limit` envelopes observed on Wave 8H triggered abilities.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerLimitSpec {
    OncePerTurn { schema_version: u32 },
    OptionalResultOncePerTurn { schema_version: u32 },
}

// ---------------------------------------------------------------------------
// 1. creature.blocks
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockSubjectKind {
    Any,
    SelfRef,
    AttachedTarget,
    ControlledWithKeyword,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockCounterpartQuery {
    #[serde(default)]
    pub types_all: Vec<String>,
    #[serde(default)]
    pub types_any: Vec<String>,
    #[serde(default)]
    pub excluded_types: Vec<String>,
    #[serde(default)]
    pub subtypes_all: Vec<String>,
    #[serde(default)]
    pub subtypes_any: Vec<String>,
    #[serde(default)]
    pub excluded_subtypes: Vec<String>,
    #[serde(default)]
    pub supertypes_all: Vec<String>,
    #[serde(default)]
    pub excluded_supertypes: Vec<String>,
    #[serde(default)]
    pub colors_all: Vec<String>,
    #[serde(default)]
    pub colors_any: Vec<String>,
    #[serde(default)]
    pub colors_none: Vec<String>,
    #[serde(default)]
    pub keywords_all: Vec<String>,
    #[serde(default)]
    pub keywords_none: Vec<String>,
    #[serde(default)]
    pub zones: Vec<String>,
    #[serde(default)]
    pub controller: Option<String>,
    #[serde(default)]
    pub owner: Option<String>,
    #[serde(default)]
    pub excluded_controllers: Vec<String>,
    #[serde(default)]
    pub exclude_ref: Option<String>,
    #[serde(default)]
    pub include_phased_out: bool,
    #[serde(default)]
    pub known_to_actor: Option<bool>,
    #[serde(default)]
    pub tapped: Option<bool>,
    #[serde(default)]
    pub token: Option<bool>,
    #[serde(default)]
    pub colorless: Option<bool>,
    #[serde(default)]
    pub commander: Option<bool>,
    #[serde(default)]
    pub minimum_color_count: Option<u32>,
    #[serde(default)]
    pub numeric_characteristic: Option<Value>,
    #[serde(default)]
    pub state_predicate: Option<Value>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureBlocksSpec {
    pub active_zone: String,
    pub subject: BlockSubjectKind,
    pub require_blocked_attacker: bool,
    pub required_keywords: Vec<String>,
    pub counterpart_query: Option<BlockCounterpartQuery>,
}

// ---------------------------------------------------------------------------
// 2. creature.exploits.self
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureExploitsSelfSpec {
    pub active_zone: String,
}

// ---------------------------------------------------------------------------
// 3. life.change (static replacement handlers)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeChangeHandlerKind {
    GainAddition,
    GainMultiplier,
    GainMultiplierLowLife,
    GainMultiplierAllToZero,
    GainToLossOpponent,
    LossMultiplierOpponentOwnTurn,
    RadiationLossToGain,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeChangeCondition {
    pub affected_player_relation: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeChangeModification {
    #[serde(default)]
    pub addition: Option<i64>,
    #[serde(default)]
    pub multiplier: Option<i64>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeChangeReplacementSpec {
    pub active_zone: String,
    pub handler_kind: LifeChangeHandlerKind,
    pub schema_version: u32,
    pub condition: Option<LifeChangeCondition>,
    pub modification: Option<LifeChangeModification>,
}

// ---------------------------------------------------------------------------
// 4. land.played
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandPlayedPlayerScope {
    AnyPlayer,
    Controller,
    Opponent,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LandPlayedSpec {
    pub active_zone: String,
    pub player_scope: LandPlayedPlayerScope,
    pub physical_card_only: Option<bool>,
    pub from_zone: Option<String>,
    pub fixed_public_state_condition: Option<Value>,
}

// ---------------------------------------------------------------------------
// 5. card.enter_graveyard
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardOwnerScope {
    AnyOwner,
    Controller,
    Opponent,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardEnterGraveyardSpec {
    pub active_zone: String,
    pub owner_scope: GraveyardOwnerScope,
    pub token_filter: Option<bool>,
    pub exclude_self: bool,
    pub from_zone: Option<String>,
    pub types_any: Vec<String>,
    pub colors_any: Vec<String>,
    pub trigger_limit: Option<TriggerLimitSpec>,
}

// ---------------------------------------------------------------------------
// 6. player.committed_crime
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CrimePlayerScope {
    Controller,
    Opponent,
    Owner,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerCommittedCrimeSpec {
    pub active_zone: String,
    pub player_scope: CrimePlayerScope,
    pub require_controller_active_player: bool,
    pub trigger_limit: Option<TriggerLimitSpec>,
}

// ---------------------------------------------------------------------------
// 7. turn.step.skip (static participation handlers)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnStepSkipHandlerKind {
    StepSkip,
    OpponentExtraTurnSkip,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnStepSkipScope {
    SourceController,
    SourceOpponents,
    AllPlayers,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnStepKind {
    Untap,
    Upkeep,
    Draw,
    ExtraTurn,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnStepSkipSpec {
    pub active_zone: String,
    pub handler_kind: TurnStepSkipHandlerKind,
    pub schema_version: u32,
    pub scope: TurnStepSkipScope,
    pub step: TurnStepKind,
    pub requires_empty_hand: bool,
}

// ---------------------------------------------------------------------------
// 8 & 9. draw.miracle_reveal / card.draw.miracle_revealed.self
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleManaCost {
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleCostSpec {
    pub cost_text: String,
    pub mana_cost: MiracleManaCost,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleRevealActionSpec {
    pub active_zone: String,
    pub schema_version: u32,
    pub cost: MiracleCostSpec,
    pub requires_complete_card_program: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MiracleRevealedSelfTriggerSpec {
    pub active_zone: String,
    pub schema_version: u32,
    pub cost: MiracleCostSpec,
    pub requires_complete_card_program: bool,
}

// ---------------------------------------------------------------------------
// 10. counter.put
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterPutSubjectKind {
    Any,
    SelfRef,
    Other,
    Controlled,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterPutSpec {
    pub active_zone: String,
    pub placing_player_controller: bool,
    pub counter_kind: Option<String>,
    pub counter_kind_index: Option<u32>,
    pub subject: CounterPutSubjectKind,
    pub types_any: Vec<String>,
    pub excluded_subtypes_any: Vec<String>,
    pub colorless_only: bool,
    pub min_amount: Option<u32>,
    pub trigger_limit: Option<TriggerLimitSpec>,
}

// ---------------------------------------------------------------------------
// 11. creature.becomes_blocked
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BecomesBlockedSubjectKind {
    Any,
    SelfRef,
    Controlled,
    AttachedTarget,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureBecomesBlockedSpec {
    pub active_zone: String,
    pub subject: BecomesBlockedSubjectKind,
}

// ---------------------------------------------------------------------------
// 12. damage.received
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageRecipientScope {
    SelfRef,
    SelfLogicalObject,
    SelfOrSoulbondPartner,
    AttachedCreature,
    ControllerPlayer,
    ControlledSubtype,
    AnyCreature,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageReceivedSpec {
    pub active_zone: String,
    pub recipient: DamageRecipientScope,
    pub target_kind: Option<String>,
    pub target_types_any: Vec<String>,
    pub target_subtypes_any: Vec<String>,
    pub require_target_controller_source: bool,
}

// ---------------------------------------------------------------------------
// Public entry point
// ---------------------------------------------------------------------------

/// Strictly parses any of the 12 Wave 8H event envelopes under `schema_version >= 6`.
///
/// Returns `Ok(None)` when `schema_version < 6` or when `ability.event` is not in
/// `W8_TRIG_COMBAT_CRIME_EVENTS`. Fails closed with `LoweringError::native` on any
/// unknown field, unexpected operator/value type, or malformed handler payload.
pub fn parse_w8_trig_combat_crime(
    schema_version: u32,
    ability: &AbilityIR,
) -> LoweringResult<Option<CombatCrimeTriggerSpec>> {
    if schema_version < 6 {
        return Ok(None);
    }

    let spec = match ability.event.as_str() {
        "creature.blocks" => CombatCrimeTriggerSpec::CreatureBlocks(parse_creature_blocks(ability)?),
        "creature.exploits.self" => {
            CombatCrimeTriggerSpec::CreatureExploitsSelf(parse_creature_exploits_self(ability)?)
        }
        "life.change" => CombatCrimeTriggerSpec::LifeChange(parse_life_change(ability)?),
        "land.played" => CombatCrimeTriggerSpec::LandPlayed(parse_land_played(ability)?),
        "card.enter_graveyard" => {
            CombatCrimeTriggerSpec::CardEnterGraveyard(parse_card_enter_graveyard(ability)?)
        }
        "player.committed_crime" => {
            CombatCrimeTriggerSpec::PlayerCommittedCrime(parse_player_committed_crime(ability)?)
        }
        "turn.step.skip" => CombatCrimeTriggerSpec::TurnStepSkip(parse_turn_step_skip(ability)?),
        "draw.miracle_reveal" => {
            CombatCrimeTriggerSpec::DrawMiracleReveal(parse_miracle_reveal_action(ability)?)
        }
        "card.draw.miracle_revealed.self" => {
            CombatCrimeTriggerSpec::MiracleRevealedSelf(parse_miracle_revealed_self(ability)?)
        }
        "counter.put" => CombatCrimeTriggerSpec::CounterPut(parse_counter_put(ability)?),
        "creature.becomes_blocked" => {
            CombatCrimeTriggerSpec::CreatureBecomesBlocked(parse_creature_becomes_blocked(ability)?)
        }
        "damage.received" => CombatCrimeTriggerSpec::DamageReceived(parse_damage_received(ability)?),
        _ => return Ok(None),
    };

    Ok(Some(spec))
}

// ---------------------------------------------------------------------------
// Per-event strict parsers
// ---------------------------------------------------------------------------

fn parse_creature_blocks(ability: &AbilityIR) -> LoweringResult<CreatureBlocksSpec> {
    require_zone(ability, &["battlefield"])?;
    reject_trigger_limit(ability)?;

    let mut subject = BlockSubjectKind::Any;
    let mut require_blocked_attacker = false;
    let mut required_keywords = Vec::new();
    let mut counterpart_query: Option<BlockCounterpartQuery> = None;

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "creature.blocks condition clause")?;
        let field = req_str(obj, "field", "creature.blocks clause")?;
        let op = req_str(obj, "op", "creature.blocks clause")?;
        match (field, op) {
            ("card", "eq") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "creature.blocks card eq")?;
                let val = req_str(obj, "value", "creature.blocks card eq")?;
                if val != "$source.ref" {
                    return Err(err(format!(
                        "unsupported creature.blocks card value '{}'",
                        val
                    )));
                }
                subject = BlockSubjectKind::SelfRef;
            }
            ("source_attachment_target_ref", "eq") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "creature.blocks attachment eq",
                )?;
                let val = req_str(obj, "value", "creature.blocks attachment eq")?;
                if val != "$context.card" {
                    return Err(err(format!(
                        "unsupported creature.blocks attachment ref '{}'",
                        val
                    )));
                }
                subject = BlockSubjectKind::AttachedTarget;
            }
            ("controller", "eq") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "creature.blocks controller eq",
                )?;
                let val = req_str(obj, "value", "creature.blocks controller eq")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported creature.blocks controller value '{}'",
                        val
                    )));
                }
                if matches!(subject, BlockSubjectKind::Any) {
                    subject = BlockSubjectKind::ControlledWithKeyword;
                }
            }
            ("keywords", "contains_any") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "creature.blocks keywords",
                )?;
                required_keywords = req_str_vec(obj, "value", "creature.blocks keywords")?;
            }
            ("blocked_attacker", "truthy") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "creature.blocks blocked_attacker",
                )?;
                require_blocked_attacker =
                    req_bool(obj, "value", "creature.blocks blocked_attacker")?;
            }
            ("block_counterpart_matches", "eq") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "query", "value"],
                    "creature.blocks counterpart_matches",
                )?;
                if !req_bool(obj, "value", "creature.blocks counterpart_matches")? {
                    return Err(err(
                        "creature.blocks block_counterpart_matches requires value == true",
                    ));
                }
                let q = obj
                    .get("query")
                    .ok_or_else(|| err("missing query in block_counterpart_matches"))?;
                let parsed: BlockCounterpartQuery =
                    serde_json::from_value(q.clone()).map_err(|e| {
                        err(format!(
                            "invalid creature.blocks block_counterpart_matches.query: {}",
                            e
                        ))
                    })?;
                counterpart_query = Some(parsed);
            }
            _ => {
                return Err(err(format!(
                    "unsupported creature.blocks clause ({}, {})",
                    field, op
                )));
            }
        }
    }

    Ok(CreatureBlocksSpec {
        active_zone: ability.active_zone.clone(),
        subject,
        require_blocked_attacker,
        required_keywords,
        counterpart_query,
    })
}

fn parse_creature_exploits_self(ability: &AbilityIR) -> LoweringResult<CreatureExploitsSelfSpec> {
    require_zone(ability, &["battlefield"])?;
    reject_trigger_limit(ability)?;
    if let Some(cond) = ability.event_condition.as_ref() {
        if !cond.is_null() {
            return Err(err(format!(
                "creature.exploits.self expects null event_condition, got {}",
                cond
            )));
        }
    }
    Ok(CreatureExploitsSelfSpec {
        active_zone: ability.active_zone.clone(),
    })
}

fn parse_life_change(ability: &AbilityIR) -> LoweringResult<LifeChangeReplacementSpec> {
    require_zone(ability, &["battlefield"])?;
    let handler = require_single_handler(ability, "life.change")?;
    let hid = req_str(handler, "handler_id", "life.change handler")?;
    let event = req_str(handler, "event", "life.change handler")?;
    if event != "life.change" {
        return Err(err(format!(
            "life.change handler event mismatch: '{}'",
            event
        )));
    }
    let schema_version = req_u32(handler, "schema_version", "life.change handler")?;

    let (handler_kind, expects_cond_mod) = match hid {
        "replacement.life.gain.addition.v1" => (LifeChangeHandlerKind::GainAddition, true),
        "replacement.life.gain.multiplier.v1" => (LifeChangeHandlerKind::GainMultiplier, true),
        "replacement.life.gain.multiplier.low_life.v1" => {
            (LifeChangeHandlerKind::GainMultiplierLowLife, true)
        }
        "replacement.life.gain.multiplier.all_to_zero.v1" => {
            (LifeChangeHandlerKind::GainMultiplierAllToZero, true)
        }
        "replacement.life.gain.to_loss.opponent.v1" => {
            (LifeChangeHandlerKind::GainToLossOpponent, false)
        }
        "replacement.life.loss.multiplier.opponent_own_turn.v1" => {
            (LifeChangeHandlerKind::LossMultiplierOpponentOwnTurn, false)
        }
        "replacement.life.radiation_loss_to_gain.v1" => {
            (LifeChangeHandlerKind::RadiationLossToGain, false)
        }
        _ => {
            return Err(err(format!(
                "unsupported life.change handler_id '{}'",
                hid
            )));
        }
    };

    let (condition, modification) = if expects_cond_mod {
        ensure_exact_keys(
            handler,
            &[
                "condition",
                "event",
                "handler_id",
                "modification",
                "schema_version",
            ],
            hid,
        )?;
        let cond_val = handler
            .get("condition")
            .ok_or_else(|| err("missing condition in life.change handler"))?;
        let cond: LifeChangeCondition = serde_json::from_value(cond_val.clone())
            .map_err(|e| err(format!("invalid life.change condition: {}", e)))?;
        let mod_val = handler
            .get("modification")
            .ok_or_else(|| err("missing modification in life.change handler"))?;
        let modif: LifeChangeModification = serde_json::from_value(mod_val.clone())
            .map_err(|e| err(format!("invalid life.change modification: {}", e)))?;
        (Some(cond), Some(modif))
    } else {
        ensure_exact_keys(handler, &["event", "handler_id", "schema_version"], hid)?;
        (None, None)
    };

    Ok(LifeChangeReplacementSpec {
        active_zone: ability.active_zone.clone(),
        handler_kind,
        schema_version,
        condition,
        modification,
    })
}

fn parse_land_played(ability: &AbilityIR) -> LoweringResult<LandPlayedSpec> {
    require_zone(ability, &["battlefield"])?;
    reject_trigger_limit(ability)?;

    let mut player_scope = LandPlayedPlayerScope::AnyPlayer;
    let mut physical_card_only = None;
    let mut from_zone = None;
    let mut fixed_public_state_condition = None;

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "land.played condition clause")?;
        let field = req_str(obj, "field", "land.played clause")?;
        let op = req_str(obj, "op", "land.played clause")?;
        match (field, op) {
            ("player", "eq") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "land.played player eq")?;
                let val = req_str(obj, "value", "land.played player eq")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported land.played player eq '{}'",
                        val
                    )));
                }
                player_scope = LandPlayedPlayerScope::Controller;
            }
            ("player", "ne") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "land.played player ne")?;
                let val = req_str(obj, "value", "land.played player ne")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported land.played player ne '{}'",
                        val
                    )));
                }
                player_scope = LandPlayedPlayerScope::Opponent;
            }
            ("physical_card", "eq") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "land.played physical_card",
                )?;
                physical_card_only = Some(req_bool(obj, "value", "land.played physical_card")?);
            }
            ("from", "eq") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "land.played from")?;
                from_zone = Some(req_str(obj, "value", "land.played from")?.to_string());
            }
            ("fixed_public_state_condition", "truthy") => {
                ensure_exact_keys(
                    obj,
                    &["condition", "field", "op", "value"],
                    "land.played fixed_public_state_condition",
                )?;
                if !req_bool(obj, "value", "land.played fixed_public_state_condition")? {
                    return Err(err(
                        "land.played fixed_public_state_condition requires value == true",
                    ));
                }
                fixed_public_state_condition = obj.get("condition").cloned();
            }
            _ => {
                return Err(err(format!(
                    "unsupported land.played clause ({}, {})",
                    field, op
                )));
            }
        }
    }

    Ok(LandPlayedSpec {
        active_zone: ability.active_zone.clone(),
        player_scope,
        physical_card_only,
        from_zone,
        fixed_public_state_condition,
    })
}

fn parse_card_enter_graveyard(ability: &AbilityIR) -> LoweringResult<CardEnterGraveyardSpec> {
    require_zone(ability, &["battlefield", "graveyard", "exile"])?;
    let trigger_limit = parse_trigger_limit(ability.trigger_limit.as_ref())?;

    let mut owner_scope = GraveyardOwnerScope::AnyOwner;
    let mut token_filter = None;
    let mut exclude_self = false;
    let mut from_zone = None;
    let mut types_any = Vec::new();
    let mut colors_any = Vec::new();

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "card.enter_graveyard condition clause")?;
        let field = req_str(obj, "field", "card.enter_graveyard clause")?;
        let op = req_str(obj, "op", "card.enter_graveyard clause")?;
        match (field, op) {
            ("token", "eq") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "card.enter_graveyard token")?;
                token_filter = Some(req_bool(obj, "value", "card.enter_graveyard token")?);
            }
            ("owner", "eq") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "card.enter_graveyard owner eq",
                )?;
                let val = req_str(obj, "value", "card.enter_graveyard owner eq")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported card.enter_graveyard owner eq '{}'",
                        val
                    )));
                }
                owner_scope = GraveyardOwnerScope::Controller;
            }
            ("owner", "ne") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "card.enter_graveyard owner ne",
                )?;
                let val = req_str(obj, "value", "card.enter_graveyard owner ne")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported card.enter_graveyard owner ne '{}'",
                        val
                    )));
                }
                owner_scope = GraveyardOwnerScope::Opponent;
            }
            ("card", "ne") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "card.enter_graveyard card ne",
                )?;
                let val = req_str(obj, "value", "card.enter_graveyard card ne")?;
                if val != "$source.ref" {
                    return Err(err(format!(
                        "unsupported card.enter_graveyard card ne '{}'",
                        val
                    )));
                }
                exclude_self = true;
            }
            ("from", "eq") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "card.enter_graveyard from")?;
                from_zone = Some(req_str(obj, "value", "card.enter_graveyard from")?.to_string());
            }
            ("types", "contains_any") => {
                ensure_exact_keys(obj, &["field", "op", "value"], "card.enter_graveyard types")?;
                types_any = req_str_vec(obj, "value", "card.enter_graveyard types")?;
            }
            ("colors", "contains_any") => {
                ensure_exact_keys(
                    obj,
                    &["field", "op", "value"],
                    "card.enter_graveyard colors",
                )?;
                colors_any = req_str_vec(obj, "value", "card.enter_graveyard colors")?;
            }
            _ => {
                return Err(err(format!(
                    "unsupported card.enter_graveyard clause ({}, {})",
                    field, op
                )));
            }
        }
    }

    Ok(CardEnterGraveyardSpec {
        active_zone: ability.active_zone.clone(),
        owner_scope,
        token_filter,
        exclude_self,
        from_zone,
        types_any,
        colors_any,
        trigger_limit,
    })
}

fn parse_player_committed_crime(ability: &AbilityIR) -> LoweringResult<PlayerCommittedCrimeSpec> {
    require_zone(ability, &["battlefield", "graveyard"])?;
    let trigger_limit = parse_trigger_limit(ability.trigger_limit.as_ref())?;

    let mut player_scope = None;
    let mut require_controller_active_player = false;

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "player.committed_crime condition clause")?;
        let field = req_str(obj, "field", "player.committed_crime clause")?;
        let op = req_str(obj, "op", "player.committed_crime clause")?;
        ensure_exact_keys(
            obj,
            &["field", "op", "value"],
            "player.committed_crime clause",
        )?;
        let val = req_str(obj, "value", "player.committed_crime clause")?;
        match (field, op, val) {
            ("player", "eq", "$source.controller") => {
                player_scope = Some(CrimePlayerScope::Controller);
            }
            ("player", "ne", "$source.controller") => {
                player_scope = Some(CrimePlayerScope::Opponent);
            }
            ("player", "eq", "$source.owner") => {
                player_scope = Some(CrimePlayerScope::Owner);
            }
            ("active_player", "eq", "$source.controller") => {
                require_controller_active_player = true;
            }
            _ => {
                return Err(err(format!(
                    "unsupported player.committed_crime clause ({}, {}, {})",
                    field, op, val
                )));
            }
        }
    }

    let player_scope = player_scope
        .ok_or_else(|| err("player.committed_crime requires explicit player scope clause"))?;

    Ok(PlayerCommittedCrimeSpec {
        active_zone: ability.active_zone.clone(),
        player_scope,
        require_controller_active_player,
        trigger_limit,
    })
}

fn parse_turn_step_skip(ability: &AbilityIR) -> LoweringResult<TurnStepSkipSpec> {
    require_zone(ability, &["battlefield"])?;
    let handler = require_single_handler(ability, "turn.step.skip")?;
    ensure_exact_keys(
        handler,
        &[
            "event",
            "handler_id",
            "requires_empty_hand",
            "schema_version",
            "scope",
            "step",
        ],
        "turn.step.skip handler",
    )?;
    if req_str(handler, "event", "turn.step.skip handler")? != "turn.step.skip" {
        return Err(err("turn.step.skip handler event mismatch"));
    }
    let handler_kind = match req_str(handler, "handler_id", "turn.step.skip handler")? {
        "participation.turn-step.skip.v1" => TurnStepSkipHandlerKind::StepSkip,
        "participation.turn-step.opponent-extra-skip.v1" => {
            TurnStepSkipHandlerKind::OpponentExtraTurnSkip
        }
        other => {
            return Err(err(format!(
                "unsupported turn.step.skip handler_id '{}'",
                other
            )));
        }
    };
    let scope = match req_str(handler, "scope", "turn.step.skip handler")? {
        "source_controller" => TurnStepSkipScope::SourceController,
        "source_opponents" => TurnStepSkipScope::SourceOpponents,
        "all_players" => TurnStepSkipScope::AllPlayers,
        other => {
            return Err(err(format!("unsupported turn.step.skip scope '{}'", other)));
        }
    };
    let step = match req_str(handler, "step", "turn.step.skip handler")? {
        "untap" => TurnStepKind::Untap,
        "upkeep" => TurnStepKind::Upkeep,
        "draw" => TurnStepKind::Draw,
        "extra_turn" => TurnStepKind::ExtraTurn,
        other => {
            return Err(err(format!("unsupported turn.step.skip step '{}'", other)));
        }
    };
    let schema_version = req_u32(handler, "schema_version", "turn.step.skip handler")?;
    let requires_empty_hand =
        req_bool(handler, "requires_empty_hand", "turn.step.skip handler")?;

    Ok(TurnStepSkipSpec {
        active_zone: ability.active_zone.clone(),
        handler_kind,
        schema_version,
        scope,
        step,
        requires_empty_hand,
    })
}

fn parse_miracle_handler(
    ability: &AbilityIR,
    expected_event: &str,
    expected_handler_id: &str,
) -> LoweringResult<(u32, MiracleCostSpec, bool)> {
    let handler = require_single_handler(ability, expected_event)?;
    ensure_exact_keys(
        handler,
        &[
            "cost",
            "event",
            "handler_id",
            "requires_complete_card_program",
            "schema_version",
        ],
        expected_event,
    )?;
    let event = req_str(handler, "event", expected_event)?;
    let hid = req_str(handler, "handler_id", expected_event)?;
    if event != expected_event || hid != expected_handler_id {
        return Err(err(format!(
            "miracle handler mismatch: expected ({}, {}), got ({}, {})",
            expected_event, expected_handler_id, event, hid
        )));
    }
    let schema_version = req_u32(handler, "schema_version", expected_event)?;
    let requires_complete_card_program =
        req_bool(handler, "requires_complete_card_program", expected_event)?;
    let cost_val = handler
        .get("cost")
        .ok_or_else(|| err(format!("missing cost in {} handler", expected_event)))?;
    let cost: MiracleCostSpec = serde_json::from_value(cost_val.clone())
        .map_err(|e| err(format!("invalid {} cost spec: {}", expected_event, e)))?;
    Ok((schema_version, cost, requires_complete_card_program))
}

fn parse_miracle_reveal_action(ability: &AbilityIR) -> LoweringResult<MiracleRevealActionSpec> {
    require_zone(ability, &["all", "battlefield"])?;
    let (schema_version, cost, requires_complete_card_program) =
        parse_miracle_handler(ability, "draw.miracle_reveal", "action.draw.miracle-reveal.v1")?;
    Ok(MiracleRevealActionSpec {
        active_zone: ability.active_zone.clone(),
        schema_version,
        cost,
        requires_complete_card_program,
    })
}

fn parse_miracle_revealed_self(
    ability: &AbilityIR,
) -> LoweringResult<MiracleRevealedSelfTriggerSpec> {
    require_zone(ability, &["hand"])?;
    reject_trigger_limit(ability)?;
    let (schema_version, cost, requires_complete_card_program) = parse_miracle_handler(
        ability,
        "card.draw.miracle_revealed.self",
        "casting.miracle.trigger.v1",
    )?;
    Ok(MiracleRevealedSelfTriggerSpec {
        active_zone: ability.active_zone.clone(),
        schema_version,
        cost,
        requires_complete_card_program,
    })
}

fn parse_counter_put(ability: &AbilityIR) -> LoweringResult<CounterPutSpec> {
    require_zone(ability, &["battlefield"])?;
    let trigger_limit = parse_trigger_limit(ability.trigger_limit.as_ref())?;

    let mut placing_player_controller = false;
    let mut counter_kind = None;
    let mut counter_kind_index = None;
    let mut subject = CounterPutSubjectKind::Any;
    let mut types_any = Vec::new();
    let mut excluded_subtypes_any = Vec::new();
    let mut colorless_only = false;
    let mut min_amount = None;

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "counter.put condition clause")?;
        if let Some(neg) = obj.get("not") {
            ensure_exact_keys(obj, &["not"], "counter.put not wrapper")?;
            let inner = as_object(neg, "counter.put not inner")?;
            ensure_exact_keys(inner, &["field", "op", "value"], "counter.put not inner")?;
            let f = req_str(inner, "field", "counter.put not inner")?;
            let o = req_str(inner, "op", "counter.put not inner")?;
            if f == "subtypes" && o == "contains_any" {
                excluded_subtypes_any = req_str_vec(inner, "value", "counter.put not subtypes")?;
                continue;
            }
            return Err(err(format!(
                "unsupported counter.put negated clause ({}, {})",
                f, o
            )));
        }

        let field = req_str(obj, "field", "counter.put clause")?;
        let op = req_str(obj, "op", "counter.put clause")?;
        ensure_exact_keys(obj, &["field", "op", "value"], "counter.put clause")?;
        match (field, op) {
            ("placing_player", "eq") => {
                let val = req_str(obj, "value", "counter.put placing_player")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported counter.put placing_player '{}'",
                        val
                    )));
                }
                placing_player_controller = true;
            }
            ("counter", "eq") => {
                counter_kind = Some(req_str(obj, "value", "counter.put counter")?.to_string());
            }
            ("counter_kind_index", "eq") => {
                counter_kind_index = Some(req_u32(obj, "value", "counter.put counter_kind_index")?);
            }
            ("card", "eq") => {
                let val = req_str(obj, "value", "counter.put card eq")?;
                if val != "$source.ref" {
                    return Err(err(format!("unsupported counter.put card eq '{}'", val)));
                }
                subject = CounterPutSubjectKind::SelfRef;
            }
            ("card", "ne") => {
                let val = req_str(obj, "value", "counter.put card ne")?;
                if val != "$source.ref" {
                    return Err(err(format!("unsupported counter.put card ne '{}'", val)));
                }
                subject = CounterPutSubjectKind::Other;
            }
            ("controller", "eq") => {
                let val = req_str(obj, "value", "counter.put controller")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported counter.put controller '{}'",
                        val
                    )));
                }
                if matches!(subject, CounterPutSubjectKind::Any) {
                    subject = CounterPutSubjectKind::Controlled;
                }
            }
            ("types", "contains_any") => {
                types_any = req_str_vec(obj, "value", "counter.put types")?;
            }
            ("colors", "eq") => {
                let cols = req_str_vec(obj, "value", "counter.put colors")?;
                if !cols.is_empty() {
                    return Err(err(
                        "counter.put colors eq only supports empty array (colorless)",
                    ));
                }
                colorless_only = true;
            }
            ("amount", "gte") => {
                min_amount = Some(req_u32(obj, "value", "counter.put amount gte")?);
            }
            _ => {
                return Err(err(format!(
                    "unsupported counter.put clause ({}, {})",
                    field, op
                )));
            }
        }
    }

    Ok(CounterPutSpec {
        active_zone: ability.active_zone.clone(),
        placing_player_controller,
        counter_kind,
        counter_kind_index,
        subject,
        types_any,
        excluded_subtypes_any,
        colorless_only,
        min_amount,
        trigger_limit,
    })
}

fn parse_creature_becomes_blocked(
    ability: &AbilityIR,
) -> LoweringResult<CreatureBecomesBlockedSpec> {
    require_zone(ability, &["battlefield"])?;
    reject_trigger_limit(ability)?;

    let mut subject = BecomesBlockedSubjectKind::Any;
    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "creature.becomes_blocked condition clause")?;
        ensure_exact_keys(
            obj,
            &["field", "op", "value"],
            "creature.becomes_blocked clause",
        )?;
        let field = req_str(obj, "field", "creature.becomes_blocked clause")?;
        let op = req_str(obj, "op", "creature.becomes_blocked clause")?;
        let val = req_str(obj, "value", "creature.becomes_blocked clause")?;
        match (field, op, val) {
            ("card", "eq", "$source.ref") => subject = BecomesBlockedSubjectKind::SelfRef,
            ("controller", "eq", "$source.controller") => {
                subject = BecomesBlockedSubjectKind::Controlled
            }
            ("source_attachment_target_ref", "eq", "$context.card") => {
                subject = BecomesBlockedSubjectKind::AttachedTarget
            }
            _ => {
                return Err(err(format!(
                    "unsupported creature.becomes_blocked clause ({}, {}, {})",
                    field, op, val
                )));
            }
        }
    }

    Ok(CreatureBecomesBlockedSpec {
        active_zone: ability.active_zone.clone(),
        subject,
    })
}

fn parse_damage_received(ability: &AbilityIR) -> LoweringResult<DamageReceivedSpec> {
    require_zone(ability, &["battlefield"])?;
    reject_trigger_limit(ability)?;

    let mut recipient: Option<DamageRecipientScope> = None;
    let mut target_kind = None;
    let mut target_types_any = Vec::new();
    let mut target_subtypes_any = Vec::new();
    let mut require_target_controller_source = false;

    for clause in flatten_all_clauses(ability.event_condition.as_ref(), 0)? {
        let obj = as_object(clause, "damage.received condition clause")?;
        if let Some(any_val) = obj.get("any") {
            ensure_exact_keys(obj, &["any"], "damage.received any wrapper")?;
            let arr = any_val
                .as_array()
                .ok_or_else(|| err("damage.received any must be an array"))?;
            let mut saw_self_loid = false;
            let mut saw_soulbond_loid = false;
            for item in arr {
                let inner = as_object(item, "damage.received any item")?;
                ensure_exact_keys(inner, &["field", "op", "value"], "damage.received any item")?;
                let f = req_str(inner, "field", "damage.received any item")?;
                let o = req_str(inner, "op", "damage.received any item")?;
                let v = req_str(inner, "value", "damage.received any item")?;
                match (f, o, v) {
                    ("target_logical_object_id", "eq", "$source.logical_object_id") => {
                        saw_self_loid = true;
                    }
                    (
                        "target_logical_object_id",
                        "eq",
                        "$source.soulbond_partner_logical_object_id",
                    ) => {
                        saw_soulbond_loid = true;
                    }
                    _ => {
                        return Err(err(format!(
                            "unsupported damage.received any clause ({}, {}, {})",
                            f, o, v
                        )));
                    }
                }
            }
            if saw_self_loid && saw_soulbond_loid && arr.len() == 2 {
                recipient = Some(DamageRecipientScope::SelfOrSoulbondPartner);
                continue;
            }
            return Err(err(
                "damage.received any clause only supports self or soulbond partner logical_object_id",
            ));
        }

        ensure_exact_keys(obj, &["field", "op", "value"], "damage.received clause")?;
        let field = req_str(obj, "field", "damage.received clause")?;
        let op = req_str(obj, "op", "damage.received clause")?;
        match (field, op) {
            ("target", "eq") => {
                let val = req_str(obj, "value", "damage.received target eq")?;
                match val {
                    "$source.ref" => {
                        if recipient.is_none() {
                            recipient = Some(DamageRecipientScope::SelfRef);
                        }
                    }
                    "$source.controller" => {
                        recipient = Some(DamageRecipientScope::ControllerPlayer);
                    }
                    _ => {
                        return Err(err(format!(
                            "unsupported damage.received target eq '{}'",
                            val
                        )));
                    }
                }
            }
            ("target_logical_object_id", "eq") => {
                let val = req_str(obj, "value", "damage.received target_logical_object_id")?;
                if val != "$source.logical_object_id" {
                    return Err(err(format!(
                        "unsupported damage.received target_logical_object_id '{}'",
                        val
                    )));
                }
                recipient = Some(DamageRecipientScope::SelfLogicalObject);
            }
            ("source_attachment_target_ref", "eq") => {
                let val = req_str(obj, "value", "damage.received attachment ref")?;
                if val != "$context.card" {
                    return Err(err(format!(
                        "unsupported damage.received attachment ref '{}'",
                        val
                    )));
                }
                recipient = Some(DamageRecipientScope::AttachedCreature);
            }
            ("target_kind", "eq") => {
                target_kind =
                    Some(req_str(obj, "value", "damage.received target_kind")?.to_string());
            }
            ("target_controller", "eq") => {
                let val = req_str(obj, "value", "damage.received target_controller")?;
                if val != "$source.controller" {
                    return Err(err(format!(
                        "unsupported damage.received target_controller '{}'",
                        val
                    )));
                }
                require_target_controller_source = true;
            }
            ("target_types", "contains_any") => {
                target_types_any = req_str_vec(obj, "value", "damage.received target_types")?;
            }
            ("target_subtypes", "contains_any") => {
                target_subtypes_any =
                    req_str_vec(obj, "value", "damage.received target_subtypes")?;
            }
            _ => {
                return Err(err(format!(
                    "unsupported damage.received clause ({}, {})",
                    field, op
                )));
            }
        }
    }

    let recipient = match recipient {
        Some(r) => r,
        None if require_target_controller_source && !target_subtypes_any.is_empty() => {
            DamageRecipientScope::ControlledSubtype
        }
        None if target_kind.as_deref() == Some("permanent")
            && target_types_any.iter().any(|t| t == "creature") =>
        {
            DamageRecipientScope::AnyCreature
        }
        None => {
            return Err(err(
                "damage.received requires explicit recognized recipient condition",
            ));
        }
    };

    Ok(DamageReceivedSpec {
        active_zone: ability.active_zone.clone(),
        recipient,
        target_kind,
        target_types_any,
        target_subtypes_any,
        require_target_controller_source,
    })
}

// ---------------------------------------------------------------------------
// Strict validation helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_zone(ability: &AbilityIR, allowed: &[&str]) -> LoweringResult<()> {
    if allowed.contains(&ability.active_zone.as_str()) {
        Ok(())
    } else {
        Err(err(format!(
            "unsupported active_zone '{}' for event '{}' (allowed: {:?})",
            ability.active_zone, ability.event, allowed
        )))
    }
}

fn reject_trigger_limit(ability: &AbilityIR) -> LoweringResult<()> {
    if ability.trigger_limit.is_some() {
        Err(err(format!(
            "unexpected trigger_limit on event '{}'",
            ability.event
        )))
    } else {
        Ok(())
    }
}

fn parse_trigger_limit(value: Option<&Value>) -> LoweringResult<Option<TriggerLimitSpec>> {
    match value {
        None | Some(Value::Null) => Ok(None),
        Some(v) => {
            let parsed: TriggerLimitSpec = serde_json::from_value(v.clone())
                .map_err(|e| err(format!("invalid trigger_limit spec: {}", e)))?;
            Ok(Some(parsed))
        }
    }
}

fn require_single_handler<'a>(
    ability: &'a AbilityIR,
    event: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    if ability.handlers.len() != 1 {
        return Err(err(format!(
            "event '{}' requires exactly 1 handler, got {}",
            event,
            ability.handlers.len()
        )));
    }
    as_object(&ability.handlers[0], event)
}

fn flatten_all_clauses(value: Option<&Value>, depth: usize) -> LoweringResult<Vec<&Value>> {
    if depth > MAX_CONDITION_DEPTH {
        return Err(err("condition nesting exceeds MAX_CONDITION_DEPTH"));
    }
    let Some(val) = value else {
        return Ok(Vec::new());
    };
    if val.is_null() {
        return Ok(Vec::new());
    }
    let obj = as_object(val, "event_condition")?;
    if let Some(all_val) = obj.get("all") {
        ensure_exact_keys(obj, &["all"], "all conjunction wrapper")?;
        let arr = all_val
            .as_array()
            .ok_or_else(|| err("condition 'all' must be an array"))?;
        let mut out = Vec::new();
        for item in arr {
            out.extend(flatten_all_clauses(Some(item), depth + 1)?);
        }
        Ok(out)
    } else {
        Ok(vec![val])
    }
}

fn as_object<'a>(val: &'a Value, ctx: &str) -> LoweringResult<&'a Map<String, Value>> {
    val.as_object()
        .ok_or_else(|| err(format!("expected JSON object for {}", ctx)))
}

fn ensure_exact_keys(obj: &Map<String, Value>, allowed: &[&str], ctx: &str) -> LoweringResult<()> {
    let allowed_set: BTreeSet<&str> = allowed.iter().copied().collect();
    for k in obj.keys() {
        if !allowed_set.contains(k.as_str()) {
            return Err(err(format!("unexpected key '{}' in {}", k, ctx)));
        }
    }
    for k in allowed {
        if !obj.contains_key(*k) {
            return Err(err(format!("missing required key '{}' in {}", k, ctx)));
        }
    }
    Ok(())
}

fn req_str<'a>(obj: &'a Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<&'a str> {
    obj.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("expected string field '{}' in {}", key, ctx)))
}

fn req_bool(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<bool> {
    obj.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("expected strict bool field '{}' in {}", key, ctx)))
}

fn req_u32(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<u32> {
    let val = obj
        .get(key)
        .ok_or_else(|| err(format!("missing integer field '{}' in {}", key, ctx)))?;
    if val.is_boolean() {
        return Err(err(format!(
            "boolean is not accepted for integer field '{}' in {}",
            key, ctx
        )));
    }
    let n = val
        .as_u64()
        .ok_or_else(|| err(format!("expected u32 field '{}' in {}", key, ctx)))?;
    u32::try_from(n).map_err(|_| err(format!("integer overflow for '{}' in {}", key, ctx)))
}

fn req_str_vec(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<Vec<String>> {
    let arr = obj
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| err(format!("expected string array field '{}' in {}", key, ctx)))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item
            .as_str()
            .ok_or_else(|| err(format!("expected string element in '{}.{}'", ctx, key)))?;
        out.push(s.to_string());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn mk_ability(
        event: &str,
        zone: &str,
        event_condition: Option<Value>,
        trigger_limit: Option<Value>,
        handlers: Vec<Value>,
    ) -> AbilityIR {
        AbilityIR {
            key: format!("test:{}", event),
            ability_id: "trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: Vec::new(),
            capability_dependencies: Vec::new(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers,
            target_schema: None,
            cost_schema: None,
            event_condition,
            trigger_limit,
            provenance: json!({}),
        }
    }

    #[test]
    fn test_schema_version_gate_and_unmatched_event() {
        let exploits = mk_ability("creature.exploits.self", "battlefield", None, None, vec![]);
        assert_eq!(parse_w8_trig_combat_crime(5, &exploits).unwrap(), None);
        assert!(matches!(
            parse_w8_trig_combat_crime(6, &exploits).unwrap(),
            Some(CombatCrimeTriggerSpec::CreatureExploitsSelf(_))
        ));

        let unrelated = mk_ability("creature.attacks", "battlefield", None, None, vec![]);
        assert!(!is_w8_trig_combat_crime_event(&unrelated.event));
        assert_eq!(parse_w8_trig_combat_crime(6, &unrelated).unwrap(), None);
    }

    #[test]
    fn test_creature_blocks_and_becomes_blocked_specs() {
        let blocks = mk_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "blocked_attacker", "op": "truthy", "value": true },
                    {
                        "field": "block_counterpart_matches",
                        "op": "eq",
                        "value": true,
                        "query": { "types_all": ["creature"], "zones": ["battlefield"] }
                    }
                ]
            })),
            None,
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &blocks).unwrap().unwrap() {
            CombatCrimeTriggerSpec::CreatureBlocks(spec) => {
                assert_eq!(spec.subject, BlockSubjectKind::SelfRef);
                assert!(spec.require_blocked_attacker);
                assert_eq!(
                    spec.counterpart_query.unwrap().types_all,
                    vec!["creature".to_string()]
                );
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let blocked = mk_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card"
            })),
            None,
            vec![],
        );
        assert!(matches!(
            parse_w8_trig_combat_crime(6, &blocked).unwrap(),
            Some(CombatCrimeTriggerSpec::CreatureBecomesBlocked(
                CreatureBecomesBlockedSpec {
                    subject: BecomesBlockedSubjectKind::AttachedTarget,
                    ..
                }
            ))
        ));
    }

    #[test]
    fn test_crime_and_land_played_and_enter_graveyard_specs() {
        let crime = mk_ability(
            "player.committed_crime",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "player", "op": "eq", "value": "$source.controller" },
                    { "field": "active_player", "op": "eq", "value": "$source.controller" }
                ]
            })),
            Some(json!({ "kind": "once_per_turn", "schema_version": 1 })),
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &crime).unwrap().unwrap() {
            CombatCrimeTriggerSpec::PlayerCommittedCrime(spec) => {
                assert_eq!(spec.player_scope, CrimePlayerScope::Controller);
                assert!(spec.require_controller_active_player);
                assert_eq!(
                    spec.trigger_limit,
                    Some(TriggerLimitSpec::OncePerTurn { schema_version: 1 })
                );
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let land = mk_ability(
            "land.played",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "player", "op": "eq", "value": "$source.controller" },
                    { "field": "physical_card", "op": "eq", "value": true },
                    { "field": "from", "op": "eq", "value": "exile" }
                ]
            })),
            None,
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &land).unwrap().unwrap() {
            CombatCrimeTriggerSpec::LandPlayed(spec) => {
                assert_eq!(spec.player_scope, LandPlayedPlayerScope::Controller);
                assert_eq!(spec.physical_card_only, Some(true));
                assert_eq!(spec.from_zone.as_deref(), Some("exile"));
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let gy = mk_ability(
            "card.enter_graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "token", "op": "eq", "value": false },
                    { "field": "types", "op": "contains_any", "value": ["land"] },
                    { "field": "owner", "op": "eq", "value": "$source.controller" },
                    { "field": "from", "op": "eq", "value": "library" }
                ]
            })),
            None,
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &gy).unwrap().unwrap() {
            CombatCrimeTriggerSpec::CardEnterGraveyard(spec) => {
                assert_eq!(spec.owner_scope, GraveyardOwnerScope::Controller);
                assert_eq!(spec.token_filter, Some(false));
                assert_eq!(spec.from_zone.as_deref(), Some("library"));
                assert_eq!(spec.types_any, vec!["land".to_string()]);
            }
            other => panic!("unexpected spec: {:?}", other),
        }
    }

    #[test]
    fn test_life_change_turn_step_skip_and_miracle_handler_specs() {
        let life = mk_ability(
            "life.change",
            "battlefield",
            None,
            None,
            vec![json!({
                "condition": { "affected_player_relation": "source_controller" },
                "event": "life.change",
                "handler_id": "replacement.life.gain.addition.v1",
                "modification": { "addition": 1 },
                "schema_version": 1
            })],
        );
        match parse_w8_trig_combat_crime(6, &life).unwrap().unwrap() {
            CombatCrimeTriggerSpec::LifeChange(spec) => {
                assert_eq!(spec.handler_kind, LifeChangeHandlerKind::GainAddition);
                assert_eq!(spec.modification.unwrap().addition, Some(1));
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let skip = mk_ability(
            "turn.step.skip",
            "battlefield",
            None,
            None,
            vec![json!({
                "event": "turn.step.skip",
                "handler_id": "participation.turn-step.skip.v1",
                "requires_empty_hand": true,
                "schema_version": 1,
                "scope": "source_controller",
                "step": "upkeep"
            })],
        );
        match parse_w8_trig_combat_crime(6, &skip).unwrap().unwrap() {
            CombatCrimeTriggerSpec::TurnStepSkip(spec) => {
                assert_eq!(spec.scope, TurnStepSkipScope::SourceController);
                assert_eq!(spec.step, TurnStepKind::Upkeep);
                assert!(spec.requires_empty_hand);
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let miracle = mk_ability(
            "card.draw.miracle_revealed.self",
            "hand",
            None,
            None,
            vec![json!({
                "cost": {
                    "cost_text": "{1}{B}",
                    "mana_cost": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 1 },
                    "schema_version": 1
                },
                "event": "card.draw.miracle_revealed.self",
                "handler_id": "casting.miracle.trigger.v1",
                "requires_complete_card_program": true,
                "schema_version": 1
            })],
        );
        match parse_w8_trig_combat_crime(6, &miracle).unwrap().unwrap() {
            CombatCrimeTriggerSpec::MiracleRevealedSelf(spec) => {
                assert_eq!(spec.cost.cost_text, "{1}{B}");
                assert_eq!(spec.cost.mana_cost.b, 1);
                assert_eq!(spec.cost.mana_cost.generic, 1);
            }
            other => panic!("unexpected spec: {:?}", other),
        }
    }

    #[test]
    fn test_counter_put_damage_received_and_unknown_key_rejection() {
        let counter = mk_ability(
            "counter.put",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "placing_player", "op": "eq", "value": "$source.controller" },
                    { "field": "counter_kind_index", "op": "eq", "value": 1 },
                    { "field": "card", "op": "ne", "value": "$source.ref" },
                    { "field": "types", "op": "contains_any", "value": ["creature"] },
                    { "not": { "field": "subtypes", "op": "contains_any", "value": ["kree"] } },
                    { "field": "amount", "op": "gte", "value": 1 }
                ]
            })),
            Some(json!({ "kind": "optional_result_once_per_turn", "schema_version": 3 })),
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &counter).unwrap().unwrap() {
            CombatCrimeTriggerSpec::CounterPut(spec) => {
                assert_eq!(spec.subject, CounterPutSubjectKind::Other);
                assert_eq!(spec.counter_kind_index, Some(1));
                assert_eq!(spec.excluded_subtypes_any, vec!["kree".to_string()]);
                assert_eq!(spec.min_amount, Some(1));
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        let dmg = mk_ability(
            "damage.received",
            "battlefield",
            Some(json!({
                "all": [
                    { "field": "target_kind", "op": "eq", "value": "permanent" },
                    {
                        "any": [
                            { "field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id" },
                            { "field": "target_logical_object_id", "op": "eq", "value": "$source.soulbond_partner_logical_object_id" }
                        ]
                    }
                ]
            })),
            None,
            vec![],
        );
        match parse_w8_trig_combat_crime(6, &dmg).unwrap().unwrap() {
            CombatCrimeTriggerSpec::DamageReceived(spec) => {
                assert_eq!(spec.recipient, DamageRecipientScope::SelfOrSoulbondPartner);
            }
            other => panic!("unexpected spec: {:?}", other),
        }

        // Unknown key must fail closed.
        let bad = mk_ability(
            "player.committed_crime",
            "battlefield",
            Some(json!({
                "field": "player",
                "op": "eq",
                "value": "$source.controller",
                "extra": 123
            })),
            None,
            vec![],
        );
        assert!(parse_w8_trig_combat_crime(6, &bad).is_err());

        // Boolean must not be accepted where integer is required.
        let bad_bool = mk_ability(
            "counter.put",
            "battlefield",
            Some(json!({ "field": "amount", "op": "gte", "value": true })),
            None,
            vec![],
        );
        assert!(parse_w8_trig_combat_crime(6, &bad_bool).is_err());
    }
}
