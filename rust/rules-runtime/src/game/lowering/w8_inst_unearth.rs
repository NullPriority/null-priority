//! W8_HOOKLIST:
//! // Wave 8E (`w8_inst_unearth`) — additive zero-compile submodule for CR 702.84
//! // `unearth` typed specs, strict validators, schema-v6 gating, and focused unit
//! // tests, verified against `np_project_v6_wave7_final/results.jsonl` (61 finding-
//! // matched cards; 52 blocked strictly on opcode `unearth`) and
//! // `corpus_enriched_jsonl` (62 `{"action":"return","op":"unearth"}` instruction
//! // nodes, 61 `ability.activated.unearth.v1`, 1 `ability.activated.unearth.v2`
//! // [*Salvation Colossus*], 4 `continuous.ability.graveyard-unearth-grant.v1`
//! // [*Mishra, Tamer of Mak Fawa*, *Sedris, the Traitor King*]).
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_inst_unearth;
//! //
//! // 2. `lowering/instructions.rs` (`OPCODE_TABLE`):
//! //      ("unearth", super::w8_inst_unearth::lower_unearth),
//! //    NOTE: Supersedes `w7_inst_graveyard_mill::lower_unearth` once the typed
//! //    runtime variant `Operation::UnearthSource(UnearthSourceSpec)` lands.
//! //
//! // 3. `lowering/activations.rs`:
//! //    - `ability.activated.unearth.v1` is ALREADY lowered into a sorcery-speed
//! //      `ActivationAccess::GraveyardOwner` activation at line ~3845.
//! //    - Add `ability.activated.unearth.v2` (energy payment, e.g. *Salvation Colossus*)
//! //      delegating validation to `super::w8_inst_unearth::parse_unearth_handler_v2`.
//! //
//! // 4. `lowering/continuous.rs` (or static handler registry):
//! //    - Route `"continuous.ability.graveyard-unearth-grant.v1"` through
//! //      `super::w8_inst_unearth::parse_unearth_grant_handler`.
//! //
//! // 5. Existing runtime foundations reused (read-only here):
//! //    - `rules_profile.rs:345`: `UnearthLeaveReplacementVersion => Some(1)`
//! //    - `layers/state_marks.rs`: `PermanentStatuses.unearthed` &
//! //      `PermanentStatusChange::Unearth`
//! //    - `lowering/activations.rs:3845`: `unearth_activation` (v1 mana cost)
//! //
//! // 6. Required runtime unlock outside this standalone submodule:
//! //    - Add `Operation::UnearthSource` carrying `UnearthReturnSpec` (CR 702.84a):
//! //        * Return this card from owner's graveyard to battlefield **untapped**
//! //          under owner's control
//! //        * Mark the returned permanent incarnation with `PermanentStatusChange::Unearth`
//! //        * Grant `Keyword::Haste` to the returned permanent incarnation
//! //        * Schedule delayed triggered ability to exile that exact incarnation at
//! //          the beginning of the next end step
//! //        * Install replacement effect: if that exact incarnation would leave the
//! //          battlefield, exile it instead of putting it anywhere else

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::{Keyword, ManaCost, TokenDefinition};
use crate::game::state::Zone;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u64,
};
use super::input::AbilityIR;

// ---------------------------------------------------------------------------
// Constants (exact corpus IR envelopes)
// ---------------------------------------------------------------------------

pub const MIN_UNEARTH_SCHEMA_VERSION: u16 = 6;

pub const UNEARTH_OP: &str = "unearth";
pub const UNEARTH_ACTION_RETURN: &str = "return";
pub const UNEARTH_EVENT_ACTIVATE: &str = "activate";
pub const UNEARTH_GRANT_EVENT: &str = "characteristics.evaluate";

pub const UNEARTH_HANDLER_V1: &str = "ability.activated.unearth.v1";
pub const UNEARTH_HANDLER_V2: &str = "ability.activated.unearth.v2";
pub const UNEARTH_GRANT_HANDLER_V1: &str = "continuous.ability.graveyard-unearth-grant.v1";
pub const UNEARTH_CAPABILITY_FIXED_MANA: &str = "activation.unearth.fixed_mana";
pub const UNEARTH_CAPABILITY_ENERGY: &str = "activation.unearth.energy_payment";

const UNEARTH_INST_KEYS: &[&str] = &["action", "op"];

const UNEARTH_HANDLER_WRAPPER_KEYS: &[&str] = &[
    "ability",
    "event",
    "handler_id",
    "requires_complete_card_program",
    "schema_version",
];

const UNEARTH_V1_ABILITY_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "line_index",
    "mana_cost",
    "oracle_line",
    "schema_version",
];

const UNEARTH_V2_ABILITY_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "energy_payment",
    "line_index",
    "oracle_line",
    "schema_version",
];

const UNEARTH_GRANT_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "predicate",
    "schema_version",
];

const MANA_KEYS: &[&str] = &["B", "C", "G", "GENERIC", "R", "U", "W"];

// ---------------------------------------------------------------------------
// CR 702.84 typed specifications
// ---------------------------------------------------------------------------

/// Timing of the delayed exile trigger created by unearth (CR 702.84a).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UnearthDelayedExileStep {
    /// "Exile it at the beginning of the next end step."
    NextEndStep,
}

/// Replacement effect installed on the unearthed permanent (CR 702.84a).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UnearthLeaveReplacement {
    /// "If it would leave the battlefield, exile it instead of putting it anywhere else."
    ExileInsteadOfAnyOtherZone,
}

/// Exact CR 702.84a resolution contract for returning an unearthed card.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthReturnSpec {
    pub from_zone: Zone,
    pub to_zone: Zone,
    /// Unearth always returns the permanent untapped.
    pub tapped: bool,
    /// Returned under its owner's control (graveyard owner).
    pub owner_control: bool,
    /// "Unearth only as a sorcery."
    pub sorcery_speed_only: bool,
    /// Sets `PermanentStatuses.unearthed = true` via `PermanentStatusChange::Unearth`.
    pub mark_unearthed_status: bool,
    /// "It gains haste."
    pub granted_keyword: Keyword,
    /// Delayed triggered ability pinned to the returned incarnation.
    pub delayed_exile_step: UnearthDelayedExileStep,
    /// Replacement effect redirecting non-exile departures to exile.
    pub leave_bf_replacement: UnearthLeaveReplacement,
    /// Exact leave-replacement profile version (matches `rules_profile.rs:345`).
    pub leave_replacement_version: u16,
}

impl UnearthReturnSpec {
    /// Canonical CR 702.84a return specification.
    pub const fn canonical_cr_702_84() -> Self {
        Self {
            from_zone: Zone::Graveyard,
            to_zone: Zone::Battlefield,
            tapped: false,
            owner_control: true,
            sorcery_speed_only: true,
            mark_unearthed_status: true,
            granted_keyword: Keyword::Haste,
            delayed_exile_step: UnearthDelayedExileStep::NextEndStep,
            leave_bf_replacement: UnearthLeaveReplacement::ExileInsteadOfAnyOtherZone,
            leave_replacement_version: 1,
        }
    }
}

/// Activation cost variant for an unearth ability.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum UnearthCostSpec {
    /// `ability.activated.unearth.v1` — fixed mana vector (e.g. *Royal Warden* `{3}{B}`).
    Mana { mana_cost: ManaCost },
    /// `ability.activated.unearth.v2` — fixed energy payment (e.g. *Salvation Colossus* `8 {E}`).
    Energy { amount: u16 },
}

/// Validated `{"action": "return", "op": "unearth"}` instruction node.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthInstructionSpec {
    pub action: String,
    pub return_spec: UnearthReturnSpec,
}

/// Complete validated CR 702.84 unearth source specification combining handler
/// metadata, activation cost, and canonical CR 702.84a return semantics.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthSourceSpec {
    pub ability_id: String,
    pub handler_id: String,
    pub handler_schema_version: u16,
    pub line_index: u64,
    pub cost_text: String,
    pub oracle_line: String,
    pub requires_complete_card_program: bool,
    pub cost: UnearthCostSpec,
    pub return_spec: UnearthReturnSpec,
}

/// Validated `continuous.ability.graveyard-unearth-grant.v1` descriptor envelope
/// (e.g. *Mishra, Tamer of Mak Fawa*, *Sedris, the Traitor King*).
#[derive(Clone, Debug, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthGrantSpec {
    pub handler_id: String,
    pub handler_schema_version: u16,
    pub event: String,
    pub modifier_json: Value,
    pub predicate_json: Value,
    pub return_spec: UnearthReturnSpec,
}

// ---------------------------------------------------------------------------
// Shared strict helpers
// ---------------------------------------------------------------------------

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    keys: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in keys {
        if !map.contains_key(*key) {
            return Err(err(format!("{label} is missing required key {key:?}")));
        }
    }
    for key in map.keys() {
        if !keys.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected key {key:?}")));
        }
    }
    Ok(())
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_UNEARTH_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema_version >= {MIN_UNEARTH_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_non_empty_str<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a str> {
    let val = map
        .get(key)
        .ok_or_else(|| err(format!("{label} missing required key `{key}`")))?;
    let s = exact_str(val, &format!("{label}.{key}"))?;
    if s.trim().is_empty() {
        return Err(err(format!("{label}.{key} must be non-empty")));
    }
    Ok(s)
}

fn mana_cost_is_zero(cost: &ManaCost) -> bool {
    cost.generic == 0 && cost.colored.iter().all(|&c| c == 0)
}

/// Strict parser for the 7-key corpus mana vector `{W,U,B,R,G,C,GENERIC}`.
pub fn parse_unearth_mana_vector(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    require_exact_map_keys(obj, MANA_KEYS, label)?;

    let w = exact_u16(&obj["W"], &format!("{label}.W"))?;
    let u = exact_u16(&obj["U"], &format!("{label}.U"))?;
    let b = exact_u16(&obj["B"], &format!("{label}.B"))?;
    let r = exact_u16(&obj["R"], &format!("{label}.R"))?;
    let g = exact_u16(&obj["G"], &format!("{label}.G"))?;
    let c = exact_u16(&obj["C"], &format!("{label}.C"))?;
    let generic = exact_u16(&obj["GENERIC"], &format!("{label}.GENERIC"))?;

    // Order matches `ManaColor::ALL = [White, Blue, Black, Red, Green, Colorless]`.
    Ok(ManaCost {
        generic,
        colored: [w, u, b, r, g, c],
    })
}

// ---------------------------------------------------------------------------
// Validators
// ---------------------------------------------------------------------------

/// Enforce every CR 702.84a invariant on an `UnearthReturnSpec`.
pub fn validate_unearth_return_spec(spec: &UnearthReturnSpec) -> LoweringResult<()> {
    if spec.from_zone != Zone::Graveyard {
        return Err(err(
            "unearth return_spec.from_zone must be Zone::Graveyard (CR 702.84a)",
        ));
    }
    if spec.to_zone != Zone::Battlefield {
        return Err(err(
            "unearth return_spec.to_zone must be Zone::Battlefield (CR 702.84a)",
        ));
    }
    if spec.tapped {
        return Err(err(
            "unearth return_spec.tapped must be false (CR 702.84a returns untapped)",
        ));
    }
    if !spec.owner_control {
        return Err(err(
            "unearth return_spec.owner_control must be true (CR 702.84a)",
        ));
    }
    if !spec.sorcery_speed_only {
        return Err(err(
            "unearth return_spec.sorcery_speed_only must be true (CR 702.84a)",
        ));
    }
    if !spec.mark_unearthed_status {
        return Err(err(
            "unearth return_spec.mark_unearthed_status must be true",
        ));
    }
    if spec.granted_keyword != Keyword::Haste {
        return Err(err(
            "unearth return_spec.granted_keyword must be Keyword::Haste (CR 702.84a)",
        ));
    }
    if spec.delayed_exile_step != UnearthDelayedExileStep::NextEndStep {
        return Err(err(
            "unearth delayed_exile_step must be NextEndStep (CR 702.84a)",
        ));
    }
    if spec.leave_bf_replacement != UnearthLeaveReplacement::ExileInsteadOfAnyOtherZone {
        return Err(err(
            "unearth leave_bf_replacement must be ExileInsteadOfAnyOtherZone (CR 702.84a)",
        ));
    }
    if spec.leave_replacement_version != 1 {
        return Err(err(format!(
            "unearth leave_replacement_version must be 1, got {}",
            spec.leave_replacement_version
        )));
    }
    Ok(())
}

/// Validate a full `UnearthSourceSpec` (invariants + non-empty metadata + non-zero cost).
pub fn validate_unearth_source_spec(spec: &UnearthSourceSpec) -> LoweringResult<()> {
    validate_unearth_return_spec(&spec.return_spec)?;
    if spec.ability_id.trim().is_empty() {
        return Err(err("unearth ability_id must be non-empty"));
    }
    if spec.cost_text.trim().is_empty() {
        return Err(err("unearth cost_text must be non-empty"));
    }
    if spec.oracle_line.trim().is_empty() {
        return Err(err("unearth oracle_line must be non-empty"));
    }
    if !spec.requires_complete_card_program {
        return Err(err(
            "unearth requires_complete_card_program must be true",
        ));
    }
    match (&spec.handler_id[..], spec.handler_schema_version, &spec.cost) {
        (UNEARTH_HANDLER_V1, 1, UnearthCostSpec::Mana { mana_cost }) => {
            if mana_cost_is_zero(mana_cost) {
                return Err(err("unearth v1 mana_cost must be non-zero"));
            }
        }
        (UNEARTH_HANDLER_V2, 2, UnearthCostSpec::Energy { amount }) => {
            if *amount == 0 {
                return Err(err("unearth v2 energy_payment must be > 0"));
            }
        }
        _ => {
            return Err(err(format!(
                "unearth handler_id `{}` v{} does not match cost variant",
                spec.handler_id, spec.handler_schema_version
            )));
        }
    }
    Ok(())
}

/// Validate that the enclosing `AbilityIR` is an untargeted graveyard activation.
pub fn validate_unearth_ability_context(
    schema_version: u16,
    ability: &AbilityIR,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    require_v6(schema_version, "unearth")?;
    if ability.event != UNEARTH_EVENT_ACTIVATE {
        return Err(err(format!(
            "unearth requires event `{UNEARTH_EVENT_ACTIVATE}`, got `{}`",
            ability.event
        )));
    }
    if ability.active_zone != "graveyard" {
        return Err(err(format!(
            "unearth requires active_zone `graveyard`, got `{}`",
            ability.active_zone
        )));
    }
    if !targets.is_empty() {
        return Err(err("unearth must be untargeted (targets must be empty)"));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Schema-v6 gated parsers
// ---------------------------------------------------------------------------

/// Parse and validate `{"action": "return", "op": "unearth"}` (62 corpus nodes).
pub fn parse_unearth_instruction(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<UnearthInstructionSpec> {
    require_v6(schema_version, "unearth instruction")?;
    require_exact_map_keys(map, UNEARTH_INST_KEYS, "unearth")?;

    let op = require_non_empty_str(map, "op", "unearth")?;
    if op != UNEARTH_OP {
        return Err(err(format!("expected op `{UNEARTH_OP}`, got `{op}`")));
    }
    let action = require_non_empty_str(map, "action", "unearth")?;
    if action != UNEARTH_ACTION_RETURN {
        return Err(err(format!(
            "unearth requires `action: \"{UNEARTH_ACTION_RETURN}\"`, got `{action}`"
        )));
    }

    let return_spec = UnearthReturnSpec::canonical_cr_702_84();
    validate_unearth_return_spec(&return_spec)?;
    Ok(UnearthInstructionSpec {
        action: action.to_string(),
        return_spec,
    })
}

/// Parse and validate `ability.activated.unearth.v1` (fixed mana cost; 61 corpus nodes).
pub fn parse_unearth_handler_v1(
    schema_version: u16,
    descriptor: &Map<String, Value>,
) -> LoweringResult<UnearthSourceSpec> {
    require_v6(schema_version, UNEARTH_HANDLER_V1)?;
    require_exact_map_keys(descriptor, UNEARTH_HANDLER_WRAPPER_KEYS, UNEARTH_HANDLER_V1)?;

    let handler_id = require_non_empty_str(descriptor, "handler_id", UNEARTH_HANDLER_V1)?;
    if handler_id != UNEARTH_HANDLER_V1 {
        return Err(err(format!(
            "expected handler_id `{UNEARTH_HANDLER_V1}`, got `{handler_id}`"
        )));
    }
    let event = require_non_empty_str(descriptor, "event", UNEARTH_HANDLER_V1)?;
    if event != UNEARTH_EVENT_ACTIVATE {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V1} requires event `{UNEARTH_EVENT_ACTIVATE}`, got `{event}`"
        )));
    }
    let wrapper_ver = exact_u16(
        &descriptor["schema_version"],
        &format!("{UNEARTH_HANDLER_V1}.schema_version"),
    )?;
    if wrapper_ver != 1 {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V1} requires schema_version 1, got {wrapper_ver}"
        )));
    }
    let requires_complete = exact_bool(
        &descriptor["requires_complete_card_program"],
        &format!("{UNEARTH_HANDLER_V1}.requires_complete_card_program"),
    )?;
    if !requires_complete {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V1} requires requires_complete_card_program == true"
        )));
    }

    let ab = descriptor["ability"]
        .as_object()
        .ok_or_else(|| err(format!("{UNEARTH_HANDLER_V1}.ability must be an object")))?;
    require_exact_map_keys(ab, UNEARTH_V1_ABILITY_KEYS, "unearth.v1.ability")?;

    let ab_ver = exact_u16(&ab["schema_version"], "unearth.v1.ability.schema_version")?;
    if ab_ver != 1 {
        return Err(err(format!(
            "unearth.v1.ability requires schema_version 1, got {ab_ver}"
        )));
    }
    let ability_id = require_non_empty_str(ab, "ability_id", "unearth.v1.ability")?;
    let cost_text = require_non_empty_str(ab, "cost_text", "unearth.v1.ability")?;
    let oracle_line = require_non_empty_str(ab, "oracle_line", "unearth.v1.ability")?;
    let line_index = exact_u64(&ab["line_index"], "unearth.v1.ability.line_index")?;
    let mana_cost = parse_unearth_mana_vector(&ab["mana_cost"], "unearth.v1.ability.mana_cost")?;

    let spec = UnearthSourceSpec {
        ability_id: ability_id.to_string(),
        handler_id: handler_id.to_string(),
        handler_schema_version: wrapper_ver,
        line_index,
        cost_text: cost_text.to_string(),
        oracle_line: oracle_line.to_string(),
        requires_complete_card_program: requires_complete,
        cost: UnearthCostSpec::Mana { mana_cost },
        return_spec: UnearthReturnSpec::canonical_cr_702_84(),
    };
    validate_unearth_source_spec(&spec)?;
    Ok(spec)
}

/// Parse and validate `ability.activated.unearth.v2` (energy payment; *Salvation Colossus*).
pub fn parse_unearth_handler_v2(
    schema_version: u16,
    descriptor: &Map<String, Value>,
) -> LoweringResult<UnearthSourceSpec> {
    require_v6(schema_version, UNEARTH_HANDLER_V2)?;
    require_exact_map_keys(descriptor, UNEARTH_HANDLER_WRAPPER_KEYS, UNEARTH_HANDLER_V2)?;

    let handler_id = require_non_empty_str(descriptor, "handler_id", UNEARTH_HANDLER_V2)?;
    if handler_id != UNEARTH_HANDLER_V2 {
        return Err(err(format!(
            "expected handler_id `{UNEARTH_HANDLER_V2}`, got `{handler_id}`"
        )));
    }
    let event = require_non_empty_str(descriptor, "event", UNEARTH_HANDLER_V2)?;
    if event != UNEARTH_EVENT_ACTIVATE {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V2} requires event `{UNEARTH_EVENT_ACTIVATE}`, got `{event}`"
        )));
    }
    let wrapper_ver = exact_u16(
        &descriptor["schema_version"],
        &format!("{UNEARTH_HANDLER_V2}.schema_version"),
    )?;
    if wrapper_ver != 2 {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V2} requires schema_version 2, got {wrapper_ver}"
        )));
    }
    let requires_complete = exact_bool(
        &descriptor["requires_complete_card_program"],
        &format!("{UNEARTH_HANDLER_V2}.requires_complete_card_program"),
    )?;
    if !requires_complete {
        return Err(err(format!(
            "{UNEARTH_HANDLER_V2} requires requires_complete_card_program == true"
        )));
    }

    let ab = descriptor["ability"]
        .as_object()
        .ok_or_else(|| err(format!("{UNEARTH_HANDLER_V2}.ability must be an object")))?;
    require_exact_map_keys(ab, UNEARTH_V2_ABILITY_KEYS, "unearth.v2.ability")?;

    let ab_ver = exact_u16(&ab["schema_version"], "unearth.v2.ability.schema_version")?;
    if ab_ver != 2 {
        return Err(err(format!(
            "unearth.v2.ability requires schema_version 2, got {ab_ver}"
        )));
    }
    let ability_id = require_non_empty_str(ab, "ability_id", "unearth.v2.ability")?;
    let cost_text = require_non_empty_str(ab, "cost_text", "unearth.v2.ability")?;
    let oracle_line = require_non_empty_str(ab, "oracle_line", "unearth.v2.ability")?;
    let line_index = exact_u64(&ab["line_index"], "unearth.v2.ability.line_index")?;
    let amount = exact_u16(
        &ab["energy_payment"],
        "unearth.v2.ability.energy_payment",
    )?;

    let spec = UnearthSourceSpec {
        ability_id: ability_id.to_string(),
        handler_id: handler_id.to_string(),
        handler_schema_version: wrapper_ver,
        line_index,
        cost_text: cost_text.to_string(),
        oracle_line: oracle_line.to_string(),
        requires_complete_card_program: requires_complete,
        cost: UnearthCostSpec::Energy { amount },
        return_spec: UnearthReturnSpec::canonical_cr_702_84(),
    };
    validate_unearth_source_spec(&spec)?;
    Ok(spec)
}

/// Parse and validate `continuous.ability.graveyard-unearth-grant.v1`
/// (*Mishra, Tamer of Mak Fawa*, *Sedris, the Traitor King*).
pub fn parse_unearth_grant_handler(
    schema_version: u16,
    descriptor: &Map<String, Value>,
) -> LoweringResult<UnearthGrantSpec> {
    require_v6(schema_version, UNEARTH_GRANT_HANDLER_V1)?;
    require_exact_map_keys(descriptor, UNEARTH_GRANT_KEYS, UNEARTH_GRANT_HANDLER_V1)?;

    let handler_id = require_non_empty_str(descriptor, "handler_id", UNEARTH_GRANT_HANDLER_V1)?;
    if handler_id != UNEARTH_GRANT_HANDLER_V1 {
        return Err(err(format!(
            "expected handler_id `{UNEARTH_GRANT_HANDLER_V1}`, got `{handler_id}`"
        )));
    }
    let event = require_non_empty_str(descriptor, "event", UNEARTH_GRANT_HANDLER_V1)?;
    if event != UNEARTH_GRANT_EVENT {
        return Err(err(format!(
            "{UNEARTH_GRANT_HANDLER_V1} requires event `{UNEARTH_GRANT_EVENT}`, got `{event}`"
        )));
    }
    let handler_ver = exact_u16(
        &descriptor["schema_version"],
        &format!("{UNEARTH_GRANT_HANDLER_V1}.schema_version"),
    )?;
    if handler_ver != 1 {
        return Err(err(format!(
            "{UNEARTH_GRANT_HANDLER_V1} requires schema_version 1, got {handler_ver}"
        )));
    }
    if !descriptor["modifier"].is_object() {
        return Err(err(format!(
            "{UNEARTH_GRANT_HANDLER_V1}.modifier must be a JSON object"
        )));
    }
    if !descriptor["predicate"].is_object() {
        return Err(err(format!(
            "{UNEARTH_GRANT_HANDLER_V1}.predicate must be a JSON object"
        )));
    }

    let return_spec = UnearthReturnSpec::canonical_cr_702_84();
    validate_unearth_return_spec(&return_spec)?;
    Ok(UnearthGrantSpec {
        handler_id: handler_id.to_string(),
        handler_schema_version: handler_ver,
        event: event.to_string(),
        modifier_json: descriptor["modifier"].clone(),
        predicate_json: descriptor["predicate"].clone(),
        return_spec,
    })
}

/// Fail-closed `OPCODE_TABLE` lowering handler for `unearth` until
/// `Operation::UnearthSource` lands in `artifacts/instruction.rs`.
pub(super) fn lower_unearth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _inst = parse_unearth_instruction(ctx.schema_version, map)?;
    let ab = ctx
        .current_ability
        .ok_or_else(|| err("`unearth` requires an active ability context"))?;
    validate_unearth_ability_context(ctx.schema_version, ab, targets)?;
    Err(err(
        "`unearth` validated CR 702.84a spec (untapped graveyard return, haste, next-end-step exile, leave-battlefield exile replacement), blocked on missing `Operation::UnearthSource`",
    ))
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn royal_warden_descriptor() -> Value {
        json!({
            "handler_id": "ability.activated.unearth.v1",
            "event": "activate",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{3}{B}",
                "line_index": 1,
                "mana_cost": {
                    "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 3
                },
                "oracle_line": "Unearth {3}{B} ({3}{B}: Return this card from your graveyard to the battlefield. It gains haste. Exile it at the beginning of the next end step or if it would leave the battlefield. Unearth only as a sorcery.)",
                "schema_version": 1
            }
        })
    }

    #[test]
    fn royal_warden_unearth_v1_parses_and_enforces_cr_702_84_invariants() {
        let desc = royal_warden_descriptor();
        let spec = parse_unearth_handler_v1(6, desc.as_object().unwrap()).unwrap();
        assert_eq!(spec.ability_id, "ab2");
        assert_eq!(spec.cost_text, "{3}{B}");
        assert_eq!(
            spec.cost,
            UnearthCostSpec::Mana {
                mana_cost: ManaCost {
                    generic: 3,
                    colored: [0, 0, 1, 0, 0, 0],
                }
            }
        );
        assert_eq!(spec.return_spec.from_zone, Zone::Graveyard);
        assert_eq!(spec.return_spec.to_zone, Zone::Battlefield);
        assert!(!spec.return_spec.tapped);
        assert!(spec.return_spec.owner_control);
        assert!(spec.return_spec.sorcery_speed_only);
        assert!(spec.return_spec.mark_unearthed_status);
        assert_eq!(spec.return_spec.granted_keyword, Keyword::Haste);
        assert_eq!(
            spec.return_spec.delayed_exile_step,
            UnearthDelayedExileStep::NextEndStep
        );
        assert_eq!(
            spec.return_spec.leave_bf_replacement,
            UnearthLeaveReplacement::ExileInsteadOfAnyOtherZone
        );
        assert_eq!(spec.return_spec.leave_replacement_version, 1);

        let inst = json!({"op": "unearth", "action": "return"});
        let parsed_inst = parse_unearth_instruction(6, inst.as_object().unwrap()).unwrap();
        assert_eq!(parsed_inst.action, "return");
        assert_eq!(parsed_inst.return_spec, spec.return_spec);
    }

    #[test]
    fn scrapwork_cohort_unearth_v1_parses_with_white_mana_cost() {
        let desc = json!({
            "handler_id": "ability.activated.unearth.v1",
            "event": "activate",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{2}{W}",
                "line_index": 1,
                "mana_cost": {
                    "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 2
                },
                "oracle_line": "Unearth {2}{W} ({2}{W}: Return this card from your graveyard to the battlefield. It gains haste. Exile it at the beginning of the next end step or if it would leave the battlefield. Unearth only as a sorcery.)",
                "schema_version": 1
            }
        });
        let spec = parse_unearth_handler_v1(6, desc.as_object().unwrap()).unwrap();
        assert_eq!(
            spec.cost,
            UnearthCostSpec::Mana {
                mana_cost: ManaCost {
                    generic: 2,
                    colored: [1, 0, 0, 0, 0, 0],
                }
            }
        );
    }

    #[test]
    fn salvation_colossus_energy_unearth_v2_parses_and_rejects_zero_energy() {
        let mut desc = json!({
            "handler_id": "ability.activated.unearth.v2",
            "event": "activate",
            "requires_complete_card_program": true,
            "schema_version": 2,
            "ability": {
                "ability_id": "ab3",
                "cost_text": "Pay eight {E}",
                "energy_payment": 8,
                "line_index": 2,
                "oracle_line": "Unearth—Pay eight {E}.",
                "schema_version": 2
            }
        });
        let spec = parse_unearth_handler_v2(6, desc.as_object().unwrap()).unwrap();
        assert_eq!(spec.cost, UnearthCostSpec::Energy { amount: 8 });
        assert_eq!(spec.return_spec, UnearthReturnSpec::canonical_cr_702_84());

        desc["ability"]["energy_payment"] = json!(0);
        assert!(parse_unearth_handler_v2(6, desc.as_object().unwrap()).is_err());
    }

    #[test]
    fn graveyard_unearth_grant_parses_and_validates_envelope() {
        let desc = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.ability.graveyard-unearth-grant.v1",
            "modifier": {"add_ability_fragments": []},
            "predicate": {"types_any": ["artifact"], "zones": ["graveyard"]},
            "schema_version": 1
        });
        let grant = parse_unearth_grant_handler(6, desc.as_object().unwrap()).unwrap();
        assert_eq!(grant.handler_id, UNEARTH_GRANT_HANDLER_V1);
        assert_eq!(grant.event, "characteristics.evaluate");
        assert_eq!(grant.return_spec, UnearthReturnSpec::canonical_cr_702_84());

        assert!(parse_unearth_grant_handler(5, desc.as_object().unwrap()).is_err());
    }

    #[test]
    fn unearth_validators_gate_schema_v6_and_reject_malformed_inputs() {
        let inst = json!({"op": "unearth", "action": "return"});
        assert!(parse_unearth_instruction(5, inst.as_object().unwrap()).is_err());

        let bad_action = json!({"op": "unearth", "action": "exile"});
        assert!(parse_unearth_instruction(6, bad_action.as_object().unwrap()).is_err());

        let extra_key = json!({"op": "unearth", "action": "return", "tapped": true});
        assert!(parse_unearth_instruction(6, extra_key.as_object().unwrap()).is_err());

        let mut tapped_spec = UnearthReturnSpec::canonical_cr_702_84();
        tapped_spec.tapped = true;
        assert!(validate_unearth_return_spec(&tapped_spec).is_err());

        let mut no_haste = UnearthReturnSpec::canonical_cr_702_84();
        no_haste.granted_keyword = Keyword::Flying;
        assert!(validate_unearth_return_spec(&no_haste).is_err());

        let zero_mana = royal_warden_descriptor();
        let mut zero_mana_obj = zero_mana.as_object().unwrap().clone();
        zero_mana_obj.get_mut("ability").unwrap()["mana_cost"]["B"] = json!(0);
        zero_mana_obj.get_mut("ability").unwrap()["mana_cost"]["GENERIC"] = json!(0);
        assert!(parse_unearth_handler_v1(6, &zero_mana_obj).is_err());
    }
}
