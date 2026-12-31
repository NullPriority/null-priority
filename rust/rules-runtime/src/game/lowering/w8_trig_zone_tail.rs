//! W8_HOOKLIST:
//! // 1) src/game/lowering/mod.rs:
//! //    pub mod w8_trig_zone_tail;
//! // 2) src/game/events/subscriptions.rs (`enum SourceRoster`):
//! //    `SourceRoster::Graveyard` and `SourceRoster::Command` both already exist.
//! // 3) src/game/lowering/triggers.rs:
//! //    a) Inside `lower_trigger`, for `ability.event == "spell.cast"` with
//! //       `ability.active_zone` in `["graveyard", "command"]`:
//! //         if let Some(res) = super::w8_trig_zone_tail::lower_spell_cast_off_battlefield_hook(schema_version, ability) {
//! //             return res;
//! //         }
//! //    b) Inside `lower_trigger` / `lower_step_or_draw_subscription`, for
//! //       `ability.event == "step.begin"` with `ability.active_zone == "graveyard"`:
//! //         if let Some(res) = super::w8_trig_zone_tail::lower_step_begin_graveyard_hook(schema_version, ability) {
//! //             return res;
//! //         }
//! //    c) Replace `check_untap_on_spell_cast` (around line 2000-2022) with:
//! //         super::w8_trig_zone_tail::check_untap_on_spell_cast_hook(schema_version, ability)?;
//! // 4) src/game/lowering/targets.rs:
//! //    Inside `parse_target_group` (around line 2460), replace `parse_unique_group_labels(&value)` with:
//! //      let labels = super::w8_trig_zone_tail::normalize_different_from_groups_v6(version, &value)?;
//! // 5) src/game/lowering/instructions.rs:
//! //    Inside `require_event_zone_in` (around line 6910), consult:
//! //      super::w8_trig_zone_tail::check_battlefield_instruction_admission(schema_version, ab)
//! //    for `("damage.dealt.self", "battlefield")` (mill, put_card_from_hand, explore, offer_optional_effect)
//! //    and `("step.begin", "battlefield")` (mill, surveil, scry, lose_life_each_opponent, apply_if_public_condition).
//! // 6) src/game/lowering/w9_token_fragments.rs:
//! //    Inside `reject_token_granted_triggered` (around line 1490), delegate exact-envelope
//! //    validation to `super::w8_trig_zone_tail::validate_token_granted_triggered_envelope(value)`.
//!
//! Additive Wave 8I zero-compile lowering module for the trigger/zone tail cohorts
//! mined from `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//! - `spell.cast` `graveyard` (11 findings / 11 cards)
//! - `spell.cast` `command` (10 findings / 10 cards)
//! - `step.begin` `graveyard` (10 findings / 10 cards)
//! - `token granted_triggered` (44 findings / 43 cards; 10c `trigger:front:n1:granted:token:1` `creature.dies.self`)
//! - `untap-on-instant-or-sorcery` (13 findings / 13 cards)
//! - `damage.dealt.self` battlefield instruction (12 findings / 12 cards)
//! - `step.begin` battlefield instruction (10 findings / 10 cards)
//! - `different_from_groups` empty-array normalization (10 findings / 10 cards)
//!
//! Invariants:
//! - Strict `#[serde(deny_unknown_fields)]` on all typed spec and wire structs.
//! - `schema_version >= 6` required on all public lowering entrypoints.
//! - Exact-key validation on every JSON envelope parsed directly.
//! - Zero card-name dispatch, zero shortcuts, zero `todo!`/`unimplemented!`.
//! - Never parses natural-language `label` strings into executable effects.
//! - Per `w8_dedupe_audit.md`, primary trigger-zone ownership is strictly
//!   non-battlefield (`active_zone` in `["graveyard", "command"]`), avoiding
//!   collisions with live `w8_trig_dies_combat.rs`, `w8_trig_attacks.rs`,
//!   `w8_trig_step_begin.rs`, and `w8_trig_zone_target.rs`.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::context::{
    LoweringError, LoweringResult, exact_nonempty_str, exact_str, exact_u64, has_exact_keys,
};
use super::input::AbilityIR;
use crate::game::events::SourceRoster;

/// Minimum schema version required for all Wave 8I trigger/zone tail lowerings.
pub const MIN_SCHEMA_VERSION_W8I: u16 = 6;

const GRANTED_TRIGGERED_ENVELOPE_KEYS: &[&str] = &["kind", "value"];
const GRANTED_TRIGGERED_V1_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];
const UNTAP_EFFECT_KEYS: &[&str] = &["card", "op"];

const ALLOWED_TOKEN_GRANTED_EVENTS: &[&str] = &[
    "creature.attacks",
    "creature.blocks",
    "creature.dies.self",
    "damage.dealt.self",
    "land.enter",
    "life.gained",
    "spell.cast",
];

const ADMITTED_DAMAGE_DEALT_SELF_BF_OPS: &[&str] = &[
    "explore",
    "mill",
    "offer_optional_effect",
    "put_card_from_hand",
];

const ADMITTED_STEP_BEGIN_BF_OPS: &[&str] = &[
    "apply_if_public_condition",
    "lose_life_each_opponent",
    "mill",
    "scry",
    "surveil",
];

const ALLOWED_SPELL_CAST_GY_OPS: &[&str] = &[
    "offer_optional_effect",
    "offer_optional_mana_payment",
    "self_zone_move",
];

const ALLOWED_SPELL_CAST_CMD_OPS: &[&str] = &[
    "counter_stack_target",
    "create_token",
    "damage",
    "draw",
    "gain_control_set",
    "grant_keyword_until_end_of_turn",
    "offer_optional_effect",
];

const ALLOWED_STEP_BEGIN_GY_OPS: &[&str] = &[
    "damage_each_opponent",
    "graveyard_upkeep_die_roll_return",
    "offer_optional_effect",
    "offer_optional_mana_payment",
    "self_zone_move",
];

const ALLOWED_STEP_BEGIN_GY_STEPS: &[&str] = &[
    "beginning_combat",
    "end_step",
    "precombat_main",
    "upkeep",
];

// ---------------------------------------------------------------------------
// Schema & exact-key helpers
// ---------------------------------------------------------------------------

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SCHEMA_VERSION_W8I {
        return Err(LoweringError::native(format!(
            "{label} requires schema version {MIN_SCHEMA_VERSION_W8I}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn extract_effect_ops(ability: &AbilityIR, label: &str) -> LoweringResult<Vec<String>> {
    if ability.effects.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} requires at least one effect node"
        )));
    }
    let mut ops = Vec::with_capacity(ability.effects.len());
    for (idx, eff) in ability.effects.iter().enumerate() {
        let obj = eff.as_object().ok_or_else(|| {
            LoweringError::native(format!("{label}.effects[{idx}] must be a JSON object"))
        })?;
        let op = obj
            .get("op")
            .or_else(|| obj.get("kind"))
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "{label}.effects[{idx}] is missing required key \"op\""
                ))
            })?;
        let op_str = exact_nonempty_str(op, &format!("{label}.effects[{idx}].op"))?;
        ops.push(op_str.to_string());
    }
    Ok(ops)
}

// ---------------------------------------------------------------------------
// 1 & 2) `spell.cast` off-battlefield triggers (`graveyard` 11c, `command` 10c)
// ---------------------------------------------------------------------------

/// Zone roster required by an off-battlefield `spell.cast` trigger.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SpellCastActiveZone {
    Graveyard,
    Command,
}

impl SpellCastActiveZone {
    /// Returns the corresponding `SourceRoster` variant (`Graveyard` and
    /// `Command` both exist in `events/subscriptions.rs`).
    pub fn existing_source_roster(self) -> Option<SourceRoster> {
        match self {
            Self::Graveyard => Some(SourceRoster::Graveyard),
            Self::Command => Some(SourceRoster::Command),
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Graveyard => "graveyard",
            Self::Command => "command",
        }
    }
}

/// Typed specification for an off-battlefield `spell.cast` trigger.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellCastOffBattlefieldSpec {
    pub schema_version: u16,
    pub active_zone: SpellCastActiveZone,
    pub is_emblem_grant: bool,
    pub effect_ops: Vec<String>,
    pub has_event_condition: bool,
}

impl SpellCastOffBattlefieldSpec {
    pub fn missing_runtime_diagnostic(&self) -> String {
        match self.active_zone {
            SpellCastActiveZone::Graveyard => format!(
                "spell.cast graveyard trigger (ops={:?}, has_condition={}) needs SourceRoster::Graveyard dispatch in lowering/triggers.rs",
                self.effect_ops, self.has_event_condition
            ),
            SpellCastActiveZone::Command => format!(
                "spell.cast command trigger (emblem={}, ops={:?}, has_condition={}) needs SourceRoster::Command dispatch in lowering/triggers.rs",
                self.is_emblem_grant, self.effect_ops, self.has_event_condition
            ),
        }
    }
}

/// Parses and validates a `spell.cast` trigger whose `active_zone` is `graveyard` or `command`.
pub fn parse_spell_cast_off_battlefield_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<SpellCastOffBattlefieldSpec>> {
    if ability.event != "spell.cast" {
        return Ok(None);
    }
    let active_zone = match ability.active_zone.as_str() {
        "graveyard" => SpellCastActiveZone::Graveyard,
        "command" => SpellCastActiveZone::Command,
        _ => return Ok(None),
    };
    require_schema_v6(schema_version, "spell.cast off-battlefield trigger")?;

    let effect_ops = extract_effect_ops(ability, "spell.cast off-battlefield trigger")?;
    let allowed_ops = match active_zone {
        SpellCastActiveZone::Graveyard => ALLOWED_SPELL_CAST_GY_OPS,
        SpellCastActiveZone::Command => ALLOWED_SPELL_CAST_CMD_OPS,
    };
    for op in &effect_ops {
        if !allowed_ops.contains(&op.as_str()) {
            return Err(LoweringError::native(format!(
                "unsupported effect op {op:?} in spell.cast {} trigger",
                active_zone.as_str()
            )));
        }
    }

    let is_emblem_grant = active_zone == SpellCastActiveZone::Command
        && ability.ability_id.contains(":granted:emblem:");
    let has_event_condition = ability
        .event_condition
        .as_ref()
        .is_some_and(|v| !v.is_null());

    Ok(Some(SpellCastOffBattlefieldSpec {
        schema_version,
        active_zone,
        is_emblem_grant,
        effect_ops,
        has_event_condition,
    }))
}

/// Fail-closed hook for `lowering/triggers.rs` handling `spell.cast` in `graveyard` or `command`.
pub fn lower_spell_cast_off_battlefield_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> Option<LoweringResult<Option<crate::game::artifacts::AbilityKind>>> {
    if ability.event != "spell.cast"
        || !matches!(ability.active_zone.as_str(), "graveyard" | "command")
    {
        return None;
    }
    let res = parse_spell_cast_off_battlefield_spec(schema_version, ability).and_then(|opt| {
        let spec = opt.ok_or_else(|| {
            LoweringError::native("internal mismatch in spell.cast off-battlefield hook")
        })?;
        Err(LoweringError::native(spec.missing_runtime_diagnostic()))
    });
    Some(res)
}

// ---------------------------------------------------------------------------
// 3) `step.begin` `graveyard` triggers (10c)
// ---------------------------------------------------------------------------

/// Typed specification for a `step.begin` trigger active in `graveyard`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StepBeginGraveyardSpec {
    pub schema_version: u16,
    pub step_name: String,
    pub effect_ops: Vec<String>,
    pub has_intervening_condition: bool,
    pub requires_die_roll_return: bool,
}

impl StepBeginGraveyardSpec {
    pub fn missing_runtime_diagnostic(&self) -> String {
        if self.requires_die_roll_return {
            format!(
                "step.begin graveyard trigger (step={:?}, ops={:?}) needs SourceRoster::Graveyard dispatch plus graveyard_upkeep_die_roll_return lowering",
                self.step_name, self.effect_ops
            )
        } else {
            format!(
                "step.begin graveyard trigger (step={:?}, ops={:?}, intervening={}) needs SourceRoster::Graveyard dispatch in lowering/triggers.rs",
                self.step_name, self.effect_ops, self.has_intervening_condition
            )
        }
    }
}

fn extract_step_name(condition: &Value) -> Option<String> {
    match condition {
        Value::Object(map) => {
            if map.get("field").and_then(Value::as_str) == Some("step")
                && map.get("op").and_then(Value::as_str) == Some("eq")
            {
                if let Some(val) = map.get("value").and_then(Value::as_str) {
                    return Some(val.to_string());
                }
            }
            if let Some(items) = map.get("all").and_then(Value::as_array) {
                for item in items {
                    if let Some(found) = extract_step_name(item) {
                        return Some(found);
                    }
                }
            }
            None
        }
        _ => None,
    }
}

fn condition_has_public_state_clause(condition: &Value) -> bool {
    match condition {
        Value::Object(map) => {
            if map.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition") {
                return true;
            }
            if let Some(items) = map.get("all").and_then(Value::as_array) {
                return items.iter().any(condition_has_public_state_clause);
            }
            false
        }
        _ => false,
    }
}

/// Parses and validates a `step.begin` trigger whose `active_zone` is `graveyard`.
pub fn parse_step_begin_graveyard_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<StepBeginGraveyardSpec>> {
    if ability.event != "step.begin" || ability.active_zone != "graveyard" {
        return Ok(None);
    }
    require_schema_v6(schema_version, "step.begin graveyard trigger")?;

    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native(
            "step.begin graveyard trigger is missing an exact step=\"...\" condition",
        )
    })?;
    let raw_step = extract_step_name(cond).ok_or_else(|| {
        LoweringError::native(
            "step.begin graveyard trigger is missing an exact step=\"...\" condition",
        )
    })?;
    let step_name = if raw_step == "main" {
        "precombat_main".to_string()
    } else {
        raw_step
    };
    if !ALLOWED_STEP_BEGIN_GY_STEPS.contains(&step_name.as_str()) {
        return Err(LoweringError::native(format!(
            "unsupported step {step_name:?} in step.begin graveyard trigger"
        )));
    }

    let effect_ops = extract_effect_ops(ability, "step.begin graveyard trigger")?;
    for op in &effect_ops {
        if !ALLOWED_STEP_BEGIN_GY_OPS.contains(&op.as_str()) {
            return Err(LoweringError::native(format!(
                "unsupported effect op {op:?} in step.begin graveyard trigger"
            )));
        }
    }

    let requires_die_roll_return = effect_ops
        .iter()
        .any(|op| op == "graveyard_upkeep_die_roll_return");
    let has_intervening_condition = condition_has_public_state_clause(cond);

    Ok(Some(StepBeginGraveyardSpec {
        schema_version,
        step_name,
        effect_ops,
        has_intervening_condition,
        requires_die_roll_return,
    }))
}

/// Fail-closed hook for `lowering/triggers.rs` handling `step.begin` in `graveyard`.
pub fn lower_step_begin_graveyard_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> Option<LoweringResult<Option<crate::game::artifacts::AbilityKind>>> {
    if ability.event != "step.begin" || ability.active_zone != "graveyard" {
        return None;
    }
    let res = parse_step_begin_graveyard_spec(schema_version, ability).and_then(|opt| {
        let spec = opt.ok_or_else(|| {
            LoweringError::native("internal mismatch in step.begin graveyard hook")
        })?;
        Err(LoweringError::native(spec.missing_runtime_diagnostic()))
    });
    Some(res)
}

// ---------------------------------------------------------------------------
// 4) `token granted_triggered` envelope validator (44 findings / 43c)
// ---------------------------------------------------------------------------

/// Inner v1 payload of a `token granted_triggered` fragment.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenGrantedTriggeredV1 {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: u64,
    pub semantic_key: String,
}

/// Outer 2-key wrapper of a `token granted_triggered` fragment.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenGrantedTriggeredEnvelope {
    pub kind: String,
    pub value: TokenGrantedTriggeredV1,
}

impl TokenGrantedTriggeredEnvelope {
    pub fn missing_typed_effects_diagnostic(&self) -> String {
        format!(
            "token granted_triggered {:?} (event={:?}) lacks typed trigger effects/target_schema",
            self.value.ability_id, self.value.event
        )
    }
}

/// Strictly validates the exact `{"kind": "granted_triggered", "value": { ... }}`
/// envelope and inner 5-key v1 metadata payload without ever parsing `label`.
pub fn validate_token_granted_triggered_envelope(
    value: &Value,
) -> LoweringResult<TokenGrantedTriggeredEnvelope> {
    let outer = has_exact_keys(value, GRANTED_TRIGGERED_ENVELOPE_KEYS, "token granted_triggered")?;
    let kind = exact_str(&outer["kind"], "token granted_triggered.kind")?;
    if kind != "granted_triggered" {
        return Err(LoweringError::native(format!(
            "token granted_triggered.kind must be \"granted_triggered\" (got {kind:?})"
        )));
    }

    let inner = has_exact_keys(
        &outer["value"],
        GRANTED_TRIGGERED_V1_KEYS,
        "token granted_triggered.value",
    )?;
    let schema_version = exact_u64(
        &inner["schema_version"],
        "token granted_triggered.value.schema_version",
    )?;
    if schema_version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported token granted_triggered.value.schema_version {schema_version} (expected 1)"
        )));
    }

    let ability_id = exact_nonempty_str(
        &inner["ability_id"],
        "token granted_triggered.value.ability_id",
    )?;
    if !ability_id.contains(":granted:token:") {
        return Err(LoweringError::native(format!(
            "token granted_triggered.value.ability_id {ability_id:?} must contain \":granted:token:\""
        )));
    }

    let event = exact_nonempty_str(&inner["event"], "token granted_triggered.value.event")?;
    if !ALLOWED_TOKEN_GRANTED_EVENTS.contains(&event) {
        return Err(LoweringError::native(format!(
            "unsupported token granted_triggered event {event:?}"
        )));
    }

    let label = exact_nonempty_str(&inner["label"], "token granted_triggered.value.label")?;
    let semantic_key = exact_nonempty_str(
        &inner["semantic_key"],
        "token granted_triggered.value.semantic_key",
    )?;

    Ok(TokenGrantedTriggeredEnvelope {
        kind: kind.to_string(),
        value: TokenGrantedTriggeredV1 {
            ability_id: ability_id.to_string(),
            event: event.to_string(),
            label: label.to_string(),
            schema_version,
            semantic_key: semantic_key.to_string(),
        },
    })
}

// ---------------------------------------------------------------------------
// 5) `untap-on-instant-or-sorcery` spell-cast untap triggers (13c)
// ---------------------------------------------------------------------------

/// Target reference of a self-untap effect on a `spell.cast` trigger.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapTargetRef {
    SourceZoneObject,
    Source,
}

/// Typed specification for a battlefield `spell.cast` trigger whose sole effect
/// untaps its own source permanent.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellCastUntapSpec {
    pub schema_version: u16,
    pub target: UntapTargetRef,
    pub has_event_condition: bool,
}

impl SpellCastUntapSpec {
    pub fn missing_runtime_diagnostic(&self) -> &'static str {
        "untap-on-instant-or-sorcery trigger requires V6 spell-cast untap wire lowering"
    }
}

/// Parses a `spell.cast` battlefield trigger with a single strict `untap` effect.
pub fn parse_spell_cast_untap_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<SpellCastUntapSpec>> {
    if schema_version < MIN_SCHEMA_VERSION_W8I
        || ability.event != "spell.cast"
        || ability.active_zone != "battlefield"
        || ability.effects.len() != 1
    {
        return Ok(None);
    }
    let effect_obj = match ability.effects[0].as_object() {
        Some(map) => map,
        None => return Ok(None),
    };
    if effect_obj.get("op").and_then(Value::as_str) != Some("untap") {
        return Ok(None);
    }
    let _ = has_exact_keys(&ability.effects[0], UNTAP_EFFECT_KEYS, "spell.cast untap effect")?;
    let card_ref = exact_str(&effect_obj["card"], "spell.cast untap effect.card")?;
    let target = match card_ref {
        "$source.zone_object" => UntapTargetRef::SourceZoneObject,
        "$source" => UntapTargetRef::Source,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported card ref {other:?} in spell.cast untap effect"
            )));
        }
    };
    Ok(Some(SpellCastUntapSpec {
        schema_version,
        target,
        has_event_condition: ability
            .event_condition
            .as_ref()
            .is_some_and(|v| !v.is_null()),
    }))
}

/// Fail-closed hook replacing `check_untap_on_spell_cast` in `lowering/triggers.rs`.
pub fn check_untap_on_spell_cast_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<()> {
    if let Some(spec) = parse_spell_cast_untap_spec(schema_version, ability)? {
        return Err(LoweringError::native(spec.missing_runtime_diagnostic()));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// 6 & 7) Battlefield instruction admission: `damage.dealt.self` (12c) & `step.begin` (10c)
// ---------------------------------------------------------------------------

/// Classification result for Wave 8I battlefield instruction event/zone admission.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BattlefieldInstructionAdmission {
    pub event: String,
    pub active_zone: String,
    pub effect_ops: Vec<String>,
    pub admitted: bool,
}

/// Checks whether a battlefield instruction triggered by `damage.dealt.self` or
/// `step.begin` carries only admitted effect ops for that event/zone cohort.
pub fn check_battlefield_instruction_admission(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<BattlefieldInstructionAdmission>> {
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }
    let allowed_ops = match ability.event.as_str() {
        "damage.dealt.self" => ADMITTED_DAMAGE_DEALT_SELF_BF_OPS,
        "step.begin" => ADMITTED_STEP_BEGIN_BF_OPS,
        _ => return Ok(None),
    };
    require_schema_v6(schema_version, "battlefield instruction admission")?;
    let effect_ops = extract_effect_ops(ability, "battlefield instruction")?;
    let admitted = effect_ops
        .iter()
        .all(|op| allowed_ops.contains(&op.as_str()));

    Ok(Some(BattlefieldInstructionAdmission {
        event: ability.event.clone(),
        active_zone: ability.active_zone.clone(),
        effect_ops,
        admitted,
    }))
}

// ---------------------------------------------------------------------------
// 8) `different_from_groups` empty-array normalization (10c)
// ---------------------------------------------------------------------------

/// Validates `target_group.different_from_groups` for schema version 6+.
///
/// Unlike legacy `parse_unique_group_labels`, an empty JSON array `[]` is
/// normalized to `Ok(Vec::new())` (no cross-group distinctness constraint),
/// matching all 10 corpus cards (`Goblin Barrage`, `Urborg Repossession`, etc.).
/// Non-arrays, non-strings, empty/whitespace-padded ids, and duplicates remain
/// strictly rejected.
pub fn normalize_different_from_groups_v6(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Vec<String>> {
    require_schema_v6(schema_version, "different_from_groups")?;
    let message = "different_from_groups must be a list of unique non-empty group ids";
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native(message))?;
    if items.is_empty() {
        return Ok(Vec::new());
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, "target_group.different_from_groups[]")?;
        if s.is_empty() || s.trim() != s || out.iter().any(|existing: &String| existing == s) {
            return Err(LoweringError::native(message));
        }
        out.push(s.to_string());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Unit tests (5 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn test_ability(
        ability_id: &str,
        event: &str,
        active_zone: &str,
        condition: Option<Value>,
        effects: Vec<Value>,
    ) -> AbilityIR {
        AbilityIR {
            ability_id: ability_id.to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition: condition,
            effects,
            ..Default::default()
        }
    }

    #[test]
    fn spell_cast_off_battlefield_distinguishes_graveyard_and_command() {
        let gy = test_ability(
            "trigger:front:n2",
            "spell.cast",
            "graveyard",
            Some(json!({"all": [{"field": "controller", "op": "eq", "value": "$source.owner"}]})),
            vec![json!({"op": "offer_optional_effect"})],
        );
        let gy_spec = parse_spell_cast_off_battlefield_spec(6, &gy).unwrap().unwrap();
        assert_eq!(gy_spec.active_zone, SpellCastActiveZone::Graveyard);
        assert_eq!(gy_spec.active_zone.existing_source_roster(), Some(SourceRoster::Graveyard));
        assert!(!gy_spec.is_emblem_grant);

        let cmd = test_ability(
            "trigger:front:n4:granted:emblem:1",
            "spell.cast",
            "command",
            Some(json!({"field": "controller", "op": "eq", "value": "$source.controller"})),
            vec![json!({"op": "damage", "amount": 5, "target": "$target.0"})],
        );
        let cmd_spec = parse_spell_cast_off_battlefield_spec(6, &cmd).unwrap().unwrap();
        assert_eq!(cmd_spec.active_zone, SpellCastActiveZone::Command);
        assert_eq!(cmd_spec.active_zone.existing_source_roster(), Some(SourceRoster::Command));
        assert!(cmd_spec.is_emblem_grant);

        // Schema v5 rejected
        assert!(parse_spell_cast_off_battlefield_spec(5, &gy).is_err());
    }

    #[test]
    fn step_begin_graveyard_normalizes_main_and_detects_die_roll_return() {
        let ab = test_ability(
            "trigger:front:n4",
            "step.begin",
            "graveyard",
            Some(json!({"all": [{"field": "player", "op": "eq", "value": "$source.owner"}, {"field": "step", "op": "eq", "value": "main"}]})),
            vec![json!({"op": "offer_optional_mana_payment"})],
        );
        let spec = parse_step_begin_graveyard_spec(6, &ab).unwrap().unwrap();
        assert_eq!(spec.step_name, "precombat_main");
        assert!(!spec.requires_die_roll_return);

        let die_roll = test_ability(
            "trigger:front:n2",
            "step.begin",
            "graveyard",
            Some(json!({"all": [
                {"all": [{"field": "player", "op": "eq", "value": "$source.owner"}, {"field": "step", "op": "eq", "value": "upkeep"}]},
                {"field": "fixed_public_state_condition", "op": "truthy"}
            ]})),
            vec![json!({"op": "graveyard_upkeep_die_roll_return", "tapped": false})],
        );
        let die_spec = parse_step_begin_graveyard_spec(6, &die_roll).unwrap().unwrap();
        assert_eq!(die_spec.step_name, "upkeep");
        assert!(die_spec.has_intervening_condition);
        assert!(die_spec.requires_die_roll_return);
    }

    #[test]
    fn token_granted_triggered_enforces_exact_keys_and_schema_v1() {
        let valid = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 1,
                "semantic_key": "02be0b99:trigger:front:n1:granted:token:1"
            }
        });
        let env = validate_token_granted_triggered_envelope(&valid).unwrap();
        assert_eq!(env.value.event, "creature.dies.self");
        assert!(env.missing_typed_effects_diagnostic().contains("lacks typed trigger effects"));

        // Extra key rejected
        let extra_key = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 1,
                "semantic_key": "02be0b99:trigger:front:n1:granted:token:1",
                "unexpected": true
            }
        });
        assert!(validate_token_granted_triggered_envelope(&extra_key).is_err());

        // Unsupported schema_version rejected
        let bad_sv = json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted:token:1",
                "event": "creature.dies.self",
                "label": "When this token dies, you gain 1 life.",
                "schema_version": 2,
                "semantic_key": "02be0b99:trigger:front:n1:granted:token:1"
            }
        });
        assert!(validate_token_granted_triggered_envelope(&bad_sv).is_err());
    }

    #[test]
    fn spell_cast_untap_and_battlefield_instruction_admission() {
        let untap = test_ability(
            "trigger:front:n3",
            "spell.cast",
            "battlefield",
            Some(json!({"all": [{"field": "controller", "op": "eq", "value": "$source.controller"}]})),
            vec![json!({"op": "untap", "card": "$source.zone_object"})],
        );
        let untap_spec = parse_spell_cast_untap_spec(6, &untap).unwrap().unwrap();
        assert_eq!(untap_spec.target, UntapTargetRef::SourceZoneObject);
        assert!(check_untap_on_spell_cast_hook(6, &untap).is_err());

        let dmg_bf = test_ability(
            "trigger:front:n1",
            "damage.dealt.self",
            "battlefield",
            None,
            vec![json!({"op": "mill", "count": 1})],
        );
        let adm = check_battlefield_instruction_admission(6, &dmg_bf).unwrap().unwrap();
        assert!(adm.admitted);

        let step_bf = test_ability(
            "trigger:front:n2",
            "step.begin",
            "battlefield",
            None,
            vec![json!({"op": "lose_life_each_opponent"}), json!({"op": "scry"})],
        );
        let adm2 = check_battlefield_instruction_admission(6, &step_bf).unwrap().unwrap();
        assert!(adm2.admitted);
    }

    #[test]
    fn different_from_groups_allows_empty_and_rejects_invalid() {
        assert_eq!(normalize_different_from_groups_v6(6, &json!([])).unwrap(), Vec::<String>::new());
        assert_eq!(
            normalize_different_from_groups_v6(6, &json!(["target_0", "target_1"])).unwrap(),
            vec!["target_0".to_string(), "target_1".to_string()]
        );
        assert!(normalize_different_from_groups_v6(5, &json!([])).is_err());
        assert!(normalize_different_from_groups_v6(6, &json!(["target_0", "target_0"])).is_err());
        assert!(normalize_different_from_groups_v6(6, &json!([" target_0"])).is_err());
        assert!(normalize_different_from_groups_v6(6, &json!("target_0")).is_err());
    }
}
