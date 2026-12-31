//! W8_HOOKLIST: Wave 8I additive static & combat tail lowering submodule (zero-compile, not yet wired).
//!
//! Covers 7 exact families mined from `np_project_v6_wave7_final/results.jsonl` and
//! `corpus_enriched_jsonl` (87 total handler nodes across 85 unique cards, 75 `blocked_native`
//! wave-7 headline cards):
//! 1. `continuous.basic_land_type.fixed-setting.v1` (14 nodes / 14 cmd / 13 `blocked_native`,
//!    1 `blocked_upstream`: *Celestial Dawn*)
//!    - Scopes: `attached_land` (7: *Evil Presence*, *Contaminated Ground*, *Spreading Seas*,
//!      *Tainted Well*, *Lush Growth*, *Lingering Mirage*, *Sea's Claim*),
//!      `attached_colorless_forest_permanent` (1: *Song of the Dryads*),
//!      `nonbasic_lands` (3: *Blood Moon*, *Magus of the Moon*, *Harbinger of the Seas*),
//!      `all_mountains` (2: *Conversion*, *Glaciers*),
//!      `controller_lands` (1: *Celestial Dawn*).
//!    - Basic type sets: single basic type (`plains`, `island`, `swamp`, `mountain`, `forest`)
//!      or multi-type (`["forest", "mountain", "plains"]` on *Lush Growth*).
//! 2. `ability.static.attached-goad.v1` (14 nodes / 13 cmd / 14 `blocked_native`; *Mark of the Rani* non-cmd)
//!    - `source_subtype`: `aura` (8) or `equipment` (6: *Bloodthirsty Blade*, *Redemption Arc*,
//!      *Eye of Nidhogg*, *Martial Impetus*, *Coercive Impetus*, *Parasitic Impetus*).
//!    - Templates: `static-attached-goad-v1` (*The Sound of Drums*) and
//!      `static-attached-goad-composition-v1` (all others).
//! 3. `ability.static.landwalk-block-permission.v1` (11 nodes / 10 cmd / 11 `blocked_native`;
//!    *Lord Magnus* carries 2 nodes: `plainswalk` + `forestwalk`)
//!    - `scope`: `global` (10) or `attached_blocker` (1: *Street Savvy*).
//!    - `keyword`: `null` (all landwalk: *Staff of the Ages*, *Street Savvy*) or one of
//!      `plainswalk`, `islandwalk`, `swampwalk`, `mountainwalk`, `forestwalk`.
//! 4. `intrinsic-public-state-attack-block-unless-v1` (12 nodes / 12 cmd / 10 `blocked_native`,
//!    2 `blocked_upstream`: *The Ancient One*, *Kefnet the Mindful*)
//!    - Wrapped in `ability.static.declaration-restriction.v1` (`event: "combat.declaration"`).
//!    - `mode == "prohibit"`, `scope == "self"`, `applies_when_condition == false`, `count == 0`,
//!      `includes_planeswalkers == false`, `option_relation == null`, empty `matching`/`opposing`/`subject`.
//!    - Conditions: `controller_hand_count_at_most` v1 (*Hazoret the Fervent*),
//!      `controller_hand_count_at_least` v1 (*Kefnet the Mindful*),
//!      `any_player_hand_count_at_most` v1 (*Lupine Prototype*),
//!      `controller_has_citys_blessing` v1 (*Wayward Swordtooth*),
//!      `source_counter_at_least` v1 (*Slumbering Dragon*),
//!      `source_matches_query` v2 (*Training Drone*, *Technodrome*),
//!      `query_count_at_least` v2 (*Relic Golem*, *Oketra the True*, *The Ancient One*, *The Lion-Turtle*),
//!      `public_fact_at_least` v4 (*Patchwork Beastie*).
//! 5. `continuous.characteristics.public-state-keywords.v1` v7 (12 handler nodes across 11 cards /
//!    11 cmd / 10 `blocked_native`, 1 `blocked_upstream`: *Iymrith, Desert Doom*;
//!    *Yuna, Hope of Spira* carries 2 v7 handlers: `source` + `fixed_query`)
//!    - Exact handler keys: `["event", "handler_id", "modifier", "schema_version", "source_condition", "target"]`.
//!    - Targets: `source`, `attached`, `fixed_query` (with `target_controller == "source_controller"`).
//!    - Conditions: `controller_turn` v1, `source_matches_query` v2, `attached_matches_query` v2,
//!      `query_count_at_least` v2, `public_fact_at_least` v4.
//!    - Ability fragments: `ward` v1, `protection` v1, `spell_cast_keyword_trigger` v1 (`prowess`),
//!      `combat_keyword_trigger` v1 (`melee`).
//! 6. `ability.static.enlist.v1` (15 nodes / 12 cmd / 10 `blocked_native`, 5 `blocked_upstream`)
//!    - Template: `printed-enlist-attack-cost-v1`, fragment `enlist` v1 (exact key `["schema_version"]`).
//! 7. `ability.static.as-unblocked-assignment.v1` (10 nodes / 10 cmd / 10 `blocked_native`)
//!    - Template: `static-as-unblocked-assignment-v1`, fragment `as_unblocked_assignment` v1
//!      (exact key `["schema_version"]`).
//!
//! Exact integration hooks:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_static_combat_tail;` next to the other `w8_*` lowering submodules.
//! - `rust/rules-runtime/src/game/lowering/continuous.rs`:
//!   - In the `characteristics.evaluate` handler dispatch (where missing `"condition"` currently
//!     rejects `continuous.basic_land_type.fixed-setting.v1`, `ability.static.attached-goad.v1`,
//!     `ability.static.landwalk-block-permission.v1`,
//!     `continuous.characteristics.public-state-keywords.v1` v7,
//!     `ability.static.enlist.v1`, and `ability.static.as-unblocked-assignment.v1`), call
//!     `super::w8_static_combat_tail::try_parse_characteristics_handler(schema_version, active_zones, capability_dependencies, handler_value)?`.
//! - `rust/rules-runtime/src/game/lowering/combat_restrictions.rs`:
//!   - In `lower_declaration_restriction` fallback (around line 1533, where
//!     `unsupported combat declaration restriction template {other:?}` is raised), match
//!     `TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS` and call
//!     `super::w8_static_combat_tail::parse_public_state_attack_block_unless_handler(schema_version, active_zones, capability_dependencies, handler_value)?`.
//! - `rust/rules-runtime/src/game/artifacts/program.rs` & `artifacts/continuous.rs`:
//!   - Add v6-gated `AbilityKind` / continuous rule variants for the 7 parsed specs, all returning
//!     `true` from `requires_v6()` and rejecting `schema_version < 6` on validation.
//! - Downstream runtime hooks:
//!   - Layer 4/5/6 (`game/layers/`): apply `FixedBasicLandTypeSettingSpec` (CR 305.7: setting
//!     basic land types replaces prior land subtypes and printed mana abilities;
//!     `attached_colorless_forest_permanent` also removes other card types/colors/abilities)
//!     and `PublicStateKeywordsV7Spec` (CR 613.1f/613.1g).
//!   - Combat declarations (`game/combat/declarations.rs`, `aims.rs`): enforce
//!     `AttachedGoadSpec` (CR 701.38b), `LandwalkBlockPermissionSpec` (CR 702.14 / as-though),
//!     `PublicStateAttackBlockUnlessSpec` (CR 508.1d / 509.1b), and `EnlistSpec` (CR 702.154).
//!   - Combat damage assignment (`game/combat/`): enforce `AsUnblockedAssignmentSpec` (CR 510.1c /
//!     assign combat damage as though it weren't blocked).
//!
//! Intentionally fails closed on:
//! - `schema_version < 6` on every public parser and `validate` method
//! - Non-exact keys on every handler envelope, fragment, value, condition, target, modifier, and setting
//! - Non-empty `effect_nodes` on static rules
//! - Wrong `active_zones` (must be `["battlefield"]`) or missing required capability tags
//! - Unknown basic land types, duplicates, empty `basic_types`, or unknown `scope`
//! - Unknown `source_subtype` on `attached_goad`
//! - Unknown `keyword` or `scope` on `landwalk_block_permission`
//! - Non-empty `matching`/`opposing`/`subject`, `count != 0`, `mode != "prohibit"`, `scope != "self"`,
//!   or `applies_when_condition != false` on `intrinsic-public-state-attack-block-unless-v1`
//! - `public-state-keywords.v1` with `schema_version != 7`, empty `add_abilities`, or unknown
//!   ability fragment kind/version
//! - Any card-name dispatch, heuristic fallback, or unimplemented placeholder macros

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32, require_version_one,
};

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const EVENT_CHARACTERISTICS_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_COMBAT_DECLARATION: &str = "combat.declaration";

pub const HANDLER_BASIC_LAND_TYPE_FIXED: &str = "continuous.basic_land_type.fixed-setting.v1";
pub const HANDLER_ATTACHED_GOAD: &str = "ability.static.attached-goad.v1";
pub const HANDLER_LANDWALK_BLOCK_PERMISSION: &str = "ability.static.landwalk-block-permission.v1";
pub const HANDLER_DECLARATION_RESTRICTION: &str = "ability.static.declaration-restriction.v1";
pub const HANDLER_PUBLIC_STATE_KEYWORDS: &str =
    "continuous.characteristics.public-state-keywords.v1";
pub const HANDLER_ENLIST: &str = "ability.static.enlist.v1";
pub const HANDLER_AS_UNBLOCKED_ASSIGNMENT: &str = "ability.static.as-unblocked-assignment.v1";

pub const TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS: &str =
    "intrinsic-public-state-attack-block-unless-v1";

pub const CAP_BASIC_LAND_TYPE_FIXED: &str = "continuous.basic_land_type.fixed_setting";
pub const CAP_ATTACHED_GOAD: &str = "combat.goad.attached_creature";
pub const CAP_LANDWALK_BLOCK_PERMISSION: &str = "combat.block.landwalk.as_though";
pub const CAP_PUBLIC_STATE_DECLARATION: &str = "combat.declaration.public_state_conditions";
pub const CAP_PUBLIC_STATE_KEYWORDS: &str = "continuous.characteristics.fixed_public_state";
pub const CAP_FIXED_QUERY_KEYWORD_GRANT: &str = "continuous.ability.fixed_query_keyword_grant";
pub const CAP_ENLIST: &str = "combat.attack.enlist";
pub const CAP_AS_UNBLOCKED_ASSIGNMENT: &str = "combat.damage.assignment.as_unblocked";

const BASIC_LAND_HANDLER_KEYS: &[&str] = &["event", "handler_id", "schema_version", "setting"];
const BASIC_LAND_SETTING_KEYS: &[&str] = &["basic_types", "scope"];

const FRAG_HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];

const ATTACHED_GOAD_VALUE_KEYS: &[&str] = &["schema_version", "source_subtype"];
const LANDWALK_VALUE_KEYS: &[&str] = &["keyword", "schema_version", "scope"];
const VERSION_ONLY_KEYS: &[&str] = &["schema_version"];

const DECL_RESTRICTION_KEYS: &[&str] = &[
    "applies_when_condition",
    "condition",
    "count",
    "declarations",
    "includes_planeswalkers",
    "matching",
    "mode",
    "opposing",
    "option_relation",
    "scope",
    "subject",
    "template_id",
];

const EMPTY_FILTER_KEYS: &[&str] = &[
    "additional_stats",
    "colors_any",
    "colors_none",
    "enchanted",
    "goaded",
    "has_any_counter",
    "keywords_any",
    "keywords_none",
    "stat",
    "subtypes_any",
    "subtypes_none",
    "supertypes_any",
    "supertypes_none",
    "tapped",
    "token",
    "types_any",
    "types_none",
];

const PSK_HANDLER_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "modifier",
    "schema_version",
    "source_condition",
    "target",
];
const PSK_TARGET_KEYS: &[&str] = &[
    "exclude_source",
    "kind",
    "predicate",
    "target_controller",
    "types_all",
];
const PSK_MODIFIER_KEYS: &[&str] = &[
    "add_abilities",
    "add_ability_fragments",
    "power",
    "toughness",
];

const COND_V1_KEYS: &[&str] = &["amount", "counter_name", "kind", "schema_version"];
const COND_V2_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];
const COND_V4_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const QTY_V1_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];
const QTY_V2_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
];

const WARD_FRAG_KEYS: &[&str] = &["generic_cost", "schema_version"];
const PROTECTION_FRAG_KEYS: &[&str] = &["quality", "quality_kind", "schema_version"];
const KEYWORD_TRIGGER_FRAG_KEYS: &[&str] = &["amount", "kind", "schema_version"];

const ALLOWED_QUERY_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "commander",
    "controller",
    "exclude_ref",
    "excluded_controllers",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "keywords_none",
    "known_to_actor",
    "minimum_color_count",
    "numeric_characteristic",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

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

fn require_battlefield_zone(active_zones: &[String], label: &str) -> LoweringResult<()> {
    if active_zones.len() != 1 || active_zones[0] != "battlefield" {
        return Err(err(format!(
            "{label} requires active_zones == [\"battlefield\"] (got {active_zones:?})"
        )));
    }
    Ok(())
}

fn require_capability(caps: &[String], required: &str, label: &str) -> LoweringResult<()> {
    if !caps.iter().any(|c| c == required) {
        return Err(err(format!(
            "{label} is missing required capability {required:?}"
        )));
    }
    Ok(())
}

fn require_exact_object<'a>(
    value: &'a Value,
    keys: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    if !has_exact_keys(map, keys) {
        return Err(err(format!(
            "{label} must have exact keys {keys:?} (got {:?})",
            map.keys().collect::<Vec<_>>()
        )));
    }
    Ok(map)
}

fn require_empty_filter_envelope(value: &Value, label: &str) -> LoweringResult<()> {
    let map = require_exact_object(value, EMPTY_FILTER_KEYS, label)?;
    for (k, v) in map {
        let is_empty = match v {
            Value::Null => true,
            Value::Array(items) => items.is_empty(),
            _ => false,
        };
        if !is_empty {
            return Err(err(format!(
                "{label}.{k} must be empty/null for {TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS}"
            )));
        }
    }
    Ok(())
}

fn require_allowed_keys(map: &Map<String, Value>, allowed: &[&str], label: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unexpected key {key:?}")));
        }
    }
    Ok(())
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandTypeKind {
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
}

impl BasicLandTypeKind {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "plains" => Ok(Self::Plains),
            "island" => Ok(Self::Island),
            "swamp" => Ok(Self::Swamp),
            "mountain" => Ok(Self::Mountain),
            "forest" => Ok(Self::Forest),
            other => Err(err(format!("unsupported basic land type {other:?}"))),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandTypeScope {
    AttachedLand,
    AttachedColorlessForestPermanent,
    NonbasicLands,
    AllMountains,
    ControllerLands,
}

impl BasicLandTypeScope {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "attached_land" => Ok(Self::AttachedLand),
            "attached_colorless_forest_permanent" => Ok(Self::AttachedColorlessForestPermanent),
            "nonbasic_lands" => Ok(Self::NonbasicLands),
            "all_mountains" => Ok(Self::AllMountains),
            "controller_lands" => Ok(Self::ControllerLands),
            other => Err(err(format!("unsupported basic land type scope {other:?}"))),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedBasicLandTypeSettingSpec {
    pub schema_version: u16,
    pub basic_types: Vec<BasicLandTypeKind>,
    pub scope: BasicLandTypeScope,
}

impl FixedBasicLandTypeSettingSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_BASIC_LAND_TYPE_FIXED)?;
        if self.basic_types.is_empty() {
            return Err(err(format!(
                "{HANDLER_BASIC_LAND_TYPE_FIXED} basic_types must be non-empty"
            )));
        }
        for (i, t) in self.basic_types.iter().enumerate() {
            if self.basic_types[..i].contains(t) {
                return Err(err(format!(
                    "{HANDLER_BASIC_LAND_TYPE_FIXED} basic_types contains duplicate {t:?}"
                )));
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedGoadSourceSubtype {
    Aura,
    Equipment,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedGoadSpec {
    pub schema_version: u16,
    pub source_subtype: AttachedGoadSourceSubtype,
}

impl AttachedGoadSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_ATTACHED_GOAD)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LandwalkKind {
    Plainswalk,
    Islandwalk,
    Swampwalk,
    Mountainwalk,
    Forestwalk,
}

impl LandwalkKind {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "plainswalk" => Ok(Self::Plainswalk),
            "islandwalk" => Ok(Self::Islandwalk),
            "swampwalk" => Ok(Self::Swampwalk),
            "mountainwalk" => Ok(Self::Mountainwalk),
            "forestwalk" => Ok(Self::Forestwalk),
            other => Err(err(format!("unsupported landwalk keyword {other:?}"))),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LandwalkBlockScope {
    Global,
    AttachedBlocker,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LandwalkBlockPermissionSpec {
    pub schema_version: u16,
    pub keyword: Option<LandwalkKind>,
    pub scope: LandwalkBlockScope,
}

impl LandwalkBlockPermissionSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_LANDWALK_BLOCK_PERMISSION)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatDeclarationKind {
    Attack,
    Block,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateQuantitySpec {
    pub schema_version: u16,
    pub scope: String,
    pub exclude_source: bool,
    pub exclude_attached_object: bool,
    pub reduction: Option<String>,
    pub multiplier: Option<i32>,
    pub offset: Option<i32>,
    pub mana_colors: Vec<String>,
    pub query: Map<String, Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum PublicStateConditionSpec {
    ControllerTurn,
    ControllerHasCitysBlessing,
    ControllerHandCountAtMost { amount: u16 },
    ControllerHandCountAtLeast { amount: u16 },
    AnyPlayerHandCountAtMost { amount: u16 },
    SourceCounterAtLeast { counter_name: String, amount: u16 },
    SourceMatchesQuery { predicate: Map<String, Value> },
    AttachedMatchesQuery { predicate: Map<String, Value> },
    QueryCountAtLeast { amount: u16, quantity: PublicStateQuantitySpec },
    PublicFactAtLeast { fact: String, amount: u16 },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateAttackBlockUnlessSpec {
    pub schema_version: u16,
    pub declarations: Vec<CombatDeclarationKind>,
    pub condition: PublicStateConditionSpec,
}

impl PublicStateAttackBlockUnlessSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS)?;
        if self.declarations.is_empty() {
            return Err(err(format!(
                "{TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS} declarations must be non-empty"
            )));
        }
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum PskTargetSpec {
    Source,
    Attached { types_all: Vec<String> },
    FixedQuery {
        exclude_source: bool,
        target_controller: String,
        predicate: Map<String, Value>,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum PskAbilityFragmentSpec {
    Ward { generic_cost: u32 },
    Protection { quality_kind: String, quality: String },
    SpellCastKeywordTrigger { keyword: String, amount: u32 },
    CombatKeywordTrigger { keyword: String, amount: u32 },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PskModifierSpec {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<PskAbilityFragmentSpec>,
    pub power: i32,
    pub toughness: i32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicStateKeywordsV7Spec {
    pub schema_version: u16,
    pub target: PskTargetSpec,
    pub source_condition: PublicStateConditionSpec,
    pub modifier: PskModifierSpec,
}

impl PublicStateKeywordsV7Spec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_PUBLIC_STATE_KEYWORDS)?;
        if self.modifier.add_abilities.is_empty() {
            return Err(err(format!(
                "{HANDLER_PUBLIC_STATE_KEYWORDS} modifier.add_abilities must be non-empty"
            )));
        }
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnlistSpec {
    pub schema_version: u16,
}

impl EnlistSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_ENLIST)
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AsUnblockedAssignmentSpec {
    pub schema_version: u16,
}

impl AsUnblockedAssignmentSpec {
    pub fn validate(&self) -> LoweringResult<()> {
        require_v6(self.schema_version, HANDLER_AS_UNBLOCKED_ASSIGNMENT)
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "handler", rename_all = "snake_case")]
pub enum W8StaticCombatTailSpec {
    FixedBasicLandTypeSetting(FixedBasicLandTypeSettingSpec),
    AttachedGoad(AttachedGoadSpec),
    LandwalkBlockPermission(LandwalkBlockPermissionSpec),
    PublicStateAttackBlockUnless(PublicStateAttackBlockUnlessSpec),
    PublicStateKeywordsV7(PublicStateKeywordsV7Spec),
    Enlist(EnlistSpec),
    AsUnblockedAssignment(AsUnblockedAssignmentSpec),
}

fn parse_query_map(value: &Value, label: &str) -> LoweringResult<Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    require_allowed_keys(map, ALLOWED_QUERY_KEYS, label)?;
    if !map.contains_key("zones") {
        return Err(err(format!("{label} is missing required key \"zones\"")));
    }
    Ok(map.clone())
}

fn parse_quantity(value: &Value, label: &str) -> LoweringResult<PublicStateQuantitySpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err(format!("{label} is missing required key \"schema_version\"")))?,
        &format!("{label}.schema_version"),
    )?;
    match sv {
        1 => {
            if !has_exact_keys(map, QTY_V1_KEYS) {
                return Err(err(format!("{label} v1 must have exact keys {QTY_V1_KEYS:?}")));
            }
            if !map["counter_name"].is_null() {
                return Err(err(format!("{label}.counter_name must be null")));
            }
            Ok(PublicStateQuantitySpec {
                schema_version: 1,
                scope: exact_nonempty_str(&map["scope"], &format!("{label}.scope"))?.to_string(),
                exclude_source: exact_bool(&map["exclude_source"], &format!("{label}.exclude_source"))?,
                exclude_attached_object: exact_bool(
                    &map["exclude_attached_object"],
                    &format!("{label}.exclude_attached_object"),
                )?,
                reduction: None,
                multiplier: None,
                offset: None,
                mana_colors: Vec::new(),
                query: parse_query_map(&map["query"], &format!("{label}.query"))?,
            })
        }
        2 => {
            if !has_exact_keys(map, QTY_V2_KEYS) {
                return Err(err(format!("{label} v2 must have exact keys {QTY_V2_KEYS:?}")));
            }
            if !map["counter_name"].is_null() {
                return Err(err(format!("{label}.counter_name must be null")));
            }
            let mana_colors = exact_str_list(&map["mana_colors"], &format!("{label}.mana_colors"))?
                .into_iter()
                .map(str::to_string)
                .collect();
            Ok(PublicStateQuantitySpec {
                schema_version: 2,
                scope: exact_nonempty_str(&map["scope"], &format!("{label}.scope"))?.to_string(),
                exclude_source: exact_bool(&map["exclude_source"], &format!("{label}.exclude_source"))?,
                exclude_attached_object: exact_bool(
                    &map["exclude_attached_object"],
                    &format!("{label}.exclude_attached_object"),
                )?,
                reduction: Some(
                    exact_nonempty_str(&map["reduction"], &format!("{label}.reduction"))?.to_string(),
                ),
                multiplier: Some(exact_i32(&map["multiplier"], &format!("{label}.multiplier"))?),
                offset: Some(exact_i32(&map["offset"], &format!("{label}.offset"))?),
                mana_colors,
                query: parse_query_map(&map["query"], &format!("{label}.query"))?,
            })
        }
        other => Err(err(format!("{label} has unsupported schema_version {other}"))),
    }
}

pub fn parse_public_state_condition(
    value: &Value,
    label: &str,
) -> LoweringResult<PublicStateConditionSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err(format!("{label} is missing required key \"schema_version\"")))?,
        &format!("{label}.schema_version"),
    )?;
    let kind = exact_nonempty_str(
        map.get("kind")
            .ok_or_else(|| err(format!("{label} is missing required key \"kind\"")))?,
        &format!("{label}.kind"),
    )?;
    match (sv, kind) {
        (1, "controller_turn") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            if !map["amount"].is_null() || !map["counter_name"].is_null() {
                return Err(err(format!("{label} amount and counter_name must be null")));
            }
            Ok(PublicStateConditionSpec::ControllerTurn)
        }
        (1, "controller_has_citys_blessing") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            if !map["amount"].is_null() || !map["counter_name"].is_null() {
                return Err(err(format!("{label} amount and counter_name must be null")));
            }
            Ok(PublicStateConditionSpec::ControllerHasCitysBlessing)
        }
        (1, "controller_hand_count_at_most") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            if !map["counter_name"].is_null() {
                return Err(err(format!("{label}.counter_name must be null")));
            }
            Ok(PublicStateConditionSpec::ControllerHandCountAtMost {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            })
        }
        (1, "controller_hand_count_at_least") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            if !map["counter_name"].is_null() {
                return Err(err(format!("{label}.counter_name must be null")));
            }
            Ok(PublicStateConditionSpec::ControllerHandCountAtLeast {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            })
        }
        (1, "any_player_hand_count_at_most") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            if !map["counter_name"].is_null() {
                return Err(err(format!("{label}.counter_name must be null")));
            }
            Ok(PublicStateConditionSpec::AnyPlayerHandCountAtMost {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            })
        }
        (1, "source_counter_at_least") => {
            if !has_exact_keys(map, COND_V1_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V1_KEYS:?}")));
            }
            Ok(PublicStateConditionSpec::SourceCounterAtLeast {
                counter_name: exact_nonempty_str(
                    &map["counter_name"],
                    &format!("{label}.counter_name"),
                )?
                .to_string(),
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            })
        }
        (2, "source_matches_query") => {
            if !has_exact_keys(map, COND_V2_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V2_KEYS:?}")));
            }
            if !map["amount"].is_null() || !map["counter_name"].is_null() || !map["quantity"].is_null()
            {
                return Err(err(format!(
                    "{label} amount/counter_name/quantity must be null"
                )));
            }
            Ok(PublicStateConditionSpec::SourceMatchesQuery {
                predicate: parse_query_map(&map["predicate"], &format!("{label}.predicate"))?,
            })
        }
        (2, "attached_matches_query") => {
            if !has_exact_keys(map, COND_V2_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V2_KEYS:?}")));
            }
            if !map["amount"].is_null() || !map["counter_name"].is_null() || !map["quantity"].is_null()
            {
                return Err(err(format!(
                    "{label} amount/counter_name/quantity must be null"
                )));
            }
            Ok(PublicStateConditionSpec::AttachedMatchesQuery {
                predicate: parse_query_map(&map["predicate"], &format!("{label}.predicate"))?,
            })
        }
        (2, "query_count_at_least") => {
            if !has_exact_keys(map, COND_V2_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V2_KEYS:?}")));
            }
            if !map["counter_name"].is_null() || !map["predicate"].is_null() {
                return Err(err(format!("{label} counter_name/predicate must be null")));
            }
            Ok(PublicStateConditionSpec::QueryCountAtLeast {
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
                quantity: parse_quantity(&map["quantity"], &format!("{label}.quantity"))?,
            })
        }
        (4, "public_fact_at_least") => {
            if !has_exact_keys(map, COND_V4_KEYS) {
                return Err(err(format!("{label} must have exact keys {COND_V4_KEYS:?}")));
            }
            if !map["counter_name"].is_null()
                || !map["fact_parameter"].is_null()
                || !map["predicate"].is_null()
                || !map["quantity"].is_null()
            {
                return Err(err(format!(
                    "{label} counter_name/fact_parameter/predicate/quantity must be null"
                )));
            }
            Ok(PublicStateConditionSpec::PublicFactAtLeast {
                fact: exact_nonempty_str(&map["fact"], &format!("{label}.fact"))?.to_string(),
                amount: exact_u16(&map["amount"], &format!("{label}.amount"))?,
            })
        }
        (other_sv, other_kind) => Err(err(format!(
            "unsupported {label} kind={other_kind:?} schema_version={other_sv}"
        ))),
    }
}

pub fn parse_fixed_basic_land_type_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<FixedBasicLandTypeSettingSpec> {
    require_v6(schema_version, HANDLER_BASIC_LAND_TYPE_FIXED)?;
    require_battlefield_zone(active_zones, HANDLER_BASIC_LAND_TYPE_FIXED)?;
    require_capability(
        capability_dependencies,
        CAP_BASIC_LAND_TYPE_FIXED,
        HANDLER_BASIC_LAND_TYPE_FIXED,
    )?;
    let map = require_exact_object(handler, BASIC_LAND_HANDLER_KEYS, HANDLER_BASIC_LAND_TYPE_FIXED)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_BASIC_LAND_TYPE_FIXED {
        return Err(err("handler_id mismatch for basic land type setting"));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(err("event mismatch for basic land type setting"));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;
    let setting = require_exact_object(
        &map["setting"],
        BASIC_LAND_SETTING_KEYS,
        "basic_land_type.setting",
    )?;
    let basic_types = exact_str_list(&setting["basic_types"], "setting.basic_types")?
        .into_iter()
        .map(BasicLandTypeKind::parse)
        .collect::<LoweringResult<Vec<_>>>()?;
    let scope = BasicLandTypeScope::parse(exact_str(&setting["scope"], "setting.scope")?)?;
    let spec = FixedBasicLandTypeSettingSpec {
        schema_version,
        basic_types,
        scope,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_attached_goad_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<AttachedGoadSpec> {
    require_v6(schema_version, HANDLER_ATTACHED_GOAD)?;
    require_battlefield_zone(active_zones, HANDLER_ATTACHED_GOAD)?;
    require_capability(capability_dependencies, CAP_ATTACHED_GOAD, HANDLER_ATTACHED_GOAD)?;
    let map = require_exact_object(handler, FRAG_HANDLER_KEYS, HANDLER_ATTACHED_GOAD)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_ATTACHED_GOAD {
        return Err(err("handler_id mismatch for attached_goad"));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(err("event mismatch for attached_goad"));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;
    let frag = require_exact_object(&map["fragment"], FRAGMENT_KEYS, "attached_goad.fragment")?;
    if exact_str(&frag["kind"], "fragment.kind")? != "attached_goad" {
        return Err(err("fragment.kind must be \"attached_goad\""));
    }
    let val = require_exact_object(
        &frag["value"],
        ATTACHED_GOAD_VALUE_KEYS,
        "attached_goad.value",
    )?;
    require_version_one(&val["schema_version"], "attached_goad.value.schema_version")?;
    let source_subtype = match exact_str(&val["source_subtype"], "value.source_subtype")? {
        "aura" => AttachedGoadSourceSubtype::Aura,
        "equipment" => AttachedGoadSourceSubtype::Equipment,
        other => return Err(err(format!("unsupported attached_goad source_subtype {other:?}"))),
    };
    let spec = AttachedGoadSpec {
        schema_version,
        source_subtype,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_landwalk_block_permission_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<LandwalkBlockPermissionSpec> {
    require_v6(schema_version, HANDLER_LANDWALK_BLOCK_PERMISSION)?;
    require_battlefield_zone(active_zones, HANDLER_LANDWALK_BLOCK_PERMISSION)?;
    require_capability(
        capability_dependencies,
        CAP_LANDWALK_BLOCK_PERMISSION,
        HANDLER_LANDWALK_BLOCK_PERMISSION,
    )?;
    let map = require_exact_object(handler, FRAG_HANDLER_KEYS, HANDLER_LANDWALK_BLOCK_PERMISSION)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_LANDWALK_BLOCK_PERMISSION {
        return Err(err("handler_id mismatch for landwalk_block_permission"));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(err("event mismatch for landwalk_block_permission"));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;
    let frag = require_exact_object(
        &map["fragment"],
        FRAGMENT_KEYS,
        "landwalk_block_permission.fragment",
    )?;
    if exact_str(&frag["kind"], "fragment.kind")? != "landwalk_block_permission" {
        return Err(err("fragment.kind must be \"landwalk_block_permission\""));
    }
    let val = require_exact_object(
        &frag["value"],
        LANDWALK_VALUE_KEYS,
        "landwalk_block_permission.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "landwalk_block_permission.value.schema_version",
    )?;
    let keyword = match &val["keyword"] {
        Value::Null => None,
        Value::String(raw) => Some(LandwalkKind::parse(raw)?),
        _ => return Err(err("landwalk_block_permission.value.keyword must be string or null")),
    };
    let scope = match exact_str(&val["scope"], "value.scope")? {
        "global" => LandwalkBlockScope::Global,
        "attached_blocker" => LandwalkBlockScope::AttachedBlocker,
        other => {
            return Err(err(format!(
                "unsupported landwalk_block_permission scope {other:?}"
            )));
        }
    };
    let spec = LandwalkBlockPermissionSpec {
        schema_version,
        keyword,
        scope,
    };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_public_state_attack_block_unless_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<PublicStateAttackBlockUnlessSpec> {
    require_v6(schema_version, TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS)?;
    require_battlefield_zone(active_zones, TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS)?;
    require_capability(
        capability_dependencies,
        CAP_PUBLIC_STATE_DECLARATION,
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
    )?;
    let map = require_exact_object(
        handler,
        FRAG_HANDLER_KEYS,
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
    )?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_DECLARATION_RESTRICTION {
        return Err(err("handler_id mismatch for declaration_restriction"));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_COMBAT_DECLARATION {
        return Err(err("event mismatch for declaration_restriction"));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;
    let frag = require_exact_object(
        &map["fragment"],
        FRAGMENT_KEYS,
        "declaration_restriction.fragment",
    )?;
    if exact_str(&frag["kind"], "fragment.kind")? != "declaration_restriction" {
        return Err(err("fragment.kind must be \"declaration_restriction\""));
    }
    let val = require_exact_object(
        &frag["value"],
        DECL_RESTRICTION_KEYS,
        "declaration_restriction.value",
    )?;
    if exact_str(&val["template_id"], "value.template_id")?
        != TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS
    {
        return Err(err("template_id mismatch"));
    }
    if exact_bool(&val["applies_when_condition"], "value.applies_when_condition")? {
        return Err(err("applies_when_condition must be false"));
    }
    if exact_u16(&val["count"], "value.count")? != 0 {
        return Err(err("count must be 0"));
    }
    if exact_bool(&val["includes_planeswalkers"], "value.includes_planeswalkers")? {
        return Err(err("includes_planeswalkers must be false"));
    }
    if !val["option_relation"].is_null() {
        return Err(err("option_relation must be null"));
    }
    if exact_str(&val["mode"], "value.mode")? != "prohibit" {
        return Err(err("mode must be \"prohibit\""));
    }
    if exact_str(&val["scope"], "value.scope")? != "self" {
        return Err(err("scope must be \"self\""));
    }
    require_empty_filter_envelope(&val["matching"], "value.matching")?;
    require_empty_filter_envelope(&val["opposing"], "value.opposing")?;
    require_empty_filter_envelope(&val["subject"], "value.subject")?;
    let declarations = exact_str_list(&val["declarations"], "value.declarations")?
        .into_iter()
        .map(|d| match d {
            "attack" => Ok(CombatDeclarationKind::Attack),
            "block" => Ok(CombatDeclarationKind::Block),
            other => Err(err(format!("unsupported declaration kind {other:?}"))),
        })
        .collect::<LoweringResult<Vec<_>>>()?;
    let condition = parse_public_state_condition(&val["condition"], "value.condition")?;
    let spec = PublicStateAttackBlockUnlessSpec {
        schema_version,
        declarations,
        condition,
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_psk_ability_fragment(value: &Value, label: &str) -> LoweringResult<PskAbilityFragmentSpec> {
    let map = require_exact_object(value, FRAGMENT_KEYS, label)?;
    let kind = exact_str(&map["kind"], &format!("{label}.kind"))?;
    match kind {
        "ward" => {
            let v = require_exact_object(&map["value"], WARD_FRAG_KEYS, &format!("{label}.value"))?;
            require_version_one(&v["schema_version"], &format!("{label}.value.schema_version"))?;
            Ok(PskAbilityFragmentSpec::Ward {
                generic_cost: exact_u32(&v["generic_cost"], &format!("{label}.value.generic_cost"))?,
            })
        }
        "protection" => {
            let v = require_exact_object(
                &map["value"],
                PROTECTION_FRAG_KEYS,
                &format!("{label}.value"),
            )?;
            require_version_one(&v["schema_version"], &format!("{label}.value.schema_version"))?;
            Ok(PskAbilityFragmentSpec::Protection {
                quality_kind: exact_nonempty_str(
                    &v["quality_kind"],
                    &format!("{label}.value.quality_kind"),
                )?
                .to_string(),
                quality: exact_nonempty_str(&v["quality"], &format!("{label}.value.quality"))?
                    .to_string(),
            })
        }
        "spell_cast_keyword_trigger" => {
            let v = require_exact_object(
                &map["value"],
                KEYWORD_TRIGGER_FRAG_KEYS,
                &format!("{label}.value"),
            )?;
            require_version_one(&v["schema_version"], &format!("{label}.value.schema_version"))?;
            Ok(PskAbilityFragmentSpec::SpellCastKeywordTrigger {
                keyword: exact_nonempty_str(&v["kind"], &format!("{label}.value.kind"))?.to_string(),
                amount: exact_u32(&v["amount"], &format!("{label}.value.amount"))?,
            })
        }
        "combat_keyword_trigger" => {
            let v = require_exact_object(
                &map["value"],
                KEYWORD_TRIGGER_FRAG_KEYS,
                &format!("{label}.value"),
            )?;
            require_version_one(&v["schema_version"], &format!("{label}.value.schema_version"))?;
            Ok(PskAbilityFragmentSpec::CombatKeywordTrigger {
                keyword: exact_nonempty_str(&v["kind"], &format!("{label}.value.kind"))?.to_string(),
                amount: exact_u32(&v["amount"], &format!("{label}.value.amount"))?,
            })
        }
        other => Err(err(format!("unsupported public-state ability fragment {other:?}"))),
    }
}

pub fn parse_public_state_keywords_v7_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<PublicStateKeywordsV7Spec> {
    require_v6(schema_version, HANDLER_PUBLIC_STATE_KEYWORDS)?;
    require_battlefield_zone(active_zones, HANDLER_PUBLIC_STATE_KEYWORDS)?;
    require_capability(
        capability_dependencies,
        CAP_PUBLIC_STATE_KEYWORDS,
        HANDLER_PUBLIC_STATE_KEYWORDS,
    )?;
    require_capability(
        capability_dependencies,
        CAP_FIXED_QUERY_KEYWORD_GRANT,
        HANDLER_PUBLIC_STATE_KEYWORDS,
    )?;
    let map = require_exact_object(handler, PSK_HANDLER_KEYS, HANDLER_PUBLIC_STATE_KEYWORDS)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != HANDLER_PUBLIC_STATE_KEYWORDS {
        return Err(err("handler_id mismatch for public-state-keywords"));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(err("event mismatch for public-state-keywords"));
    }
    if exact_u16(&map["schema_version"], "handler.schema_version")? != 7 {
        return Err(err("public-state-keywords handler schema_version must be 7"));
    }
    let t_map = require_exact_object(&map["target"], PSK_TARGET_KEYS, "handler.target")?;
    let target = match exact_str(&t_map["kind"], "target.kind")? {
        "source" => {
            if exact_bool(&t_map["exclude_source"], "target.exclude_source")?
                || !t_map["predicate"].is_null()
                || !t_map["target_controller"].is_null()
                || !exact_str_list(&t_map["types_all"], "target.types_all")?.is_empty()
            {
                return Err(err("invalid source target fields on public-state-keywords v7"));
            }
            PskTargetSpec::Source
        }
        "attached" => {
            if exact_bool(&t_map["exclude_source"], "target.exclude_source")?
                || !t_map["predicate"].is_null()
                || !t_map["target_controller"].is_null()
            {
                return Err(err("invalid attached target fields on public-state-keywords v7"));
            }
            let types_all = exact_str_list(&t_map["types_all"], "target.types_all")?
                .into_iter()
                .map(str::to_string)
                .collect::<Vec<_>>();
            if types_all.is_empty() {
                return Err(err("attached target requires non-empty types_all"));
            }
            PskTargetSpec::Attached { types_all }
        }
        "fixed_query" => {
            if !exact_str_list(&t_map["types_all"], "target.types_all")?.is_empty() {
                return Err(err("fixed_query target requires empty types_all"));
            }
            let target_controller =
                exact_nonempty_str(&t_map["target_controller"], "target.target_controller")?
                    .to_string();
            PskTargetSpec::FixedQuery {
                exclude_source: exact_bool(&t_map["exclude_source"], "target.exclude_source")?,
                target_controller,
                predicate: parse_query_map(&t_map["predicate"], "target.predicate")?,
            }
        }
        other => return Err(err(format!("unsupported public-state-keywords target kind {other:?}"))),
    };
    let source_condition =
        parse_public_state_condition(&map["source_condition"], "handler.source_condition")?;
    let m_map = require_exact_object(&map["modifier"], PSK_MODIFIER_KEYS, "handler.modifier")?;
    let add_abilities = exact_str_list(&m_map["add_abilities"], "modifier.add_abilities")?
        .into_iter()
        .map(str::to_string)
        .collect();
    let frags_raw = m_map["add_ability_fragments"]
        .as_array()
        .ok_or_else(|| err("modifier.add_ability_fragments must be an array"))?;
    let add_ability_fragments = frags_raw
        .iter()
        .enumerate()
        .map(|(i, f)| parse_psk_ability_fragment(f, &format!("modifier.add_ability_fragments[{i}]")))
        .collect::<LoweringResult<Vec<_>>>()?;
    let modifier = PskModifierSpec {
        add_abilities,
        add_ability_fragments,
        power: exact_i32(&m_map["power"], "modifier.power")?,
        toughness: exact_i32(&m_map["toughness"], "modifier.toughness")?,
    };
    let spec = PublicStateKeywordsV7Spec {
        schema_version,
        target,
        source_condition,
        modifier,
    };
    spec.validate()?;
    Ok(spec)
}

fn parse_unit_fragment_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
    expected_handler_id: &str,
    expected_cap: &str,
    expected_frag_kind: &str,
) -> LoweringResult<()> {
    require_v6(schema_version, expected_handler_id)?;
    require_battlefield_zone(active_zones, expected_handler_id)?;
    require_capability(capability_dependencies, expected_cap, expected_handler_id)?;
    let map = require_exact_object(handler, FRAG_HANDLER_KEYS, expected_handler_id)?;
    if exact_str(&map["handler_id"], "handler.handler_id")? != expected_handler_id {
        return Err(err(format!("handler_id mismatch for {expected_handler_id}")));
    }
    if exact_str(&map["event"], "handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(err(format!("event mismatch for {expected_handler_id}")));
    }
    require_version_one(&map["schema_version"], "handler.schema_version")?;
    let frag = require_exact_object(&map["fragment"], FRAGMENT_KEYS, "handler.fragment")?;
    if exact_str(&frag["kind"], "fragment.kind")? != expected_frag_kind {
        return Err(err(format!("fragment.kind must be {expected_frag_kind:?}")));
    }
    let val = require_exact_object(&frag["value"], VERSION_ONLY_KEYS, "fragment.value")?;
    require_version_one(&val["schema_version"], "fragment.value.schema_version")?;
    Ok(())
}

pub fn parse_enlist_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<EnlistSpec> {
    parse_unit_fragment_handler(
        schema_version,
        active_zones,
        capability_dependencies,
        handler,
        HANDLER_ENLIST,
        CAP_ENLIST,
        "enlist",
    )?;
    let spec = EnlistSpec { schema_version };
    spec.validate()?;
    Ok(spec)
}

pub fn parse_as_unblocked_assignment_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<AsUnblockedAssignmentSpec> {
    parse_unit_fragment_handler(
        schema_version,
        active_zones,
        capability_dependencies,
        handler,
        HANDLER_AS_UNBLOCKED_ASSIGNMENT,
        CAP_AS_UNBLOCKED_ASSIGNMENT,
        "as_unblocked_assignment",
    )?;
    let spec = AsUnblockedAssignmentSpec { schema_version };
    spec.validate()?;
    Ok(spec)
}

pub fn try_parse_characteristics_handler(
    schema_version: u16,
    active_zones: &[String],
    capability_dependencies: &[String],
    handler: &Value,
) -> LoweringResult<Option<W8StaticCombatTailSpec>> {
    let Some(hid) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    match hid {
        HANDLER_BASIC_LAND_TYPE_FIXED => parse_fixed_basic_land_type_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::FixedBasicLandTypeSetting(s))),
        HANDLER_ATTACHED_GOAD => parse_attached_goad_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::AttachedGoad(s))),
        HANDLER_LANDWALK_BLOCK_PERMISSION => parse_landwalk_block_permission_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::LandwalkBlockPermission(s))),
        HANDLER_PUBLIC_STATE_KEYWORDS => parse_public_state_keywords_v7_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::PublicStateKeywordsV7(s))),
        HANDLER_ENLIST => parse_enlist_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::Enlist(s))),
        HANDLER_AS_UNBLOCKED_ASSIGNMENT => parse_as_unblocked_assignment_handler(
            schema_version,
            active_zones,
            capability_dependencies,
            handler,
        )
        .map(|s| Some(W8StaticCombatTailSpec::AsUnblockedAssignment(s))),
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn bf() -> Vec<String> {
        vec!["battlefield".to_string()]
    }

    #[test]
    fn parses_basic_land_type_fixed_and_rejects_bad_scope_or_v5() {
        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_BASIC_LAND_TYPE_FIXED,
            "schema_version": 1,
            "setting": {
                "basic_types": ["forest", "mountain", "plains"],
                "scope": "attached_land"
            }
        });
        let caps = vec![CAP_BASIC_LAND_TYPE_FIXED.to_string()];
        let parsed = parse_fixed_basic_land_type_handler(6, &bf(), &caps, &handler)
            .expect("should parse Lush Growth shape");
        assert_eq!(parsed.basic_types.len(), 3);
        assert_eq!(parsed.scope, BasicLandTypeScope::AttachedLand);

        assert!(parse_fixed_basic_land_type_handler(5, &bf(), &caps, &handler).is_err());

        let mut dup = handler.clone();
        dup["setting"]["basic_types"] = json!(["island", "island"]);
        assert!(parse_fixed_basic_land_type_handler(6, &bf(), &caps, &dup).is_err());
    }

    #[test]
    fn parses_attached_goad_and_landwalk_block_permission() {
        let goad = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ATTACHED_GOAD,
            "schema_version": 1,
            "fragment": {
                "kind": "attached_goad",
                "value": { "schema_version": 1, "source_subtype": "equipment" }
            }
        });
        let g = parse_attached_goad_handler(6, &bf(), &[CAP_ATTACHED_GOAD.to_string()], &goad)
            .expect("should parse equipment attached goad");
        assert_eq!(g.source_subtype, AttachedGoadSourceSubtype::Equipment);

        let lw = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_LANDWALK_BLOCK_PERMISSION,
            "schema_version": 1,
            "fragment": {
                "kind": "landwalk_block_permission",
                "value": { "keyword": null, "schema_version": 1, "scope": "attached_blocker" }
            }
        });
        let p = parse_landwalk_block_permission_handler(
            6,
            &bf(),
            &[CAP_LANDWALK_BLOCK_PERMISSION.to_string()],
            &lw,
        )
        .expect("should parse Street Savvy shape");
        assert_eq!(p.keyword, None);
        assert_eq!(p.scope, LandwalkBlockScope::AttachedBlocker);
    }

    #[test]
    fn parses_public_state_attack_block_unless_v4_fact_and_rejects_non_empty_filter() {
        let empty = json!({
            "additional_stats": [], "colors_any": [], "colors_none": [],
            "enchanted": null, "goaded": null, "has_any_counter": null,
            "keywords_any": [], "keywords_none": [], "stat": null,
            "subtypes_any": [], "subtypes_none": [], "supertypes_any": [],
            "supertypes_none": [], "tapped": null, "token": null,
            "types_any": [], "types_none": []
        });
        let handler = json!({
            "event": "combat.declaration",
            "handler_id": HANDLER_DECLARATION_RESTRICTION,
            "schema_version": 1,
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": false,
                    "condition": {
                        "amount": 4,
                        "counter_name": null,
                        "fact": "controller_graveyard_distinct_card_types",
                        "fact_parameter": null,
                        "kind": "public_fact_at_least",
                        "predicate": null,
                        "quantity": null,
                        "schema_version": 4
                    },
                    "count": 0,
                    "declarations": ["attack", "block"],
                    "includes_planeswalkers": false,
                    "matching": empty,
                    "mode": "prohibit",
                    "opposing": empty,
                    "option_relation": null,
                    "scope": "self",
                    "subject": empty,
                    "template_id": TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS
                }
            }
        });
        let caps = vec![CAP_PUBLIC_STATE_DECLARATION.to_string()];
        let parsed = parse_public_state_attack_block_unless_handler(6, &bf(), &caps, &handler)
            .expect("should parse Patchwork Beastie shape");
        assert_eq!(parsed.declarations.len(), 2);

        let mut bad = handler.clone();
        bad["fragment"]["value"]["subject"]["types_any"] = json!(["creature"]);
        assert!(parse_public_state_attack_block_unless_handler(6, &bf(), &caps, &bad).is_err());
    }

    #[test]
    fn parses_public_state_keywords_v7_and_rejects_extra_keys() {
        let handler = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_PUBLIC_STATE_KEYWORDS,
            "schema_version": 7,
            "target": {
                "exclude_source": false,
                "kind": "attached",
                "predicate": null,
                "target_controller": null,
                "types_all": ["creature"]
            },
            "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "attached_matches_query",
                "predicate": {
                    "supertypes_all": ["legendary"],
                    "types_all": ["creature"],
                    "zones": ["battlefield"]
                },
                "quantity": null,
                "schema_version": 2
            },
            "modifier": {
                "add_abilities": ["Ward {1}"],
                "add_ability_fragments": [
                    { "kind": "ward", "value": { "generic_cost": 1, "schema_version": 1 } }
                ],
                "power": 1,
                "toughness": 1
            }
        });
        let caps = vec![
            CAP_PUBLIC_STATE_KEYWORDS.to_string(),
            CAP_FIXED_QUERY_KEYWORD_GRANT.to_string(),
        ];
        let parsed = parse_public_state_keywords_v7_handler(6, &bf(), &caps, &handler)
            .expect("should parse Combat Research shape");
        assert_eq!(parsed.modifier.power, 1);
        assert_eq!(parsed.modifier.add_ability_fragments.len(), 1);

        let mut bad = handler.clone();
        bad["extra"] = json!(true);
        assert!(parse_public_state_keywords_v7_handler(6, &bf(), &caps, &bad).is_err());
    }

    #[test]
    fn parses_enlist_and_as_unblocked_assignment_unit_handlers() {
        let enlist = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_ENLIST,
            "schema_version": 1,
            "fragment": { "kind": "enlist", "value": { "schema_version": 1 } }
        });
        assert!(parse_enlist_handler(6, &bf(), &[CAP_ENLIST.to_string()], &enlist).is_ok());
        assert!(parse_enlist_handler(5, &bf(), &[CAP_ENLIST.to_string()], &enlist).is_err());

        let unblocked = json!({
            "event": "characteristics.evaluate",
            "handler_id": HANDLER_AS_UNBLOCKED_ASSIGNMENT,
            "schema_version": 1,
            "fragment": { "kind": "as_unblocked_assignment", "value": { "schema_version": 1 } }
        });
        assert!(
            parse_as_unblocked_assignment_handler(
                6,
                &bf(),
                &[CAP_AS_UNBLOCKED_ASSIGNMENT.to_string()],
                &unblocked
            )
            .is_ok()
        );
        let mut bad = unblocked.clone();
        bad["fragment"]["value"]["extra"] = json!(1);
        assert!(
            parse_as_unblocked_assignment_handler(
                6,
                &bf(),
                &[CAP_AS_UNBLOCKED_ASSIGNMENT.to_string()],
                &bad
            )
            .is_err()
        );
    }
}
