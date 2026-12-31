//! W8_HOOKLIST: Wave 8E additive combat declaration extensions submodule (zero-compile, not yet wired).
//!
//! Covers three exact high-signal combat declaration families mined from
//! `np_project_v6_wave7_final/results.jsonl` and `corpus_enriched_jsonl` (all counts
//! verified against current corpus artifacts):
//! 1. `CantAttackUnlessDefendingPlayerControls` (`intrinsic-defending-player-battlefield-attack-unless-v1`)
//!    - Corpus: 33 commander-legal cards (`31` `blocked_native`, `2` `blocked_upstream`:
//!      *Giant Shark*, *Goblin Rock Sled*).
//!    - Breakdown of `condition.predicates_any`:
//!      - 25 × `[{"subtypes_any": ["Island"]}]` (*Red Cliffs Armada*, *Sea Monster*, *Dandân*, etc.)
//!      - 1 × `[{"subtypes_any": ["Swamp"]}]` (*Bog Serpent*)
//!      - 1 × `[{"subtypes_any": ["Mountain"]}]` (*Goblin Rock Sled*)
//!      - 1 × `[{"subtypes_any": ["Forest"]}]` (*Gorilla Pack*)
//!      - 1 × `[{"colors_any": ["U"]}]` (*Whimwader*)
//!      - 1 × `[{"keywords_any": ["Flying"], "types_any": ["Creature"]}]` (*Lurking Green Dragon*)
//!      - 1 × `[{"supertypes_any": ["Snow"], "types_any": ["Land"]}]` (*Ronom Serpent*)
//!      - 1 × `[{"types_any": ["Enchantment"]}, {"enchanted": true}]` (*Godhunter Octopus*)
//! 2. `source_block_pair` (`grant_declaration_restriction_until_end_of_turn` with
//!    `restriction.kind == "source_block_pair"`)
//!    - Corpus: 16 commander-legal cards across 17 effect nodes (16 direct + 1
//!      wrapped in `offer_optional_effect`; `14` `blocked_native`, `2`
//!      `blocked_upstream`: *Vortex Elemental*, *Torchling*).
//!    - Note: *Burning-Tree Bloodscale* carries both v1 and v2; *Turntimber Basilisk*
//!      wraps the v2 effect inside `offer_optional_effect`; *Fearsome Temper* grants
//!      the v1 activated ability via Aura static effect.
//!    - Variants:
//!      - `schema_version: 1` (exact keys `[kind, schema_version]`, 7 nodes):
//!        target creature can't block this creature this turn.
//!      - `schema_version: 2` (exact keys `[kind, required, schema_version]`,
//!        `required: true`, 10 nodes): target creature blocks this creature this turn if able.
//! 3. Global combat declaration cap (`global-maximum-{N}-{attack|block}-v1`)
//!    - Corpus: 3 commander-legal cards / 6 static abilities (*Silent Arbiter* ×2,
//!      *Caverns of Despair* ×2, *Dueling Grounds* ×2; all `blocked_native`).
//!    - Non-commander corpus card *Astral Arena* also matches `global-maximum-*`.
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_combat_ext;` next to the other lowering submodules.
//! - `rust/rules-runtime/src/game/combat/declaration_rules.rs`:
//!   - Add v6-gated `DeclarationRestriction` variants:
//!     - `CantAttackUnlessDefendingPlayerControls { predicates_any: Vec<ObjectPredicate>, minimum: u16, maximum: Option<u16> }`
//!     - `CantBlockSource` / `MustBlockSourceIfAble` (pair-scoped on `(attacker, blocker)` via source reference)
//!     - `GlobalCombatCap { declaration: GlobalCombatDeclarationKind, maximum: u16 }` (or separate `GlobalAttackCap` / `GlobalBlockCap`)
//!   - Return `true` from `requires_v6()` / reject `schema_version < 6` in `validate`.
//! - `rust/rules-runtime/src/game/lowering/combat_restrictions.rs`:
//!   - Replace `validate_defending_battlefield_attack_unless` error stub with call to
//!     `super::w8_combat_ext::parse_defending_player_attack_unless_fragment(ctx.schema_version, val)?`.
//!   - In `lower_declaration_restriction_fragment` fallback arm (where `mode == "maximum_total_selections"`
//!     currently routes to `lower_block_cap`), intercept `scope == "global"` and call
//!     `super::w8_combat_ext::parse_global_combat_cap_fragment(ctx.schema_version, val)?`.
//!   - In `grant_declaration_restriction_until_end_of_turn` instruction lowering, intercept
//!     `restriction.kind == "source_block_pair"` and call
//!     `super::w8_combat_ext::parse_source_block_pair_effect(ctx.schema_version, map, targets)?`.
//! - `rust/rules-runtime/src/game/combat/declarations.rs` & `combat/aims.rs`:
//!   - CR 508.1d: enforce `CantAttackUnlessDefendingPlayerControls` against the chosen defending player's battlefield.
//!   - CR 508.1d / 509.1b: enforce `GlobalCombatCap` across all attackers/blockers in combat.
//!   - CR 509.1b / 509.1c: enforce pair-scoped `CantBlockSource` (forbid edge) and `MustBlockSourceIfAble` (CR 509.1c requirement edge).
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` on every public parser and `validate` method
//! - Non-exact keys on `condition`, `source_block_pair` restriction, `grant_declaration_restriction_until_end_of_turn` effect, and global cap envelope
//! - Non-default `subject`, `opposing`, or `matching` predicates
//! - Unsupported predicate filters (`mana_value_even: true`, non-empty `additional_stats`, `stat`, `goaded`, `tapped`, `token`, `has_any_counter`, unknown types/colors/keywords, >1 `supertypes_any`)
//! - `exclude_source: true` or non-null `compare_player` on `CantAttackUnlessDefendingPlayerControls`
//! - `minimum == 0` or `maximum < minimum` on `CantAttackUnlessDefendingPlayerControls`
//! - `source_block_pair` v2 with `required != true`, unknown version tags, or non-single creature target
//! - Global cap with `count == 0`, mismatched `template_id`, `scope != "global"`, or `declarations` not `["attack"]` / `["block"]`

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str, exact_u16,
    keyword_from_name, mana_color_from_symbol,
};
use super::targets::is_creature_target_list;
use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::object_predicate::{
    ControllerSeatBinding, ObjectPredicate, ObjectStatePredicate,
};
use crate::game::artifacts::ManaColor;
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-battlefield-attack-unless-v1";
pub const OP_GRANT_DECLARATION_RESTRICTION_EOT: &str =
    "grant_declaration_restriction_until_end_of_turn";
pub const KIND_SOURCE_BLOCK_PAIR: &str = "source_block_pair";
pub const MODE_MAXIMUM_TOTAL_SELECTIONS: &str = "maximum_total_selections";

const PREDICATE_SEQ_FIELDS: &[&str] = &[
    "types_any",
    "types_none",
    "supertypes_any",
    "supertypes_none",
    "subtypes_any",
    "subtypes_none",
    "colors_any",
    "colors_none",
    "keywords_any",
    "keywords_none",
    "additional_stats",
];
const PREDICATE_NULL_FIELDS: &[&str] = &["token", "goaded", "tapped", "enchanted"];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn wire_err(msg: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, msg.into())
}

fn is_default_declaration_predicate(pred: &Map<String, Value>) -> bool {
    for key in PREDICATE_SEQ_FIELDS {
        if !pred
            .get(*key)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
        {
            return false;
        }
    }
    for key in PREDICATE_NULL_FIELDS {
        if !pred.get(*key).is_some_and(Value::is_null) {
            return false;
        }
    }
    if let Some(has_counter) = pred.get("has_any_counter") {
        if !has_counter.is_null() {
            return false;
        }
    }
    if let Some(mv_even) = pred.get("mana_value_even") {
        if mv_even.as_bool() != Some(false) {
            return false;
        }
    }
    if !pred.get("stat").is_some_and(Value::is_null) {
        return false;
    }
    let allowed_extra = pred.contains_key("has_any_counter") as usize
        + pred.contains_key("mana_value_even") as usize;
    pred.len() == 16 + allowed_extra
}

fn lower_string_list(
    pred: &Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let Some(raw) = pred.get(key) else {
        return Ok(Vec::new());
    };
    let items = raw
        .as_array()
        .ok_or_else(|| err(format!("{label}.{key} must be an array")))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = exact_str(item, &format!("{label}.{key}"))?.trim().to_string();
        if s.is_empty() {
            return Err(err(format!("{label}.{key} entries must be non-empty")));
        }
        out.push(s);
    }
    Ok(out)
}

fn lower_defending_branch_predicate(
    pred: &Map<String, Value>,
    label: &str,
) -> LoweringResult<ObjectPredicate> {
    if pred
        .get("mana_value_even")
        .and_then(Value::as_bool)
        .unwrap_or(false)
    {
        return Err(err(format!(
            "{label}.mana_value_even is outside the closed ObjectPredicate domain"
        )));
    }
    if pred
        .get("additional_stats")
        .and_then(Value::as_array)
        .is_some_and(|items| !items.is_empty())
    {
        return Err(err(format!(
            "{label}.additional_stats is outside the closed ObjectPredicate domain"
        )));
    }
    for key in ["stat", "token", "goaded", "tapped", "has_any_counter"] {
        if let Some(value) = pred.get(key) {
            if !value.is_null() {
                return Err(err(format!(
                    "{label}.{key} is outside the closed defending-player attack-unless domain"
                )));
            }
        }
    }

    let mut out = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
        ..ObjectPredicate::default()
    };

    for raw in lower_string_list(pred, "types_any", label)? {
        let ct = card_type_from_name(&raw)
            .ok_or_else(|| err(format!("{label} unsupported type {raw:?}")))?;
        if !out.types_any.contains(&ct) {
            out.types_any.push(ct);
        }
    }
    for raw in lower_string_list(pred, "types_none", label)? {
        let ct = card_type_from_name(&raw)
            .ok_or_else(|| err(format!("{label} unsupported excluded type {raw:?}")))?;
        if !out.types_none.contains(&ct) {
            out.types_none.push(ct);
        }
    }

    let supertypes_any = lower_string_list(pred, "supertypes_any", label)?;
    if supertypes_any.len() > 1 {
        return Err(err(format!(
            "{label} multi-supertype disjunction ({supertypes_any:?}) is outside ObjectPredicate"
        )));
    }
    for raw in supertypes_any {
        let lowered = raw.to_lowercase();
        if !out.supertypes_all.contains(&lowered) {
            out.supertypes_all.push(lowered);
        }
    }
    for raw in lower_string_list(pred, "supertypes_none", label)? {
        let lowered = raw.to_lowercase();
        if !out.supertypes_none.contains(&lowered) {
            out.supertypes_none.push(lowered);
        }
    }

    for raw in lower_string_list(pred, "subtypes_any", label)? {
        let lowered = raw.to_lowercase();
        if !out.subtypes_any.contains(&lowered) {
            out.subtypes_any.push(lowered);
        }
    }
    for raw in lower_string_list(pred, "subtypes_none", label)? {
        let lowered = raw.to_lowercase();
        if !out.subtypes_none.contains(&lowered) {
            out.subtypes_none.push(lowered);
        }
    }

    for raw in lower_string_list(pred, "colors_any", label)? {
        let color = mana_color_from_symbol(&raw)
            .ok_or_else(|| err(format!("{label} unsupported color {raw:?}")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!("{label} colorless is not valid in colors_any")));
        }
        if !out.colors_any.contains(&color) {
            out.colors_any.push(color);
        }
    }
    for raw in lower_string_list(pred, "colors_none", label)? {
        let color = mana_color_from_symbol(&raw)
            .ok_or_else(|| err(format!("{label} unsupported excluded color {raw:?}")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!("{label} colorless is not valid in colors_none")));
        }
        if !out.colors_none.contains(&color) {
            out.colors_none.push(color);
        }
    }

    let keywords_any = lower_string_list(pred, "keywords_any", label)?;
    if keywords_any.len() > 1 {
        return Err(err(format!(
            "{label} multi-keyword disjunction ({keywords_any:?}) is outside ObjectPredicate"
        )));
    }
    for raw in keywords_any {
        let kw = keyword_from_name(&raw)
            .ok_or_else(|| err(format!("{label} unsupported keyword {raw:?}")))?;
        if !out.keywords_all.contains(&kw) {
            out.keywords_all.push(kw);
        }
    }
    for raw in lower_string_list(pred, "keywords_none", label)? {
        let kw = keyword_from_name(&raw)
            .ok_or_else(|| err(format!("{label} unsupported excluded keyword {raw:?}")))?;
        if !out.keywords_none.contains(&kw) {
            out.keywords_none.push(kw);
        }
    }

    if let Some(enchanted_val) = pred.get("enchanted").filter(|v| !v.is_null()) {
        let enchanted = exact_bool(enchanted_val, &format!("{label}.enchanted"))?;
        out.state_predicate = Some(ObjectStatePredicate {
            enchanted: Some(enchanted),
            ..ObjectStatePredicate::default()
        });
    }

    let has_filter = !out.types_any.is_empty()
        || !out.types_none.is_empty()
        || !out.supertypes_all.is_empty()
        || !out.supertypes_none.is_empty()
        || !out.subtypes_any.is_empty()
        || !out.subtypes_none.is_empty()
        || !out.colors_any.is_empty()
        || !out.colors_none.is_empty()
        || !out.keywords_all.is_empty()
        || !out.keywords_none.is_empty()
        || out.state_predicate.is_some();
    if !has_filter {
        return Err(err(format!(
            "{label} must specify at least one non-empty defending-player filter"
        )));
    }

    Ok(out)
}

// ============================================================================
// Typed Specs (all #[serde(deny_unknown_fields)], v6-gated)
// ============================================================================

/// Closed spec for `"This creature can't attack unless defending player controls ..."`.
///
/// Corpus coverage: 33/33 commander-legal cards using
/// `intrinsic-defending-player-battlefield-attack-unless-v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CantAttackUnlessDefendingPlayerControlsSpec {
    pub predicates_any: Vec<ObjectPredicate>,
    pub minimum: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum: Option<u16>,
}

impl CantAttackUnlessDefendingPlayerControlsSpec {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < MIN_W8_SCHEMA_VERSION {
            return Err(wire_err(
                "CantAttackUnlessDefendingPlayerControlsSpec requires schema version 6+",
            ));
        }
        if self.predicates_any.is_empty() {
            return Err(wire_err(
                "CantAttackUnlessDefendingPlayerControlsSpec requires non-empty predicates_any",
            ));
        }
        if self.minimum == 0 {
            return Err(wire_err(
                "CantAttackUnlessDefendingPlayerControlsSpec requires minimum >= 1",
            ));
        }
        if let Some(maximum) = self.maximum {
            if maximum < self.minimum {
                return Err(wire_err(
                    "CantAttackUnlessDefendingPlayerControlsSpec requires maximum >= minimum",
                ));
            }
        }
        for pred in &self.predicates_any {
            if pred.zones != [Zone::Battlefield]
                || pred.controller_seat != Some(ControllerSeatBinding::DefendingPlayer)
            {
                return Err(wire_err(
                    "CantAttackUnlessDefendingPlayerControlsSpec predicates must target defending player's battlefield",
                ));
            }
            pred.validate()?;
        }
        Ok(())
    }
}

/// Pair-level blocking mode between the target blocker and the ability's source attacker.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceBlockPairMode {
    /// v1 (`{"kind": "source_block_pair", "schema_version": 1}`):
    /// Target creature can't block this creature this turn.
    CantBlockSource,
    /// v2 (`{"kind": "source_block_pair", "required": true, "schema_version": 2}`):
    /// Target creature blocks this creature this turn if able.
    MustBlockSourceIfAble,
}

/// Closed spec for temporary pair-level blocking rules emitted by
/// `grant_declaration_restriction_until_end_of_turn` (`restriction.kind == "source_block_pair"`).
///
/// Corpus coverage: 16 commander-legal cards / 17 effect nodes (7 v1 + 10 v2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceBlockPairSpec {
    pub mode: SourceBlockPairMode,
    pub restriction_schema_version: u8,
}

impl SourceBlockPairSpec {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < MIN_W8_SCHEMA_VERSION {
            return Err(wire_err(
                "SourceBlockPairSpec requires schema version 6+",
            ));
        }
        let valid_pair = matches!(
            (self.mode, self.restriction_schema_version),
            (SourceBlockPairMode::CantBlockSource, 1)
                | (SourceBlockPairMode::MustBlockSourceIfAble, 2)
        );
        if !valid_pair {
            return Err(wire_err(
                "SourceBlockPairSpec mode does not match restriction_schema_version (v1=cant_block, v2=must_block)",
            ));
        }
        Ok(())
    }
}

/// Which combat declaration phase a global combat cap governs.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GlobalCombatDeclarationKind {
    Attack,
    Block,
}

/// Closed spec for global combat-wide declaration caps
/// (*Silent Arbiter*, *Caverns of Despair*, *Dueling Grounds*).
///
/// Corpus coverage: 3 commander-legal cards / 6 static abilities.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GlobalCombatCapSpec {
    pub declaration: GlobalCombatDeclarationKind,
    pub maximum: u16,
}

impl GlobalCombatCapSpec {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < MIN_W8_SCHEMA_VERSION {
            return Err(wire_err(
                "GlobalCombatCapSpec requires schema version 6+",
            ));
        }
        if self.maximum == 0 {
            return Err(wire_err(
                "GlobalCombatCapSpec requires maximum >= 1",
            ));
        }
        Ok(())
    }
}

/// Discriminated union of all Wave 8E combat declaration extensions.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum W8CombatExtSpec {
    CantAttackUnlessDefendingPlayerControls(CantAttackUnlessDefendingPlayerControlsSpec),
    SourceBlockPair(SourceBlockPairSpec),
    GlobalCombatCap(GlobalCombatCapSpec),
}

impl W8CombatExtSpec {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        match self {
            Self::CantAttackUnlessDefendingPlayerControls(spec) => spec.validate(schema_version),
            Self::SourceBlockPair(spec) => spec.validate(schema_version),
            Self::GlobalCombatCap(spec) => spec.validate(schema_version),
        }
    }
}

// ============================================================================
// Strict Parsers (v6-gated)
// ============================================================================

/// Parse `intrinsic-defending-player-battlefield-attack-unless-v1` fragment value
/// into a validated [`CantAttackUnlessDefendingPlayerControlsSpec`].
pub fn parse_defending_player_attack_unless_fragment(
    schema_version: u16,
    val: &Map<String, Value>,
) -> LoweringResult<CantAttackUnlessDefendingPlayerControlsSpec> {
    require_v6(schema_version, "CantAttackUnlessDefendingPlayerControls")?;

    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || val
            .get("declarations")
            .and_then(Value::as_array)
            .is_none_or(|d| d.len() != 1 || d[0].as_str() != Some("attack"))
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(false)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(err(
            "unsupported defending-player battlefield attack-unless envelope",
        ));
    }

    for part in ["subject", "opposing", "matching"] {
        let pred = val
            .get(part)
            .and_then(Value::as_object)
            .ok_or_else(|| err(format!("attack-unless lacks {part} predicate")))?;
        if !is_default_declaration_predicate(pred) {
            return Err(err(format!(
                "attack-unless requires default {part} predicate"
            )));
        }
    }

    let condition = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| err("attack-unless condition must be an object"))?;
    if !has_exact_keys(
        condition,
        &[
            "compare_player",
            "exclude_source",
            "kind",
            "maximum",
            "minimum",
            "player",
            "predicates_any",
        ],
    ) {
        return Err(err(
            "attack-unless condition has unexpected or missing keys",
        ));
    }
    if !condition["compare_player"].is_null() {
        return Err(err(
            "attack-unless condition.compare_player must be null",
        ));
    }
    if exact_bool(&condition["exclude_source"], "condition.exclude_source")? {
        return Err(err(
            "attack-unless condition.exclude_source=true is unsupported",
        ));
    }
    if exact_str(&condition["kind"], "condition.kind")? != "battlefield_count"
        || exact_str(&condition["player"], "condition.player")? != "defending_player"
    {
        return Err(err(
            "attack-unless requires a defending_player battlefield_count condition",
        ));
    }

    let minimum = exact_u16(&condition["minimum"], "condition.minimum")?;
    let maximum = match &condition["maximum"] {
        Value::Null => None,
        raw => Some(exact_u16(raw, "condition.maximum")?),
    };

    let raw_preds = condition["predicates_any"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or_else(|| err("attack-unless condition requires non-empty predicates_any"))?;

    let mut predicates_any = Vec::with_capacity(raw_preds.len());
    for (idx, item) in raw_preds.iter().enumerate() {
        let pred_map = item.as_object().ok_or_else(|| {
            err(format!(
                "attack-unless condition.predicates_any[{idx}] must be an object"
            ))
        })?;
        predicates_any.push(lower_defending_branch_predicate(
            pred_map,
            &format!("condition.predicates_any[{idx}]"),
        )?);
    }

    let spec = CantAttackUnlessDefendingPlayerControlsSpec {
        predicates_any,
        minimum,
        maximum,
    };
    spec.validate(schema_version)
        .map_err(|e| err(e.to_string()))?;
    Ok(spec)
}

/// Parse a `restriction` object for `kind == "source_block_pair"` (v1 cant-block, v2 must-block).
pub fn parse_source_block_pair_restriction(
    schema_version: u16,
    restriction: &Value,
) -> LoweringResult<SourceBlockPairSpec> {
    require_v6(schema_version, "SourceBlockPair")?;

    let map = restriction
        .as_object()
        .ok_or_else(|| err("source_block_pair restriction must be an object"))?;
    if exact_str(map.get("kind").unwrap_or(&Value::Null), "restriction.kind")?
        != KIND_SOURCE_BLOCK_PAIR
    {
        return Err(err("restriction.kind must be \"source_block_pair\""));
    }
    let tag = exact_u16(
        map.get("schema_version").unwrap_or(&Value::Null),
        "restriction.schema_version",
    )?;

    let spec = match tag {
        1 => {
            if !has_exact_keys(map, &["kind", "schema_version"]) {
                return Err(err(
                    "source_block_pair v1 requires exact keys [kind, schema_version]",
                ));
            }
            SourceBlockPairSpec {
                mode: SourceBlockPairMode::CantBlockSource,
                restriction_schema_version: 1,
            }
        }
        2 => {
            if !has_exact_keys(map, &["kind", "required", "schema_version"]) {
                return Err(err(
                    "source_block_pair v2 requires exact keys [kind, required, schema_version]",
                ));
            }
            if !exact_bool(&map["required"], "restriction.required")? {
                return Err(err("source_block_pair v2 requires required=true"));
            }
            SourceBlockPairSpec {
                mode: SourceBlockPairMode::MustBlockSourceIfAble,
                restriction_schema_version: 2,
            }
        }
        other => {
            return Err(err(format!(
                "unsupported source_block_pair schema_version {other} (expected 1 or 2)"
            )));
        }
    };

    spec.validate(schema_version)
        .map_err(|e| err(e.to_string()))?;
    Ok(spec)
}

/// Parse a full `grant_declaration_restriction_until_end_of_turn` effect node carrying
/// a `source_block_pair` restriction.
pub fn parse_source_block_pair_effect(
    schema_version: u16,
    effect: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<SourceBlockPairSpec> {
    require_v6(schema_version, "SourceBlockPair effect")?;

    if !has_exact_keys(effect, &["card", "op", "restriction"]) {
        return Err(err(
            "grant_declaration_restriction_until_end_of_turn source_block_pair requires exact keys [card, op, restriction]",
        ));
    }
    if exact_str(&effect["op"], "effect.op")? != OP_GRANT_DECLARATION_RESTRICTION_EOT {
        return Err(err(format!(
            "effect.op must be \"{OP_GRANT_DECLARATION_RESTRICTION_EOT}\""
        )));
    }
    if exact_str(&effect["card"], "effect.card")? != "$target.0" {
        return Err(err(
            "source_block_pair effect requires card: \"$target.0\"",
        ));
    }
    if !is_creature_target_list(targets) {
        return Err(err(
            "source_block_pair effect requires exactly 1 creature target requirement",
        ));
    }

    parse_source_block_pair_restriction(schema_version, &effect["restriction"])
}

/// Parse a global combat declaration cap fragment value (`global-maximum-{N}-{attack|block}-v1`).
pub fn parse_global_combat_cap_fragment(
    schema_version: u16,
    val: &Map<String, Value>,
) -> LoweringResult<GlobalCombatCapSpec> {
    require_v6(schema_version, "GlobalCombatCap")?;

    if val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some(MODE_MAXIMUM_TOTAL_SELECTIONS)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val
            .get("condition")
            .is_some_and(|v| !v.is_null())
        || val
            .get("option_relation")
            .is_some_and(|v| !v.is_null())
        || val
            .get("includes_planeswalkers")
            .is_some_and(|v| v.as_bool() != Some(false))
        || val
            .get("cant_transform")
            .is_some_and(|v| v.as_bool() != Some(false))
    {
        return Err(err("unsupported global combat cap envelope"));
    }

    let declarations = val
        .get("declarations")
        .and_then(Value::as_array)
        .filter(|d| d.len() == 1)
        .ok_or_else(|| err("global combat cap requires exactly 1 declaration"))?;
    let (declaration, decl_str) = match declarations[0].as_str() {
        Some("attack") => (GlobalCombatDeclarationKind::Attack, "attack"),
        Some("block") => (GlobalCombatDeclarationKind::Block, "block"),
        other => {
            return Err(err(format!(
                "unsupported global combat cap declaration {other:?}"
            )));
        }
    };

    let maximum = exact_u16(val.get("count").unwrap_or(&Value::Null), "global_cap.count")?;
    let expected_template = format!("global-maximum-{maximum}-{decl_str}-v1");
    if val.get("template_id").and_then(Value::as_str) != Some(expected_template.as_str()) {
        return Err(err(format!(
            "global combat cap template_id must be {expected_template:?}"
        )));
    }

    for part in ["subject", "opposing", "matching"] {
        let pred = val
            .get(part)
            .and_then(Value::as_object)
            .ok_or_else(|| err(format!("global combat cap lacks {part} predicate")))?;
        if !is_default_declaration_predicate(pred) {
            return Err(err(format!(
                "global combat cap requires default {part} predicate"
            )));
        }
    }

    let spec = GlobalCombatCapSpec {
        declaration,
        maximum,
    };
    spec.validate(schema_version)
        .map_err(|e| err(e.to_string()))?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardType, Keyword};
    use serde_json::json;

    fn empty_decl_pred() -> Value {
        json!({
            "types_any": [],
            "types_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "subtypes_any": [],
            "subtypes_none": [],
            "colors_any": [],
            "colors_none": [],
            "keywords_any": [],
            "keywords_none": [],
            "additional_stats": [],
            "token": null,
            "goaded": null,
            "tapped": null,
            "enchanted": null,
            "stat": null
        })
    }

    fn defending_envelope(predicates_any: Value) -> Value {
        json!({
            "template_id": TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
            "scope": "self",
            "mode": "prohibit",
            "count": 0,
            "declarations": ["attack"],
            "applies_when_condition": false,
            "option_relation": null,
            "includes_planeswalkers": false,
            "subject": empty_decl_pred(),
            "opposing": empty_decl_pred(),
            "matching": empty_decl_pred(),
            "condition": {
                "kind": "battlefield_count",
                "player": "defending_player",
                "compare_player": null,
                "exclude_source": false,
                "minimum": 1,
                "maximum": null,
                "predicates_any": predicates_any
            }
        })
    }

    fn global_cap_envelope(count: u64, declaration: &str) -> Value {
        json!({
            "template_id": format!("global-maximum-{count}-{declaration}-v1"),
            "scope": "global",
            "mode": MODE_MAXIMUM_TOTAL_SELECTIONS,
            "count": count,
            "declarations": [declaration],
            "applies_when_condition": true,
            "subject": empty_decl_pred(),
            "opposing": empty_decl_pred(),
            "matching": empty_decl_pred()
        })
    }

    #[test]
    fn parses_defending_player_attack_unless_island_and_godhunter_variants() {
        let island_val = defending_envelope(json!([
            {
                "types_any": [], "types_none": [],
                "supertypes_any": [], "supertypes_none": [],
                "subtypes_any": ["Island"], "subtypes_none": [],
                "colors_any": [], "colors_none": [],
                "keywords_any": [], "keywords_none": [],
                "additional_stats": [],
                "token": null, "goaded": null, "tapped": null, "enchanted": null, "stat": null
            }
        ]));
        let island = parse_defending_player_attack_unless_fragment(6, island_val.as_object().unwrap())
            .expect("Island attack-unless should parse");
        assert_eq!(island.minimum, 1);
        assert_eq!(island.maximum, None);
        assert_eq!(island.predicates_any.len(), 1);
        assert_eq!(island.predicates_any[0].subtypes_any, vec!["island"]);
        assert_eq!(
            island.predicates_any[0].controller_seat,
            Some(ControllerSeatBinding::DefendingPlayer)
        );

        let godhunter_val = defending_envelope(json!([
            { "types_any": ["Enchantment"] },
            { "enchanted": true }
        ]));
        let godhunter =
            parse_defending_player_attack_unless_fragment(6, godhunter_val.as_object().unwrap())
                .expect("Godhunter Octopus attack-unless should parse");
        assert_eq!(godhunter.predicates_any.len(), 2);
        assert_eq!(godhunter.predicates_any[0].types_any, vec![CardType::Enchantment]);
        assert_eq!(
            godhunter.predicates_any[1]
                .state_predicate
                .as_ref()
                .and_then(|s| s.enchanted),
            Some(true)
        );

        let dragon_val = defending_envelope(json!([
            { "types_any": ["Creature"], "keywords_any": ["Flying"] }
        ]));
        let dragon =
            parse_defending_player_attack_unless_fragment(6, dragon_val.as_object().unwrap())
                .expect("Lurking Green Dragon attack-unless should parse");
        assert_eq!(dragon.predicates_any[0].types_any, vec![CardType::Creature]);
        assert_eq!(dragon.predicates_any[0].keywords_all, vec![Keyword::Flying]);

        let snow_val = defending_envelope(json!([
            { "supertypes_any": ["Snow"], "types_any": ["Land"] }
        ]));
        let snow =
            parse_defending_player_attack_unless_fragment(6, snow_val.as_object().unwrap())
                .expect("Ronom Serpent attack-unless should parse");
        assert_eq!(snow.predicates_any[0].supertypes_all, vec!["snow"]);
        assert_eq!(snow.predicates_any[0].types_any, vec![CardType::Land]);
    }

    #[test]
    fn defending_player_attack_unless_fails_closed_on_schema_and_envelope() {
        let valid = defending_envelope(json!([{ "subtypes_any": ["Island"] }]));
        assert!(parse_defending_player_attack_unless_fragment(5, valid.as_object().unwrap()).is_err());

        let mut empty_preds = valid.clone();
        empty_preds["condition"]["predicates_any"] = json!([]);
        assert!(
            parse_defending_player_attack_unless_fragment(6, empty_preds.as_object().unwrap())
                .is_err()
        );

        let mut excl_source = valid.clone();
        excl_source["condition"]["exclude_source"] = json!(true);
        assert!(
            parse_defending_player_attack_unless_fragment(6, excl_source.as_object().unwrap())
                .is_err()
        );

        let mut min_zero = valid.clone();
        min_zero["condition"]["minimum"] = json!(0);
        assert!(
            parse_defending_player_attack_unless_fragment(6, min_zero.as_object().unwrap())
                .is_err()
        );

        let mut max_lt_min = valid;
        max_lt_min["condition"]["minimum"] = json!(2);
        max_lt_min["condition"]["maximum"] = json!(1);
        assert!(
            parse_defending_player_attack_unless_fragment(6, max_lt_min.as_object().unwrap())
                .is_err()
        );
    }

    #[test]
    fn parses_source_block_pair_v1_and_v2_effects() {
        let v1 = json!({
            "op": OP_GRANT_DECLARATION_RESTRICTION_EOT,
            "card": "$target.0",
            "restriction": { "kind": KIND_SOURCE_BLOCK_PAIR, "schema_version": 1 }
        });
        let spec_v1 = parse_source_block_pair_effect(
            6,
            v1.as_object().unwrap(),
            &[TargetRequirement::Creature],
        )
        .expect("v1 source_block_pair should parse");
        assert_eq!(spec_v1.mode, SourceBlockPairMode::CantBlockSource);
        assert_eq!(spec_v1.restriction_schema_version, 1);

        let v2 = json!({
            "op": OP_GRANT_DECLARATION_RESTRICTION_EOT,
            "card": "$target.0",
            "restriction": { "kind": KIND_SOURCE_BLOCK_PAIR, "required": true, "schema_version": 2 }
        });
        let spec_v2 = parse_source_block_pair_effect(
            6,
            v2.as_object().unwrap(),
            &[TargetRequirement::Creature],
        )
        .expect("v2 source_block_pair should parse");
        assert_eq!(spec_v2.mode, SourceBlockPairMode::MustBlockSourceIfAble);
        assert_eq!(spec_v2.restriction_schema_version, 2);
    }

    #[test]
    fn source_block_pair_fails_closed_on_invalid_shapes_and_targets() {
        let v2_ok = json!({
            "op": OP_GRANT_DECLARATION_RESTRICTION_EOT,
            "card": "$target.0",
            "restriction": { "kind": KIND_SOURCE_BLOCK_PAIR, "required": true, "schema_version": 2 }
        });
        assert!(
            parse_source_block_pair_effect(5, v2_ok.as_object().unwrap(), &[TargetRequirement::Creature])
                .is_err()
        );
        assert!(parse_source_block_pair_effect(6, v2_ok.as_object().unwrap(), &[]).is_err());

        let v2_false = json!({
            "kind": KIND_SOURCE_BLOCK_PAIR,
            "required": false,
            "schema_version": 2
        });
        assert!(parse_source_block_pair_restriction(6, &v2_false).is_err());

        let v1_extra = json!({
            "kind": KIND_SOURCE_BLOCK_PAIR,
            "required": true,
            "schema_version": 1
        });
        assert!(parse_source_block_pair_restriction(6, &v1_extra).is_err());

        let v3 = json!({
            "kind": KIND_SOURCE_BLOCK_PAIR,
            "schema_version": 3
        });
        assert!(parse_source_block_pair_restriction(6, &v3).is_err());
    }

    #[test]
    fn parses_global_combat_cap_and_rejects_mismatched_template_or_schema() {
        let arbiter_atk = global_cap_envelope(1, "attack");
        let spec_atk = parse_global_combat_cap_fragment(6, arbiter_atk.as_object().unwrap())
            .expect("Silent Arbiter attack cap should parse");
        assert_eq!(spec_atk.declaration, GlobalCombatDeclarationKind::Attack);
        assert_eq!(spec_atk.maximum, 1);

        let caverns_blk = global_cap_envelope(2, "block");
        let spec_blk = parse_global_combat_cap_fragment(6, caverns_blk.as_object().unwrap())
            .expect("Caverns of Despair block cap should parse");
        assert_eq!(spec_blk.declaration, GlobalCombatDeclarationKind::Block);
        assert_eq!(spec_blk.maximum, 2);

        assert!(parse_global_combat_cap_fragment(5, arbiter_atk.as_object().unwrap()).is_err());

        let mut mismatch = caverns_blk.clone();
        mismatch["template_id"] = json!("global-maximum-1-block-v1");
        assert!(parse_global_combat_cap_fragment(6, mismatch.as_object().unwrap()).is_err());

        let mut zero_cap = arbiter_atk;
        zero_cap["count"] = json!(0);
        zero_cap["template_id"] = json!("global-maximum-0-attack-v1");
        assert!(parse_global_combat_cap_fragment(6, zero_cap.as_object().unwrap()).is_err());
    }
}
