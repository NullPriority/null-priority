//! W8_HOOKLIST: Wave 8G additive zero-compile submodule for static speed, attached control,
//! power-up-once activation limit, and optional exert-as-attacks lowering (not yet wired).
//!
//! Target patterns mined from `np_project_v6_wave7_final/results.jsonl` joined with
//! `corpus_enriched_jsonl` (141 total occurrences / 132 commander-legal / 110 card_blocked_native):
//! 1. `ability.static.start-your-engines.v1` (50 total / 41 cmd / 35 card_blocked_native;
//!    template `start-engines-player-speed-v1`, cap `variant.speed.player` —
//!    *Momentum Breaker*, *Point the Way*, *Lightwheel Enhancements*, *Burnout Bashtronaut*,
//!    *Goblin Surveyor*, *Gastal Raider*, etc.)
//!    - Replaces Wave 7 blocker:
//!      `unsupported continuous handler envelope for ability.static.start-your-engines.v1 v1 is missing required key "condition"` (50/50).
//! 2. `continuous.control.attached-source.v1` (39 total / 39 cmd / 28 card_blocked_native;
//!    template `static-attached-control-v1`, cap `continuous.control.attached_source` —
//!    *Take Possession*, *Spirit Away*, *Illusory Gains*, *Biting Tether*, *Binding Grasp*,
//!    *In Bolas's Clutches*, etc.)
//!    - Replaces Wave 7 blocker:
//!      `unsupported continuous handler envelope for continuous.control.attached-source.v1 v1 is missing required key "condition"` (39/39).
//! 3. `activation_limit "power_up_once"` (30 total / 30 cmd / 25 card_blocked_native;
//!    handler `activation.catalog.pinned.v1` v1, cap `activation.power_up.entered_turn_cost` —
//!    *Unliving Legionnaire*, *Shang-Chi, Martial Mentor*, *Brawn, Amadeus Cho*,
//!    *Jack of Hearts, Volatile Hero*, *Captain Marvel, Earth's Protector*, *Hulk, Gamma Goliath*, etc.)
//!    - Replaces Wave 7 blocker:
//!      `activation_limit "power_up_once" is not yet represented in artifacts::ActivationUseLimit` (30/30).
//! 4. `ability.static.exert-as-attacks.v1` (22 total / 22 cmd / 22 card_blocked_native;
//!    template `optional-exert-as-attacks-v1`, cap `combat.attack.exert` [+ `combat.attack.exert_first_this_turn`
//!    for fragment v2: *Combat Celebrant*] — *Nef-Crop Entangler*, *Anep, Vizier of Hazoret*,
//!    *Clockwork Droid*, *Watchful Naga*, *Rhet-Crop Spearmaster*, *Gust Walker*, etc.)
//!    - Replaces Wave 7 blocker:
//!      `unsupported continuous handler envelope for ability.static.exert-as-attacks.v1 v1 is missing required key "condition"` (22/22).
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_static_speed_exert;` next to the other `w8_*` lowering submodules.
//! - `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!   - Inside the `match (handler_id, version)` block under `EVENT_EVALUATE` (around lines
//!     7272-7371, before the `_ => has_exact_keys(..., &["handler_id", "schema_version",
//!     "event", "condition", "modifier"], ...)` fallback at line 7371), delegate to:
//!     `if let Some(spec) = super::w8_static_speed_exert::try_lower_w8_static_speed_exert(ctx, ability)? { ... }`
//!     handling all 3 `characteristics.evaluate` handlers without requiring `"condition"`.
//! - `rust/rules-runtime/src/game/lowering/activations.rs`:
//!   - Inside `activation_limit_value` (around line 1971, `"power_up_once"` arm), delegate to:
//!     `super::w8_static_speed_exert::parse_power_up_once_limit(ctx.schema_version, ability, handler_ability)`
//!     and map to `ActivationUseLimit::PowerUpOnce`.
//! - `rust/rules-runtime/src/game/artifacts/activation_requirements.rs`:
//!   - Add `PowerUpOnce` variant to `ActivationUseLimit` (line 31), update `ActivationUseLimit::ALL`,
//!     `max_per_turn` (`None`), `is_usage_cap` (`false`), and `restricts_timing` (`false`).
//! - `rust/rules-runtime/src/game/actions/activation.rs` & `activation_requirements.rs`:
//!   - Map `ActivationUseLimit::PowerUpOnce` in `From<ActivationUseLimit> for ActivationLimitWindow`
//!     (around line 248, once-per-object-or-entered-turn window) and enforce the entered-turn
//!     power-up cost/flag check so each permanent may activate its `power_up_once` ability only once.
//! - `rust/rules-runtime/src/game/artifacts/program.rs` (or `artifacts/continuous.rs`):
//!   - Add `AbilityKind` variants (all returning `true` from `requires_v6()`):
//!     - `StartYourEngines { spec: StartYourEnginesSpec }` -> `"start_your_engines"`
//!     - `AttachedSourceControl { spec: AttachedSourceControlSpec }` -> `"attached_source_control"`
//!     - `ExertAsAttacks { spec: ExertAsAttacksSpec }` -> `"exert_as_attacks"`
//! - Downstream runtime hooks (beyond this lowering module):
//!   - Speed / Start your engines! (CR 702.179): when a player controls a permanent with
//!     `StartYourEngines` and their speed is 0, set their speed to 1.
//!   - Control-changing Aura/Equipment (CR 613.1b Layer 2): when an attachment with
//!     `AttachedSourceControl { controller: SourceController }` is attached to a permanent on
//!     the battlefield, set the attached permanent's controller to the attachment's controller.
//!   - Declare attackers (CR 701.39 / 508.1): for an attacking creature with `ExertAsAttacks`,
//!     offer the optional exert choice (requiring `!exerted_this_turn` when
//!     `ExertAsAttacksMode::FirstTimeThisTurn`), mark it exerted for the next untap step, and
//!     fire the linked trigger identified by `result_semantic_key`.
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` for every pattern in this module
//! - Wrong outer `ability.event` / `ability.active_zone` / non-empty `effects` / unexpected
//!   `destination`, `event_condition`, `target_schema`, `cost_schema`, or `trigger_limit`
//! - Multiple handlers or missing/unexpected handler, fragment, or `power_up` keys
//! - Missing required capabilities (and strict v1 vs v2 capability coupling for `exert_as_attacks`)
//! - Any `controller` value other than `"source_controller"` for `attached-source.v1`
//! - Non-empty `activation_conditions` or missing/wrong `power_up` metadata for `power_up_once`
//! - Empty or malformed `result_semantic_key` for `exert-as-attacks.v1`
//!
//! Zero card-name dispatch, zero shortcuts, zero `todo!`, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_nonempty_str, exact_str, exact_u64,
    has_exact_keys, require_version_one,
};
use super::input::AbilityIR;

pub const EVENT_CHARACTERISTICS_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_ACTIVATE: &str = "activate";
pub const ACTIVE_ZONE_BATTLEFIELD: &str = "battlefield";

pub const HANDLER_START_YOUR_ENGINES_V1: &str = "ability.static.start-your-engines.v1";
pub const HANDLER_ATTACHED_SOURCE_CONTROL_V1: &str = "continuous.control.attached-source.v1";
pub const HANDLER_ACTIVATION_CATALOG_PINNED_V1: &str = "activation.catalog.pinned.v1";
pub const HANDLER_EXERT_AS_ATTACKS_V1: &str = "ability.static.exert-as-attacks.v1";

pub const CAP_START_YOUR_ENGINES: &str = "variant.speed.player";
pub const CAP_ATTACHED_SOURCE_CONTROL: &str = "continuous.control.attached_source";
pub const CAP_POWER_UP_ENTERED_TURN: &str = "activation.power_up.entered_turn_cost";
pub const CAP_EXERT_AS_ATTACKS: &str = "combat.attack.exert";
pub const CAP_EXERT_FIRST_THIS_TURN: &str = "combat.attack.exert_first_this_turn";

pub const ACTIVATION_LIMIT_POWER_UP_ONCE: &str = "power_up_once";

const START_ENGINES_HANDLER_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const ATTACHED_CONTROL_HANDLER_KEYS: &[&str] =
    &["controller", "event", "handler_id", "schema_version"];
const EXERT_HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const EXERT_VALUE_KEYS: &[&str] = &["result_semantic_key", "schema_version"];
const POWER_UP_META_KEYS: &[&str] = &["schema_version"];

/// Typed spec for `ability.static.start-your-engines.v1` (CR 702.179).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StartYourEnginesSpec {
    pub schema_version: u8,
}

/// Closed controller binding for `continuous.control.attached-source.v1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedControlController {
    SourceController,
}

/// Typed spec for `continuous.control.attached-source.v1` (Layer 2 control effect).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedSourceControlSpec {
    pub schema_version: u8,
    pub controller: AttachedControlController,
}

/// Typed spec for `activation_limit: "power_up_once"` on `activation.catalog.pinned.v1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PowerUpOnceSpec {
    pub schema_version: u8,
    pub entered_turn_cost: bool,
}

/// Mode for `ability.static.exert-as-attacks.v1` fragment schema versions.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ExertAsAttacksMode {
    /// Fragment v1 (21/22 cards): optional exert each time the permanent attacks.
    OptionalOnAttack,
    /// Fragment v2 (1/22 cards, e.g. Combat Celebrant shape): optional exert only if it
    /// hasn't been exerted this turn.
    FirstTimeThisTurn,
}

/// Typed spec for `ability.static.exert-as-attacks.v1` (CR 701.39 / 508.1).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExertAsAttacksSpec {
    pub schema_version: u8,
    pub mode: ExertAsAttacksMode,
    pub result_semantic_key: String,
}

/// Unified lowered output for the three `characteristics.evaluate` handlers in Wave 8G-15.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum W8StaticSpeedExertSpec {
    StartYourEngines(StartYourEnginesSpec),
    AttachedSourceControl(AttachedSourceControlSpec),
    ExertAsAttacks(ExertAsAttacksSpec),
}

impl W8StaticSpeedExertSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }
}

fn require_static_evaluate_shell(ability: &AbilityIR, handler_label: &str) -> LoweringResult<()> {
    if ability.event != EVENT_CHARACTERISTICS_EVALUATE
        || ability.active_zone != ACTIVE_ZONE_BATTLEFIELD
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{handler_label} requires battlefield characteristics.evaluate shell with no extra operands"
        )));
    }
    Ok(())
}

fn require_capability(ability: &AbilityIR, cap: &str, handler_label: &str) -> LoweringResult<()> {
    if !ability.capability_dependencies.iter().any(|c| c == cap) {
        return Err(LoweringError::native(format!(
            "{handler_label} requires capability {cap:?}"
        )));
    }
    Ok(())
}

fn forbid_capability(ability: &AbilityIR, cap: &str, handler_label: &str) -> LoweringResult<()> {
    if ability.capability_dependencies.iter().any(|c| c == cap) {
        return Err(LoweringError::native(format!(
            "{handler_label} must not declare unexpected capability {cap:?}"
        )));
    }
    Ok(())
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {schema_version})"
        )));
    }
    Ok(())
}

fn single_handler_obj(ability: &AbilityIR) -> LoweringResult<Option<&serde_json::Map<String, Value>>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    Ok(ability.handlers[0].as_object())
}

/// Dispatch any of the three `characteristics.evaluate` handlers handled by this module.
/// Returns `Ok(None)` when the ability does not carry one of those handler IDs.
pub fn try_lower_w8_static_speed_exert(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8StaticSpeedExertSpec>> {
    try_lower_w8_static_speed_exert_with_version(ctx.schema_version, ability)
}

/// Version-parameterized entry point for `try_lower_w8_static_speed_exert`.
pub fn try_lower_w8_static_speed_exert_with_version(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8StaticSpeedExertSpec>> {
    let Some(handler_obj) = single_handler_obj(ability)? else {
        return Ok(None);
    };
    let Some(handler_id) = handler_obj.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_START_YOUR_ENGINES_V1 => {
            parse_start_your_engines(schema_version, ability, &ability.handlers[0])
                .map(|spec| Some(W8StaticSpeedExertSpec::StartYourEngines(spec)))
        }
        HANDLER_ATTACHED_SOURCE_CONTROL_V1 => {
            parse_attached_source_control(schema_version, ability, &ability.handlers[0])
                .map(|spec| Some(W8StaticSpeedExertSpec::AttachedSourceControl(spec)))
        }
        HANDLER_EXERT_AS_ATTACKS_V1 => {
            parse_exert_as_attacks(schema_version, ability, &ability.handlers[0])
                .map(|spec| Some(W8StaticSpeedExertSpec::ExertAsAttacks(spec)))
        }
        _ => Ok(None),
    }
}

/// Parse and strictly validate `ability.static.start-your-engines.v1`.
pub fn parse_start_your_engines(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<StartYourEnginesSpec> {
    require_v6(schema_version, HANDLER_START_YOUR_ENGINES_V1)?;
    require_static_evaluate_shell(ability, HANDLER_START_YOUR_ENGINES_V1)?;
    require_capability(ability, CAP_START_YOUR_ENGINES, HANDLER_START_YOUR_ENGINES_V1)?;

    let map = has_exact_keys(
        handler,
        START_ENGINES_HANDLER_KEYS,
        HANDLER_START_YOUR_ENGINES_V1,
    )?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_START_YOUR_ENGINES_V1 {
        return Err(LoweringError::native(format!(
            "expected handler_id {HANDLER_START_YOUR_ENGINES_V1:?}"
        )));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(LoweringError::native(
            "start-your-engines.v1 requires event \"characteristics.evaluate\"",
        ));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;

    Ok(StartYourEnginesSpec { schema_version: 1 })
}

/// Parse and strictly validate `continuous.control.attached-source.v1`.
pub fn parse_attached_source_control(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AttachedSourceControlSpec> {
    require_v6(schema_version, HANDLER_ATTACHED_SOURCE_CONTROL_V1)?;
    require_static_evaluate_shell(ability, HANDLER_ATTACHED_SOURCE_CONTROL_V1)?;
    require_capability(
        ability,
        CAP_ATTACHED_SOURCE_CONTROL,
        HANDLER_ATTACHED_SOURCE_CONTROL_V1,
    )?;

    let map = has_exact_keys(
        handler,
        ATTACHED_CONTROL_HANDLER_KEYS,
        HANDLER_ATTACHED_SOURCE_CONTROL_V1,
    )?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_ATTACHED_SOURCE_CONTROL_V1 {
        return Err(LoweringError::native(format!(
            "expected handler_id {HANDLER_ATTACHED_SOURCE_CONTROL_V1:?}"
        )));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(LoweringError::native(
            "continuous.control.attached-source.v1 requires event \"characteristics.evaluate\"",
        ));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;

    let controller = match exact_str(&map["controller"], "handler.controller")? {
        "source_controller" => AttachedControlController::SourceController,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported attached-source control controller {other:?}"
            )));
        }
    };

    Ok(AttachedSourceControlSpec {
        schema_version: 1,
        controller,
    })
}

/// Parse and strictly validate `activation_limit: "power_up_once"` on an activation ability.
pub fn parse_power_up_once_limit(
    schema_version: u16,
    ability: &AbilityIR,
    handler_ability: &Value,
) -> LoweringResult<PowerUpOnceSpec> {
    require_v6(schema_version, ACTIVATION_LIMIT_POWER_UP_ONCE)?;
    if ability.event != EVENT_ACTIVATE || ability.active_zone != ACTIVE_ZONE_BATTLEFIELD {
        return Err(LoweringError::native(
            "power_up_once requires battlefield activate ability shell",
        ));
    }
    require_capability(
        ability,
        CAP_POWER_UP_ENTERED_TURN,
        ACTIVATION_LIMIT_POWER_UP_ONCE,
    )?;

    let obj = handler_ability
        .as_object()
        .ok_or_else(|| LoweringError::native("power_up_once requires handler.ability object"))?;

    let raw_limit = obj
        .get("activation_limit")
        .ok_or_else(|| LoweringError::native("power_up_once missing activation_limit"))?;
    if exact_str(raw_limit, "ability.activation_limit")? != ACTIVATION_LIMIT_POWER_UP_ONCE {
        return Err(LoweringError::native(
            "expected activation_limit \"power_up_once\"",
        ));
    }

    let raw_conditions = obj
        .get("activation_conditions")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native("power_up_once missing activation_conditions array"))?;
    if !raw_conditions.is_empty() {
        return Err(LoweringError::native(
            "power_up_once requires empty activation_conditions array",
        ));
    }

    let raw_power_up = obj
        .get("power_up")
        .ok_or_else(|| LoweringError::native("power_up_once requires power_up metadata object"))?;
    let power_up_map = has_exact_keys(raw_power_up, POWER_UP_META_KEYS, "ability.power_up")?;
    require_version_one(&power_up_map["schema_version"], "ability.power_up.schema_version")?;

    Ok(PowerUpOnceSpec {
        schema_version: 1,
        entered_turn_cost: true,
    })
}

/// Parse and strictly validate `ability.static.exert-as-attacks.v1` (fragment v1 and v2).
pub fn parse_exert_as_attacks(
    schema_version: u16,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ExertAsAttacksSpec> {
    require_v6(schema_version, HANDLER_EXERT_AS_ATTACKS_V1)?;
    require_static_evaluate_shell(ability, HANDLER_EXERT_AS_ATTACKS_V1)?;
    require_capability(ability, CAP_EXERT_AS_ATTACKS, HANDLER_EXERT_AS_ATTACKS_V1)?;

    let map = has_exact_keys(handler, EXERT_HANDLER_KEYS, HANDLER_EXERT_AS_ATTACKS_V1)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_EXERT_AS_ATTACKS_V1 {
        return Err(LoweringError::native(format!(
            "expected handler_id {HANDLER_EXERT_AS_ATTACKS_V1:?}"
        )));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(LoweringError::native(
            "exert-as-attacks.v1 requires event \"characteristics.evaluate\"",
        ));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;

    let frag_map = has_exact_keys(
        &map["fragment"],
        FRAGMENT_KEYS,
        "exert-as-attacks.v1 fragment",
    )?;
    if exact_str(&frag_map["kind"], "fragment.kind")? != "exert_as_attacks" {
        return Err(LoweringError::native(
            "exert-as-attacks.v1 requires fragment.kind \"exert_as_attacks\"",
        ));
    }

    let val_map = has_exact_keys(
        &frag_map["value"],
        EXERT_VALUE_KEYS,
        "exert-as-attacks.v1 fragment.value",
    )?;
    let frag_version = exact_u64(
        &val_map["schema_version"],
        "fragment.value.schema_version",
    )?;
    let (spec_version, mode) = match frag_version {
        1 => {
            forbid_capability(
                ability,
                CAP_EXERT_FIRST_THIS_TURN,
                "exert-as-attacks.v1 fragment v1",
            )?;
            (1u8, ExertAsAttacksMode::OptionalOnAttack)
        }
        2 => {
            require_capability(
                ability,
                CAP_EXERT_FIRST_THIS_TURN,
                "exert-as-attacks.v1 fragment v2",
            )?;
            (2u8, ExertAsAttacksMode::FirstTimeThisTurn)
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported exert-as-attacks fragment.value.schema_version {other}"
            )));
        }
    };

    let result_semantic_key =
        exact_nonempty_str(&val_map["result_semantic_key"], "fragment.value.result_semantic_key")?;
    if !result_semantic_key.contains(":trigger:") {
        return Err(LoweringError::native(format!(
            "exert-as-attacks result_semantic_key must reference a trigger key (got {result_semantic_key:?})"
        )));
    }

    Ok(ExertAsAttacksSpec {
        schema_version: spec_version,
        mode,
        result_semantic_key: result_semantic_key.to_owned(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn static_ability(handler: Value, caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "00000000-0000-0000-0000-000000000001:static:front:n1".to_owned(),
            ability_id: "static:front:n1".to_owned(),
            face_id: Some("front".to_owned()),
            event: EVENT_CHARACTERISTICS_EVALUATE.to_owned(),
            active_zone: ACTIVE_ZONE_BATTLEFIELD.to_owned(),
            destination: None,
            trust_level: "verified".to_owned(),
            requires_arbiter: false,
            coverage: Vec::new(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers: vec![handler],
            target_schema: None,
            cost_schema: None,
            event_condition: None,
            trigger_limit: None,
            provenance: json!({}),
        }
    }

    fn activate_ability(caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "00000000-0000-0000-0000-000000000002:ability:ab2".to_owned(),
            ability_id: "ability:ab2".to_owned(),
            face_id: Some("front".to_owned()),
            event: EVENT_ACTIVATE.to_owned(),
            active_zone: ACTIVE_ZONE_BATTLEFIELD.to_owned(),
            destination: None,
            trust_level: "verified".to_owned(),
            requires_arbiter: false,
            coverage: Vec::new(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers: Vec::new(),
            target_schema: None,
            cost_schema: None,
            event_condition: None,
            trigger_limit: None,
            provenance: json!({}),
        }
    }

    #[test]
    fn start_your_engines_v1_validates_and_gates_v6() {
        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_START_YOUR_ENGINES_V1,
            "schema_version": 1
        });
        let ab = static_ability(handler.clone(), &[CAP_START_YOUR_ENGINES]);

        let parsed = try_lower_w8_static_speed_exert_with_version(6, &ab)
            .expect("v6 should succeed")
            .expect("should match handler");
        assert_eq!(
            parsed,
            W8StaticSpeedExertSpec::StartYourEngines(StartYourEnginesSpec { schema_version: 1 })
        );
        assert!(parsed.requires_v6());

        assert!(try_lower_w8_static_speed_exert_with_version(5, &ab).is_err());

        let no_cap = static_ability(handler, &[]);
        assert!(try_lower_w8_static_speed_exert_with_version(6, &no_cap).is_err());

        let extra_key = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_START_YOUR_ENGINES_V1,
            "schema_version": 1,
            "condition": null
        });
        let ab_extra = static_ability(extra_key, &[CAP_START_YOUR_ENGINES]);
        assert!(try_lower_w8_static_speed_exert_with_version(6, &ab_extra).is_err());
    }

    #[test]
    fn attached_source_control_v1_requires_source_controller() {
        let handler = json!({
            "controller": "source_controller",
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ATTACHED_SOURCE_CONTROL_V1,
            "schema_version": 1
        });
        let ab = static_ability(handler.clone(), &[CAP_ATTACHED_SOURCE_CONTROL]);

        let parsed = try_lower_w8_static_speed_exert_with_version(6, &ab)
            .expect("v6 should succeed")
            .expect("should match handler");
        assert_eq!(
            parsed,
            W8StaticSpeedExertSpec::AttachedSourceControl(AttachedSourceControlSpec {
                schema_version: 1,
                controller: AttachedControlController::SourceController,
            })
        );

        let bad_ctrl = json!({
            "controller": "owner",
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ATTACHED_SOURCE_CONTROL_V1,
            "schema_version": 1
        });
        let ab_bad = static_ability(bad_ctrl, &[CAP_ATTACHED_SOURCE_CONTROL]);
        assert!(try_lower_w8_static_speed_exert_with_version(6, &ab_bad).is_err());

        let no_cap = static_ability(handler, &[]);
        assert!(try_lower_w8_static_speed_exert_with_version(6, &no_cap).is_err());
    }

    #[test]
    fn power_up_once_requires_v6_cap_empty_conditions_and_meta() {
        let ab = activate_ability(&[CAP_POWER_UP_ENTERED_TURN]);
        let handler_ability = json!({
            "activation_limit": "power_up_once",
            "activation_conditions": [],
            "power_up": { "schema_version": 1 }
        });

        let spec = parse_power_up_once_limit(6, &ab, &handler_ability)
            .expect("valid power_up_once should succeed");
        assert_eq!(
            spec,
            PowerUpOnceSpec {
                schema_version: 1,
                entered_turn_cost: true,
            }
        );

        assert!(parse_power_up_once_limit(5, &ab, &handler_ability).is_err());
        assert!(parse_power_up_once_limit(6, &activate_ability(&[]), &handler_ability).is_err());

        let bad_cond = json!({
            "activation_limit": "power_up_once",
            "activation_conditions": ["your_turn"],
            "power_up": { "schema_version": 1 }
        });
        assert!(parse_power_up_once_limit(6, &ab, &bad_cond).is_err());

        let bad_meta = json!({
            "activation_limit": "power_up_once",
            "activation_conditions": [],
            "power_up": { "schema_version": 2 }
        });
        assert!(parse_power_up_once_limit(6, &ab, &bad_meta).is_err());

        let extra_meta = json!({
            "activation_limit": "power_up_once",
            "activation_conditions": [],
            "power_up": { "schema_version": 1, "extra": true }
        });
        assert!(parse_power_up_once_limit(6, &ab, &extra_meta).is_err());
    }

    #[test]
    fn exert_as_attacks_v1_and_v2_couple_capabilities_strictly() {
        let v1_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_EXERT_AS_ATTACKS_V1,
            "schema_version": 1,
            "fragment": {
                "kind": "exert_as_attacks",
                "value": {
                    "schema_version": 1,
                    "result_semantic_key": "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2"
                }
            }
        });
        let ab_v1 = static_ability(v1_handler.clone(), &[CAP_EXERT_AS_ATTACKS]);
        assert_eq!(
            try_lower_w8_static_speed_exert_with_version(6, &ab_v1)
                .expect("v1 valid")
                .expect("matched"),
            W8StaticSpeedExertSpec::ExertAsAttacks(ExertAsAttacksSpec {
                schema_version: 1,
                mode: ExertAsAttacksMode::OptionalOnAttack,
                result_semantic_key: "04dc245b-011f-4207-ab5c-1528037200f5:trigger:front:n2"
                    .to_owned(),
            })
        );

        // v1 must reject unexpected first-this-turn capability
        let ab_v1_extra_cap = static_ability(
            v1_handler,
            &[CAP_EXERT_AS_ATTACKS, CAP_EXERT_FIRST_THIS_TURN],
        );
        assert!(try_lower_w8_static_speed_exert_with_version(6, &ab_v1_extra_cap).is_err());

        // v2 requires first-this-turn capability
        let v2_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_EXERT_AS_ATTACKS_V1,
            "schema_version": 1,
            "fragment": {
                "kind": "exert_as_attacks",
                "value": {
                    "schema_version": 2,
                    "result_semantic_key": "5e15ff93-99a0-4000-918e-4bd2c257188d:trigger:front:n1"
                }
            }
        });
        let ab_v2_missing_cap = static_ability(v2_handler.clone(), &[CAP_EXERT_AS_ATTACKS]);
        assert!(try_lower_w8_static_speed_exert_with_version(6, &ab_v2_missing_cap).is_err());

        let ab_v2 = static_ability(
            v2_handler,
            &[CAP_EXERT_AS_ATTACKS, CAP_EXERT_FIRST_THIS_TURN],
        );
        assert_eq!(
            try_lower_w8_static_speed_exert_with_version(6, &ab_v2)
                .expect("v2 valid")
                .expect("matched"),
            W8StaticSpeedExertSpec::ExertAsAttacks(ExertAsAttacksSpec {
                schema_version: 2,
                mode: ExertAsAttacksMode::FirstTimeThisTurn,
                result_semantic_key: "5e15ff93-99a0-4000-918e-4bd2c257188d:trigger:front:n1"
                    .to_owned(),
            })
        );
    }

    #[test]
    fn deny_unknown_fields_and_non_matching_handler_passthrough() {
        assert!(serde_json::from_value::<StartYourEnginesSpec>(json!({
            "schema_version": 1,
            "unknown": true
        }))
        .is_err());
        assert!(serde_json::from_value::<AttachedSourceControlSpec>(json!({
            "schema_version": 1,
            "controller": "source_controller",
            "unknown": 1
        }))
        .is_err());
        assert!(serde_json::from_value::<PowerUpOnceSpec>(json!({
            "schema_version": 1,
            "entered_turn_cost": true,
            "unknown": 1
        }))
        .is_err());
        assert!(serde_json::from_value::<ExertAsAttacksSpec>(json!({
            "schema_version": 1,
            "mode": "optional_on_attack",
            "result_semantic_key": "abc:trigger:front:n1",
            "unknown": "x"
        }))
        .is_err());

        let unrelated = static_ability(
            json!({
                "event": "characteristics.evaluate",
                "handler_id": "ability.static.unrelated.v1",
                "schema_version": 1
            }),
            &[],
        );
        assert_eq!(
            try_lower_w8_static_speed_exert_with_version(6, &unrelated).expect("ok none"),
            None
        );
    }
}
