//! W8_HOOKLIST: Wave 8H additive static ascend/protection/prohibition/toughness/initiative submodule (zero-compile, not yet wired).
//!
//! Target handlers / instruction markers (101 blocked_native commander-legal cards in
//! `np_project_v6_wave7_final/results.jsonl`; 126 total occurrences across `corpus_enriched_jsonl`):
//! 1. `ability.static.ascend.v1` (23 total / 22 cmd / 21 `blocked_native` cmd — *Radiant Destiny*,
//!    *Arch of Orazca*, *Andúril, Narsil Reforged*, *Illustrious Wanderglyph*, *Kumena's Awakening*, etc.)
//! 2. `take_initiative` (22 total / 22 cmd / 15 `blocked_native` cmd — *Explore the Underdark*,
//!    *White Plume Adventurer*, *Tomb of Horrors Adventurer*, *Undermountain Adventurer*, *Goliath Paladin*, etc.)
//! 3. `ability.static.attached-activation-rule.v1` (23 total / 22 cmd / 19 `blocked_native` cmd —
//!    *Arrest*, *Faith's Fetters*, *Gelid Shackles*, *Ice Cage*, *Arachnus Web*, *Demotion*, etc.)
//! 4. `ability.static.target-prohibition.v1` (20 total / 20 cmd / 17 `blocked_native` cmd —
//!    *Ground Seal*, *Silent Gravestone*, *Dense Foliage*, *Gaea's Revenge*, *Canopy Cover*, *Anti-Magic Aura*, etc.)
//! 5. `ability.static.toughness-assignment.v1` (20 total / 18 cmd / 16 `blocked_native` cmd —
//!    *Doran, the Siege Tower*, *Arcades, the Strategist*, *Assault Formation*, *Ancient Lumberknot*,
//!    *Bedrock Tortoise*, *Belligerent Brontodon*, *Bark of Doran*, *Baldin, Century Herdmaster*, etc.)
//! 6. `ability.static.controller-player-target-protection.v1` (18 occ / 17 distinct / 17 cmd / 14 `blocked_native` cmd —
//!    *Leyline of Sanctity*, *Witchbane Orb*, *Shalai, Voice of Plenty*, *Sigarda, Heron's Grace*,
//!    *Ivory Mask*, *True Believer*, *Teyo, the Shieldmage*, *Aegis of the Gods*, etc.)
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_static_ascend_init;` next to `pub mod w8_static_rules;`.
//! - `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!   - Inside `lower_continuous` (around lines 7199-7248, in the `EVENT_EVALUATE` branch before
//!     falling through to the `"condition"` envelope error):
//!     - For single-handler abilities, call
//!       `super::w8_static_ascend_init::try_lower_w8h_static_ability(ctx, ability)?`.
//!     - For multi-handler `characteristics.evaluate` abilities (specifically
//!       `attached-activation-rule.v1` paired with `declaration-restriction-component.v1` or
//!       `continuous.attached.fixed-characteristics.v1`, `controller-player-target-protection.v1`
//!       paired with `fixed-query-keyword-grant.v1`, and `toughness-assignment.v1` paired with
//!       `fixed-attached-characteristics.v1` or `fixed-query-grant.v1`), invoke the per-handler
//!       entry points `try_lower_w8h_handler(ctx, ability, handler)?` and compose the resulting
//!       specs alongside the sibling lowered static component(s).
//! - `rust/rules-runtime/src/game/lowering/choose_option.rs`:
//!   - Inside `lower_choose_option` (around line 480, before rejecting `take_initiative` as an
//!     unsupported marker subsystem at line 973), check:
//!     `if map.contains_key("take_initiative") { return super::w8_static_ascend_init::lower_take_initiative_instruction(ctx, map).map(...); }`
//!     and update the rejection test at line 973 so `take_initiative` is only rejected for
//!     `schema_version < 6` or malformed envelopes.
//! - `rust/rules-runtime/src/game/artifacts/program.rs` & `artifacts/continuous.rs`:
//!   - Add `AbilityKind` variants (all returning `true` from `requires_v6()`):
//!     - `AscendStatic { spec: AscendStaticSpec }` -> `"ascend_static"`
//!     - `AttachedActivationRule { spec: AttachedActivationRuleSpec }` -> `"attached_activation_rule"`
//!     - `ControllerPlayerTargetProtection { spec: ControllerPlayerTargetProtectionSpec }` -> `"controller_player_target_protection"`
//!     - `TargetProhibition { spec: TargetProhibitionSpec }` -> `"target_prohibition"`
//!     - `ToughnessAssignment { spec: ToughnessAssignmentSpec }` -> `"toughness_assignment"`
//!   - Add `Operation::TakeInitiative { spec: TakeInitiativeSpec }` in
//!     `rust/rules-runtime/src/game/artifacts/instruction.rs` (returning `true` from `requires_v6()`).
//! - Downstream runtime hooks (beyond this lowering module):
//!   - CR 702.131a (Ascend): check at SBA / continuous designation point whether the permanent's
//!     controller controls 10 or more permanents; if so, grant `citys_blessing` designation for the
//!     rest of the game.
//!   - CR 725 (Initiative / Undercity): resolve `TakeInitiative` by setting the player as having
//!     the initiative and venturing into Undercity (triggering room 1 if not already in a dungeon).
//!   - CR 602.2 / 605: enforce `AttachedActivationRuleSpec` on activated abilities of the attached
//!     permanent (`All` blocks every activated ability; `NonMana` exempts mana abilities).
//!   - CR 601.2c / 702.11 / 702.18: enforce `ControllerPlayerTargetProtectionSpec` and
//!     `TargetProhibitionSpec` during target legality checks (including `excludes_other_auras`
//!     for *Anti-Magic Aura* and `graveyard_cards` for *Ground Seal* / *Silent Gravestone*).
//!   - CR 510.1a: enforce `ToughnessAssignmentSpec` during combat damage assignment when
//!     `scope`, `during_controller_turn`, `toughness_greater_than_power`, and `predicate` match.
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` for every handler and for `take_initiative`
//! - Non-`"characteristics.evaluate"` handler event on all 5 static handlers
//! - Non-`"battlefield"` `active_zone` on all 5 static handlers
//! - Non-empty `ability.effects`, or any `destination`/`event_condition`/`target_schema`/`cost_schema`/`trigger_limit`
//! - Missing required capability tags (including `attachment.aura.excludes_other_auras` when
//!   `target-prohibition.v1` v2 sets `excludes_other_auras: true`)
//! - Non-exact handler/fragment/value/restriction/instruction keys, wrong `kind`, or wrong `schema_version`
//! - Empty `restrictions` or `kinds`, duplicate entries, overlapping `colors_any`/`colors_none`,
//!   invalid `ManaColor`, invalid `CardType`, non-lowercase/empty subtypes, or invalid predicates
//! - Any extra/unknown field during strict `#[serde(deny_unknown_fields)]` deserialization

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list,
    has_exact_keys, require_version_one,
};
use super::input::AbilityIR;
use super::predicates::{lower_object_predicate_ext, parse_card_type};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::{CardType, ManaColor};
use _np_rules_native::game::state::Zone;

pub const EVENT_EVALUATE: &str = "characteristics.evaluate";

pub const HANDLER_ASCEND_V1: &str = "ability.static.ascend.v1";
pub const HANDLER_ATTACHED_ACTIVATION_RULE_V1: &str = "ability.static.attached-activation-rule.v1";
pub const HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1: &str =
    "ability.static.controller-player-target-protection.v1";
pub const HANDLER_TARGET_PROHIBITION_V1: &str = "ability.static.target-prohibition.v1";
pub const HANDLER_TOUGHNESS_ASSIGNMENT_V1: &str = "ability.static.toughness-assignment.v1";

pub const CAP_CITYS_BLESSING: &str = "player.designation.citys_blessing";
pub const CAP_ATTACHED_ACTIVATION_RULE: &str = "activation.restriction.attached_static_rule";
pub const CAP_PLAYER_STATIC_HEXPROOF_SHROUD: &str = "target.player.static_hexproof_shroud";
pub const CAP_TARGET_PROHIBITION: &str = "target.prohibition.fixed_source_quality";
pub const CAP_EXCLUDES_OTHER_AURAS: &str = "attachment.aura.excludes_other_auras";
pub const CAP_TOUGHNESS_ASSIGNMENT: &str = "combat.damage.assignment.toughness";
pub const CAP_TAKE_INITIATIVE: &str = "variant.initiative.take";

const HANDLER_NO_PAYLOAD_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const HANDLER_FRAGMENT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const HANDLER_PROTECTION_KEYS: &[&str] = &["event", "handler_id", "keyword", "schema_version"];
const HANDLER_PROHIBITION_KEYS: &[&str] =
    &["event", "handler_id", "restrictions", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];

const ATTACHED_ACTIVATION_VALUE_KEYS: &[&str] = &["relation", "schema_version", "scope"];
const TARGET_PROHIBITION_V1_KEYS: &[&str] = &[
    "affected",
    "colors_any",
    "colors_none",
    "controller_relation",
    "kinds",
    "schema_version",
    "subtypes_all",
    "types_all",
];
const TARGET_PROHIBITION_V2_KEYS: &[&str] = &[
    "affected",
    "colors_any",
    "colors_none",
    "controller_relation",
    "excludes_other_auras",
    "kinds",
    "schema_version",
    "subtypes_all",
    "types_all",
];
const TOUGHNESS_ASSIGNMENT_VALUE_KEYS: &[&str] = &[
    "during_controller_turn",
    "predicate",
    "schema_version",
    "scope",
    "toughness_greater_than_power",
];
const TAKE_INITIATIVE_INST_KEYS: &[&str] = &["op", "player", "take_initiative"];
const TAKE_INITIATIVE_PAYLOAD_KEYS: &[&str] = &["schema_version"];

/// Discriminated union of all Wave 8H static specs lowered by this module.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "spec", rename_all = "snake_case")]
pub enum W8hStaticSpec {
    Ascend(AscendStaticSpec),
    AttachedActivationRule(AttachedActivationRuleSpec),
    ControllerPlayerTargetProtection(ControllerPlayerTargetProtectionSpec),
    TargetProhibition(TargetProhibitionSpec),
    ToughnessAssignment(ToughnessAssignmentSpec),
}

impl W8hStaticSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }
}

/// Typed spec for `ability.static.ascend.v1` (CR 702.131a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AscendStaticSpec {
    pub schema_version: u8,
}

impl AscendStaticSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "ascend.v1 requires schema_version == 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

/// Scope of `ability.static.attached-activation-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedActivationScope {
    All,
    Nonmana,
}

impl AttachedActivationScope {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "all" => Ok(Self::All),
            "nonmana" => Ok(Self::Nonmana),
            other => Err(LoweringError::native(format!(
                "unsupported attached-activation-rule.v1 scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.attached-activation-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedActivationRuleSpec {
    pub schema_version: u8,
    pub scope: AttachedActivationScope,
}

impl AttachedActivationRuleSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 2 {
            return Err(LoweringError::native(format!(
                "attached-activation-rule.v1 requires fragment schema_version == 2, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

/// Player protection keyword granted by `ability.static.controller-player-target-protection.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerProtectionKeyword {
    Hexproof,
    Shroud,
}

impl PlayerProtectionKeyword {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "hexproof" => Ok(Self::Hexproof),
            "shroud" => Ok(Self::Shroud),
            other => Err(LoweringError::native(format!(
                "unsupported controller-player-target-protection.v1 keyword {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.controller-player-target-protection.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerPlayerTargetProtectionSpec {
    pub keyword: PlayerProtectionKeyword,
}

impl ControllerPlayerTargetProtectionSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }
}

/// Affected entity scope in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionAffected {
    Source,
    AttachedCreature,
    GraveyardCards,
    ControlledCreatures,
    Creatures,
}

impl TargetProhibitionAffected {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "source" => Ok(Self::Source),
            "attached_creature" => Ok(Self::AttachedCreature),
            "graveyard_cards" => Ok(Self::GraveyardCards),
            "controlled_creatures" => Ok(Self::ControlledCreatures),
            "creatures" => Ok(Self::Creatures),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 affected {other:?}"
            ))),
        }
    }
}

/// Source controller relation in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionControllerRelation {
    Any,
    ActingOpponent,
    SourceOpponent,
}

impl TargetProhibitionControllerRelation {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "any" => Ok(Self::Any),
            "acting_opponent" => Ok(Self::ActingOpponent),
            "source_opponent" => Ok(Self::SourceOpponent),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 controller_relation {other:?}"
            ))),
        }
    }
}

/// Source stack kind prohibited by `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionSourceKind {
    Ability,
    Spell,
}

impl TargetProhibitionSourceKind {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "ability" => Ok(Self::Ability),
            "spell" => Ok(Self::Spell),
            other => Err(LoweringError::native(format!(
                "unsupported target-prohibition.v1 kind {other:?}"
            ))),
        }
    }
}

/// One restriction entry inside `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionRestriction {
    pub schema_version: u8,
    pub affected: TargetProhibitionAffected,
    pub controller_relation: TargetProhibitionControllerRelation,
    pub kinds: Vec<TargetProhibitionSourceKind>,
    pub colors_any: Vec<ManaColor>,
    pub colors_none: Vec<ManaColor>,
    pub types_all: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    pub excludes_other_auras: bool,
}

impl TargetProhibitionRestriction {
    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 && self.schema_version != 2 {
            return Err(LoweringError::native(format!(
                "target-prohibition.v1 restriction schema_version must be 1 or 2, got {}",
                self.schema_version
            )));
        }
        if self.schema_version == 1 && self.excludes_other_auras {
            return Err(LoweringError::native(
                "target-prohibition.v1 restriction schema_version 1 cannot set excludes_other_auras",
            ));
        }
        if self.kinds.is_empty() {
            return Err(LoweringError::native(
                "target-prohibition.v1 restriction requires at least one source kind",
            ));
        }
        let mut seen_kinds = BTreeSet::new();
        for kind in &self.kinds {
            if !seen_kinds.insert(*kind) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate kind {kind:?}"
                )));
            }
        }
        let mut any_colors = BTreeSet::new();
        for color in &self.colors_any {
            if !any_colors.insert(*color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate colors_any entry {color:?}"
                )));
            }
        }
        let mut none_colors = BTreeSet::new();
        for color in &self.colors_none {
            if !none_colors.insert(*color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate colors_none entry {color:?}"
                )));
            }
            if any_colors.contains(color) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction color {color:?} appears in both colors_any and colors_none"
                )));
            }
        }
        let mut seen_types = BTreeSet::new();
        for ty in &self.types_all {
            if !seen_types.insert(*ty) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate type {ty:?}"
                )));
            }
        }
        let mut seen_subtypes = BTreeSet::new();
        for subtype in &self.subtypes_all {
            validate_lowercase_token(subtype, "target_prohibition.subtypes_all")?;
            if !seen_subtypes.insert(subtype.as_str()) {
                return Err(LoweringError::native(format!(
                    "target-prohibition.v1 restriction has duplicate subtype {subtype:?}"
                )));
            }
        }
        Ok(())
    }
}

/// Typed spec for `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionSpec {
    pub restrictions: Vec<TargetProhibitionRestriction>,
}

impl TargetProhibitionSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.restrictions.is_empty() {
            return Err(LoweringError::native(
                "target-prohibition.v1 requires at least one restriction",
            ));
        }
        for restriction in &self.restrictions {
            restriction.validate()?;
        }
        Ok(())
    }
}

/// Scope of `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ToughnessAssignmentScope {
    Controller,
    Attached,
    All,
    #[serde(rename = "self")]
    SelfPermanent,
}

impl ToughnessAssignmentScope {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller" => Ok(Self::Controller),
            "attached" => Ok(Self::Attached),
            "all" => Ok(Self::All),
            "self" => Ok(Self::SelfPermanent),
            other => Err(LoweringError::native(format!(
                "unsupported toughness-assignment.v1 scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.toughness-assignment.v1` (CR 510.1a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ToughnessAssignmentSpec {
    pub scope: ToughnessAssignmentScope,
    pub during_controller_turn: bool,
    pub toughness_greater_than_power: bool,
    pub predicate: ObjectPredicate,
}

impl ToughnessAssignmentSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }
}

/// Typed instruction spec for the `take_initiative` `choose_option` marker (CR 725).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TakeInitiativeSpec {
    pub schema_version: u8,
}

impl TakeInitiativeSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> LoweringResult<()> {
        if self.schema_version != 1 {
            return Err(LoweringError::native(format!(
                "take_initiative requires schema_version == 1, got {}",
                self.schema_version
            )));
        }
        Ok(())
    }
}

fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }
    Ok(())
}

fn require_static_shell(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{label} requires active_zone == \"battlefield\", got {:?}",
            ability.active_zone
        )));
    }
    if !ability.effects.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} forbids effect nodes"
        )));
    }
    if ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{label} forbids destination/event_condition/target_schema/cost_schema/trigger_limit"
        )));
    }
    Ok(())
}

fn require_capability(ability: &AbilityIR, cap: &str, label: &str) -> LoweringResult<()> {
    if !ability.capability_dependencies.iter().any(|c| c == cap) {
        return Err(LoweringError::native(format!(
            "{label} requires capability {cap:?}"
        )));
    }
    Ok(())
}

fn require_handler_envelope<'a>(
    handler: &'a Value,
    expected_keys: &[&str],
    expected_id: &str,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = has_exact_keys(handler, expected_keys, label)?;
    let hid = exact_str(&map["handler_id"], &format!("{label}.handler_id"))?;
    if hid != expected_id {
        return Err(LoweringError::native(format!(
            "{label} expected handler_id {expected_id:?}, got {hid:?}"
        )));
    }
    let event = exact_str(&map["event"], &format!("{label}.event"))?;
    if event != EVENT_EVALUATE {
        return Err(LoweringError::native(format!(
            "{label} requires handler event {EVENT_EVALUATE:?}, got {event:?}"
        )));
    }
    require_version_one(&map["schema_version"], &format!("{label}.schema_version"))?;
    Ok(map)
}

fn require_fragment_value<'a>(
    fragment: &'a Value,
    expected_kind: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    let frag = has_exact_keys(fragment, FRAGMENT_KEYS, &format!("{label}.fragment"))?;
    let kind = exact_str(&frag["kind"], &format!("{label}.fragment.kind"))?;
    if kind != expected_kind {
        return Err(LoweringError::native(format!(
            "{label} requires fragment kind {expected_kind:?}, got {kind:?}"
        )));
    }
    Ok(&frag["value"])
}

fn validate_lowercase_token(token: &str, label: &str) -> LoweringResult<()> {
    if token.is_empty()
        || !token
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
    {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty lowercase token, got {token:?}"
        )));
    }
    Ok(())
}

fn parse_mana_color(raw: &str, label: &str) -> LoweringResult<ManaColor> {
    match raw {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        other => Err(LoweringError::native(format!(
            "{label} unsupported mana color {other:?}"
        ))),
    }
}

/// Dispatches any single-handler Wave 8H static ability.
pub fn try_lower_w8h_static_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8hStaticSpec>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    try_lower_w8h_handler(ctx, ability, &ability.handlers[0])
}

/// Dispatches a single Wave 8H handler within a single- or multi-handler static ability.
pub fn try_lower_w8h_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Option<W8hStaticSpec>> {
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_ASCEND_V1 => {
            lower_ascend_v1(ctx, ability, handler).map(|spec| Some(W8hStaticSpec::Ascend(spec)))
        }
        HANDLER_ATTACHED_ACTIVATION_RULE_V1 => {
            lower_attached_activation_rule_v1(ctx, ability, handler)
                .map(|spec| Some(W8hStaticSpec::AttachedActivationRule(spec)))
        }
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1 => {
            lower_controller_player_target_protection_v1(ctx, ability, handler)
                .map(|spec| Some(W8hStaticSpec::ControllerPlayerTargetProtection(spec)))
        }
        HANDLER_TARGET_PROHIBITION_V1 => lower_target_prohibition_v1(ctx, ability, handler)
            .map(|spec| Some(W8hStaticSpec::TargetProhibition(spec))),
        HANDLER_TOUGHNESS_ASSIGNMENT_V1 => lower_toughness_assignment_v1(ctx, ability, handler)
            .map(|spec| Some(W8hStaticSpec::ToughnessAssignment(spec))),
        _ => Ok(None),
    }
}

/// Lowers `ability.static.ascend.v1`.
pub fn lower_ascend_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AscendStaticSpec> {
    require_v6(ctx, HANDLER_ASCEND_V1)?;
    require_static_shell(ability, HANDLER_ASCEND_V1)?;
    require_capability(ability, CAP_CITYS_BLESSING, HANDLER_ASCEND_V1)?;
    let _map = require_handler_envelope(
        handler,
        HANDLER_NO_PAYLOAD_KEYS,
        HANDLER_ASCEND_V1,
        HANDLER_ASCEND_V1,
    )?;
    let spec = AscendStaticSpec { schema_version: 1 };
    spec.validate()?;
    Ok(spec)
}

/// Lowers `ability.static.attached-activation-rule.v1`.
pub fn lower_attached_activation_rule_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<AttachedActivationRuleSpec> {
    require_v6(ctx, HANDLER_ATTACHED_ACTIVATION_RULE_V1)?;
    require_static_shell(ability, HANDLER_ATTACHED_ACTIVATION_RULE_V1)?;
    require_capability(
        ability,
        CAP_ATTACHED_ACTIVATION_RULE,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "activation_prohibition",
        HANDLER_ATTACHED_ACTIVATION_RULE_V1,
    )?;
    let val = has_exact_keys(
        value,
        ATTACHED_ACTIVATION_VALUE_KEYS,
        "attached_activation_rule.value",
    )?;
    let sv = val["schema_version"].as_u64().ok_or_else(|| {
        LoweringError::native("attached_activation_rule.schema_version must be an integer")
    })?;
    if sv != 2 {
        return Err(LoweringError::native(format!(
            "attached-activation-rule.v1 requires fragment value schema_version == 2, got {sv}"
        )));
    }
    let relation = exact_str(&val["relation"], "attached_activation_rule.relation")?;
    if relation != "attached" {
        return Err(LoweringError::native(format!(
            "attached-activation-rule.v1 requires relation == \"attached\", got {relation:?}"
        )));
    }
    let scope = AttachedActivationScope::parse(exact_str(
        &val["scope"],
        "attached_activation_rule.scope",
    )?)?;
    let spec = AttachedActivationRuleSpec {
        schema_version: 2,
        scope,
    };
    spec.validate()?;
    Ok(spec)
}

/// Lowers `ability.static.controller-player-target-protection.v1`.
pub fn lower_controller_player_target_protection_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ControllerPlayerTargetProtectionSpec> {
    require_v6(ctx, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1)?;
    require_static_shell(ability, HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1)?;
    require_capability(
        ability,
        CAP_PLAYER_STATIC_HEXPROOF_SHROUD,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_PROTECTION_KEYS,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
        HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
    )?;
    let keyword = PlayerProtectionKeyword::parse(exact_str(
        &map["keyword"],
        "controller_player_target_protection.keyword",
    )?)?;
    Ok(ControllerPlayerTargetProtectionSpec { keyword })
}

/// Lowers `ability.static.target-prohibition.v1`.
pub fn lower_target_prohibition_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<TargetProhibitionSpec> {
    require_v6(ctx, HANDLER_TARGET_PROHIBITION_V1)?;
    require_static_shell(ability, HANDLER_TARGET_PROHIBITION_V1)?;
    require_capability(
        ability,
        CAP_TARGET_PROHIBITION,
        HANDLER_TARGET_PROHIBITION_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_PROHIBITION_KEYS,
        HANDLER_TARGET_PROHIBITION_V1,
        HANDLER_TARGET_PROHIBITION_V1,
    )?;
    let arr = map["restrictions"].as_array().ok_or_else(|| {
        LoweringError::native("target-prohibition.v1 restrictions must be an array")
    })?;
    let mut restrictions = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        let label = format!("target_prohibition.restrictions[{idx}]");
        let obj = item
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        let raw_sv = obj
            .get("schema_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                LoweringError::native(format!("{label}.schema_version must be an integer"))
            })?;
        let (schema_version, rmap, excludes_other_auras) = match raw_sv {
            1 => {
                let rmap = has_exact_keys(item, TARGET_PROHIBITION_V1_KEYS, &label)?;
                (1u8, rmap, false)
            }
            2 => {
                let rmap = has_exact_keys(item, TARGET_PROHIBITION_V2_KEYS, &label)?;
                let excludes = exact_bool(
                    &rmap["excludes_other_auras"],
                    &format!("{label}.excludes_other_auras"),
                )?;
                if excludes {
                    require_capability(ability, CAP_EXCLUDES_OTHER_AURAS, &label)?;
                }
                (2u8, rmap, excludes)
            }
            other => {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 or 2, got {other}"
                )));
            }
        };
        let affected = TargetProhibitionAffected::parse(exact_str(
            &rmap["affected"],
            &format!("{label}.affected"),
        )?)?;
        let controller_relation = TargetProhibitionControllerRelation::parse(exact_str(
            &rmap["controller_relation"],
            &format!("{label}.controller_relation"),
        )?)?;
        let mut kinds = Vec::new();
        for raw_kind in exact_str_list(&rmap["kinds"], &format!("{label}.kinds"))? {
            kinds.push(TargetProhibitionSourceKind::parse(raw_kind)?);
        }
        let mut colors_any = Vec::new();
        for raw_color in exact_str_list(&rmap["colors_any"], &format!("{label}.colors_any"))? {
            colors_any.push(parse_mana_color(raw_color, &format!("{label}.colors_any"))?);
        }
        let mut colors_none = Vec::new();
        for raw_color in exact_str_list(&rmap["colors_none"], &format!("{label}.colors_none"))? {
            colors_none.push(parse_mana_color(
                raw_color,
                &format!("{label}.colors_none"),
            )?);
        }
        let mut types_all = Vec::new();
        for raw_ty in exact_str_list(&rmap["types_all"], &format!("{label}.types_all"))? {
            types_all.push(parse_card_type(raw_ty)?);
        }
        let subtypes_all = exact_str_list(&rmap["subtypes_all"], &format!("{label}.subtypes_all"))?
            .into_iter()
            .map(str::to_string)
            .collect();
        restrictions.push(TargetProhibitionRestriction {
            schema_version,
            affected,
            controller_relation,
            kinds,
            colors_any,
            colors_none,
            types_all,
            subtypes_all,
            excludes_other_auras,
        });
    }
    let spec = TargetProhibitionSpec { restrictions };
    spec.validate()?;
    Ok(spec)
}

/// Lowers `ability.static.toughness-assignment.v1`.
pub fn lower_toughness_assignment_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<ToughnessAssignmentSpec> {
    require_v6(ctx, HANDLER_TOUGHNESS_ASSIGNMENT_V1)?;
    require_static_shell(ability, HANDLER_TOUGHNESS_ASSIGNMENT_V1)?;
    require_capability(
        ability,
        CAP_TOUGHNESS_ASSIGNMENT,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let map = require_handler_envelope(
        handler,
        HANDLER_FRAGMENT_KEYS,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let value = require_fragment_value(
        &map["fragment"],
        "toughness_assignment_rule",
        HANDLER_TOUGHNESS_ASSIGNMENT_V1,
    )?;
    let val = has_exact_keys(
        value,
        TOUGHNESS_ASSIGNMENT_VALUE_KEYS,
        "toughness_assignment.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "toughness_assignment.schema_version",
    )?;
    let scope =
        ToughnessAssignmentScope::parse(exact_str(&val["scope"], "toughness_assignment.scope")?)?;
    let during_controller_turn = exact_bool(
        &val["during_controller_turn"],
        "toughness_assignment.during_controller_turn",
    )?;
    let toughness_greater_than_power = exact_bool(
        &val["toughness_greater_than_power"],
        "toughness_assignment.toughness_greater_than_power",
    )?;
    let predicate = lower_object_predicate_ext(
        &val["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    Ok(ToughnessAssignmentSpec {
        scope,
        during_controller_turn,
        toughness_greater_than_power,
        predicate,
    })
}

/// Lowers the `take_initiative` marker shape inside a `choose_option` instruction:
/// `{"op": "choose_option", "player": "$controller", "take_initiative": {"schema_version": 1}}`.
pub fn lower_take_initiative_instruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<TakeInitiativeSpec> {
    require_v6(ctx, "take_initiative")?;
    if let Some(ability) = ctx.current_ability {
        require_capability(ability, CAP_TAKE_INITIATIVE, "take_initiative")?;
    }
    for key in map.keys() {
        if !TAKE_INITIATIVE_INST_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "take_initiative instruction has unsupported field `{key}`"
            )));
        }
    }
    for key in TAKE_INITIATIVE_INST_KEYS {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "take_initiative instruction missing required field `{key}`"
            )));
        }
    }
    let op = exact_str(&map["op"], "take_initiative.op")?;
    if op != "choose_option" {
        return Err(LoweringError::native(format!(
            "take_initiative requires op == \"choose_option\", got {op:?}"
        )));
    }
    let player = exact_str(&map["player"], "take_initiative.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "take_initiative requires player == \"$controller\", got {player:?}"
        )));
    }
    let payload = has_exact_keys(
        &map["take_initiative"],
        TAKE_INITIATIVE_PAYLOAD_KEYS,
        "take_initiative.payload",
    )?;
    require_version_one(&payload["schema_version"], "take_initiative.schema_version")?;
    let spec = TakeInitiativeSpec { schema_version: 1 };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    fn make_ability(capabilities: &[&str], handler: Value) -> AbilityIR {
        AbilityIR {
            event: EVENT_EVALUATE.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn battlefield_predicate(keywords_all: Value) -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": keywords_all,
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn ascend_v1_lowers_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ASCEND_V1,
            "schema_version": 1
        });
        let ab = make_ability(&[CAP_CITYS_BLESSING], handler.clone());
        let spec = try_lower_w8h_static_ability(&ctx_v6, &ab)
            .expect("ascend lowers")
            .expect("matched");
        assert_eq!(
            spec,
            W8hStaticSpec::Ascend(AscendStaticSpec { schema_version: 1 })
        );
        assert!(try_lower_w8h_static_ability(&ctx_v5, &ab).is_err());

        let missing_cap = make_ability(&[], handler);
        assert!(lower_ascend_v1(&ctx_v6, &missing_cap, &missing_cap.handlers[0]).is_err());

        let extra_key = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ASCEND_V1,
            "schema_version": 1,
            "extra": true
        });
        let ab_extra = make_ability(&[CAP_CITYS_BLESSING], extra_key);
        assert!(lower_ascend_v1(&ctx_v6, &ab_extra, &ab_extra.handlers[0]).is_err());
    }

    #[test]
    fn attached_activation_rule_v1_accepts_all_and_nonmana() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        for (scope_str, expected) in [
            ("all", AttachedActivationScope::All),
            ("nonmana", AttachedActivationScope::Nonmana),
        ] {
            let handler = json!({
                "event": "characteristics.evaluate",
                "fragment": {
                    "kind": "activation_prohibition",
                    "value": {
                        "relation": "attached",
                        "schema_version": 2,
                        "scope": scope_str
                    }
                },
                "handler_id": HANDLER_ATTACHED_ACTIVATION_RULE_V1,
                "schema_version": 1
            });
            let ab = make_ability(&[CAP_ATTACHED_ACTIVATION_RULE], handler);
            let spec = lower_attached_activation_rule_v1(&ctx_v6, &ab, &ab.handlers[0])
                .expect("attached activation rule lowers");
            assert_eq!(spec.scope, expected);
            assert!(lower_attached_activation_rule_v1(&ctx_v5, &ab, &ab.handlers[0]).is_err());
        }

        let bad_sv = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "activation_prohibition",
                "value": {
                    "relation": "attached",
                    "schema_version": 1,
                    "scope": "all"
                }
            },
            "handler_id": HANDLER_ATTACHED_ACTIVATION_RULE_V1,
            "schema_version": 1
        });
        let ab_bad = make_ability(&[CAP_ATTACHED_ACTIVATION_RULE], bad_sv);
        assert!(lower_attached_activation_rule_v1(&ctx_v6, &ab_bad, &ab_bad.handlers[0]).is_err());
    }

    #[test]
    fn controller_player_target_protection_v1_accepts_hexproof_and_shroud() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        for (kw, expected) in [
            ("hexproof", PlayerProtectionKeyword::Hexproof),
            ("shroud", PlayerProtectionKeyword::Shroud),
        ] {
            let handler = json!({
                "event": "characteristics.evaluate",
                "handler_id": HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
                "keyword": kw,
                "schema_version": 1
            });
            let ab = make_ability(&[CAP_PLAYER_STATIC_HEXPROOF_SHROUD], handler);
            let spec = lower_controller_player_target_protection_v1(&ctx_v6, &ab, &ab.handlers[0])
                .expect("protection lowers");
            assert_eq!(spec.keyword, expected);
        }

        let bad_kw = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_CONTROLLER_PLAYER_TARGET_PROTECTION_V1,
            "keyword": "ward",
            "schema_version": 1
        });
        let ab_bad = make_ability(&[CAP_PLAYER_STATIC_HEXPROOF_SHROUD], bad_kw);
        assert!(
            lower_controller_player_target_protection_v1(&ctx_v6, &ab_bad, &ab_bad.handlers[0])
                .is_err()
        );
    }

    #[test]
    fn target_prohibition_v1_accepts_v1_and_v2_and_rejects_invalid() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        // Ground Seal / Silent Gravestone shape (v1)
        let gy_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "graveyard_cards",
                "colors_any": [],
                "colors_none": [],
                "controller_relation": "any",
                "kinds": ["ability", "spell"],
                "schema_version": 1,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_gy = make_ability(&[CAP_TARGET_PROHIBITION], gy_handler);
        let spec_gy = lower_target_prohibition_v1(&ctx_v6, &ab_gy, &ab_gy.handlers[0])
            .expect("graveyard prohibition lowers");
        assert_eq!(spec_gy.restrictions.len(), 1);
        assert_eq!(
            spec_gy.restrictions[0].affected,
            TargetProhibitionAffected::GraveyardCards
        );

        // Anti-Magic Aura shape (v2 with excludes_other_auras)
        let aura_handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "attached_creature",
                "colors_any": [],
                "colors_none": [],
                "controller_relation": "any",
                "excludes_other_auras": true,
                "kinds": ["spell"],
                "schema_version": 2,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_aura = make_ability(
            &[CAP_TARGET_PROHIBITION, CAP_EXCLUDES_OTHER_AURAS],
            aura_handler.clone(),
        );
        let spec_aura = lower_target_prohibition_v1(&ctx_v6, &ab_aura, &ab_aura.handlers[0])
            .expect("v2 excludes_other_auras lowers");
        assert!(spec_aura.restrictions[0].excludes_other_auras);

        let ab_aura_missing_cap = make_ability(&[CAP_TARGET_PROHIBITION], aura_handler);
        assert!(
            lower_target_prohibition_v1(
                &ctx_v6,
                &ab_aura_missing_cap,
                &ab_aura_missing_cap.handlers[0]
            )
            .is_err()
        );

        let overlapping_colors = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_TARGET_PROHIBITION_V1,
            "restrictions": [{
                "affected": "source",
                "colors_any": ["G"],
                "colors_none": ["G"],
                "controller_relation": "any",
                "kinds": ["spell"],
                "schema_version": 1,
                "subtypes_all": [],
                "types_all": []
            }],
            "schema_version": 1
        });
        let ab_overlap = make_ability(&[CAP_TARGET_PROHIBITION], overlapping_colors);
        assert!(
            lower_target_prohibition_v1(&ctx_v6, &ab_overlap, &ab_overlap.handlers[0]).is_err()
        );
    }

    #[test]
    fn toughness_assignment_and_take_initiative_lower_and_fail_closed() {
        let record = CardRecord::default();
        let mut program = sample_program();
        program.abilities.push(AbilityIR {
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_TAKE_INITIATIVE.to_string()],
            ..AbilityIR::default()
        });
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let tough_handler = json!({
            "event": "characteristics.evaluate",
            "fragment": {
                "kind": "toughness_assignment_rule",
                "value": {
                    "during_controller_turn": false,
                    "predicate": battlefield_predicate(json!(["defender"])),
                    "schema_version": 1,
                    "scope": "controller",
                    "toughness_greater_than_power": false
                }
            },
            "handler_id": HANDLER_TOUGHNESS_ASSIGNMENT_V1,
            "schema_version": 1
        });
        let ab_tough = make_ability(&[CAP_TOUGHNESS_ASSIGNMENT], tough_handler);
        let tough_spec = lower_toughness_assignment_v1(&ctx_v6, &ab_tough, &ab_tough.handlers[0])
            .expect("Arcades toughness assignment lowers");
        assert_eq!(tough_spec.scope, ToughnessAssignmentScope::Controller);
        assert!(!tough_spec.during_controller_turn);
        assert!(!tough_spec.toughness_greater_than_power);

        let init_ctx_v6 = ctx_v6
            .for_ability(&program.abilities[0])
            .expect("ability ctx");
        let init_ctx_v5 = ctx_v5
            .for_ability(&program.abilities[0])
            .expect("ability ctx");
        let init_ok = json!({
            "op": "choose_option",
            "player": "$controller",
            "take_initiative": { "schema_version": 1 }
        });
        let init_spec =
            lower_take_initiative_instruction(&init_ctx_v6, init_ok.as_object().unwrap())
                .expect("take_initiative lowers");
        assert_eq!(init_spec, TakeInitiativeSpec { schema_version: 1 });
        assert!(
            lower_take_initiative_instruction(&init_ctx_v5, init_ok.as_object().unwrap()).is_err()
        );

        let init_bad_player = json!({
            "op": "choose_option",
            "player": "$target",
            "take_initiative": { "schema_version": 1 }
        });
        assert!(
            lower_take_initiative_instruction(&init_ctx_v6, init_bad_player.as_object().unwrap())
                .is_err()
        );

        assert!(
            serde_json::from_str::<TakeInitiativeSpec>(r#"{"schema_version":1,"x":2}"#).is_err()
        );
    }
}
