//! W8_HOOKLIST:
//! Additive Wave 8E submodule for extended `reanimate` and linked-aura reanimation specs.
//! Covers 66 corpus occurrences (61+ commander-legal) mined from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_reanimate_ext;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/w9_reanimate_gy.rs`
//!    (and `rust/rules-runtime/src/game/lowering/instructions.rs` fallback dispatch):
//!    - `reanimate` with `followup` (sv=4/5/8/20/66/107/108/109 — 22 total, 20 cmd):
//!      call `w8_reanimate_ext::parse_reanimate_ext(map, ctx.schema_version)` once
//!      `Operation::Reanimate` / `ReanimateTargets` gain delayed departure/haste/power-boost,
//!      top-of-graveyard selection, and entry-grant wrappers.
//!    - `reanimate` with `$context.card` + `expected_zone_change_counter` (sv=2 — 21 total, 21 cmd):
//!      call `w8_reanimate_ext::parse_context_card_lki(map, ctx.schema_version)` once
//!      `Operation::Reanimate` gains LKI zone-change-counter binding (`transformed_entry` optional).
//!    - `reanimate` with `death_enchantment_return_version` (sv=2, v1 — 6 total, 5 cmd):
//!      call `w8_reanimate_ext::parse_death_enchantment_return(map, ctx.schema_version)` once
//!      return-as-enchantment flag lands on `Operation::Reanimate`.
//!    - `reanimate` with `attachment_return` (sv=7, nested v1/v2 — 8 total, 8 cmd) or
//!      `attached_death_reattachment_version` (v1 — 1 total, 1 cmd):
//!      call `w8_reanimate_ext::parse_attachment_return(map, ctx.schema_version)` or
//!      `w8_reanimate_ext::parse_attached_death_reattachment(map, ctx.schema_version)`.
//!    - `prepare_graveyard_creature_aura` (1 cmd: Animate Dead) and
//!      `reanimate_attached_creature_aura` (2 cmd: Animate Dead, Necromancy):
//!      call `w8_reanimate_ext::parse_linked_aura_reanimate_op(map, ctx.schema_version)`.
//!
//! 3. Observed corpus breakdown (exact mined shapes):
//!    - `followup` (22 nodes; 20 commander-legal):
//!      * sv=4 (9 cmd): Puppeteer Clique, Greasefang, Okiba Boss, Balduvian Atrocity,
//!        Dawn of the Dead, Goryo's Vengeance, Macabre Mockery
//!      * sv=5 (3 cmd): Moira and Teshar, Whip of Erebos, Gruesome Encore
//!      * sv=8 (1 cmd): Footsteps of the Goryo
//!      * sv=20 (2 cmd): Corpse Dance, Shallow Grave (`selection: controller_graveyard_top_creature`)
//!      * sv=66 (1 cmd): Rydia, Summoner of Mist (entry counter + haste until end of turn)
//!      * sv=107 (3 cmd, 1 non-cmd): Fated Return, Liliana, Waker of the Dead Emblem, Grave Upheaval
//!      * sv=108 (1 cmd): Return Upon the Tide (token bonus)
//!      * sv=109 (1 cmd): Excava, the Risen Past (base stats + finality + keyword + subtype)
//!    - `$context.card` + `expected_zone_change_counter` LKI (21 cmd):
//!      * Demonic Gifts, False Demise, Supernatural Stamina, Undying Malice, Unholy Indenture,
//!        Ojer Taq, Deepest Foundation // Temple of Civilization (`transformed_entry: true`)
//!    - `death_enchantment_return_version` (6 total; 5 cmd):
//!      * Enduring Vitality, Enduring Friendship, Enduring Innocence, Enduring Tenacity,
//!        Enduring Curiosity, Enduring Courage
//!    - `attachment_return` (8 cmd):
//!      * Endless Evil, Nurgle's Rot (v2 immediate any), Ghoulish Impetus (v1 next_end_step any),
//!        Journey to Eternity // Atzal, Cave of Eternity (v1 immediate any transformed=true),
//!        Screams from Within (v1 immediate controller)
//!    - `attached_death_reattachment_version` (1 cmd):
//!      * Gift of Immortality
//!    - Linked graveyard aura ops (3 cmd):
//!      * Animate Dead (`prepare_graveyard_creature_aura`, `reanimate_attached_creature_aura`)
//!      * Necromancy (`reanimate_attached_creature_aura` with `linked_enchantment_entry_version: 1`)
//!    - Note on Dance of the Dead:
//!      * Currently blocked upstream on `static:front:n1` (`ability.static.enchant.typed.v2`),
//!        with no literal `reanimate` instruction emitted in its enriched program.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    exact_bool, exact_i32, exact_nonempty_str, exact_str, exact_u32, exact_u64, LoweringError,
    LoweringResult,
};
use super::quantities::lower_counter_kind;
use crate::game::artifacts::instruction::CounterKind;

/// Exact sentinel strings referenced by extended `reanimate` instructions.
pub const REF_TARGET_0: &str = "$target.0";
pub const REF_CONTROLLER: &str = "$controller";
pub const REF_CONTEXT_CARD: &str = "$context.card";
pub const REF_CONTEXT_OWNER: &str = "$context.owner";
pub const REF_CONTEXT_ZCC: &str = "$context.card_zone_change_counter";
pub const REF_STACK: &str = "$stack";
pub const REF_CARD: &str = "$card";
pub const REF_SOURCE: &str = "$source";
pub const REF_CONTEXT_OBJECT_IDENTITY: &str = "$context.card_object_identity";
pub const REF_ATTACHMENT_DEPARTURE_SOURCE: &str = "$attachment_departure.source";
pub const REF_CONTEXT_ATTACHMENT_DEPARTURE_SOURCE: &str = "$context.attachment_departure_source";
pub const REF_CONTEXT_DEATH_BATTLEFIELD_ARRIVALS: &str = "$context.death_battlefield_arrivals";

pub const EVENT_CODE_AURA_LINKED_GY_RETURN: &str = "aura.linked_graveyard_return";
pub const LINK_ANNOTATION_GY_AURA_CREATURE: &str = "linked_graveyard_aura_creature";

/// Exact key sets for strict JSON validation.
const FOLLOWUP_TARGET_KEYS: &[&str] = &[
    "card",
    "controller",
    "followup",
    "op",
    "schema_version",
    "tapped",
];
const FOLLOWUP_TOP_CREATURE_KEYS: &[&str] = &[
    "controller",
    "followup",
    "op",
    "schema_version",
    "selection",
    "tapped",
];
const FU_SV4_KEYS: &[&str] = &["departure", "end_step", "haste_duration", "power_boost"];
const FU_SV5_KEYS: &[&str] = &[
    "departure",
    "end_step",
    "exile_on_leave",
    "haste_duration",
    "power_boost",
];
const FU_SV8_KEYS: &[&str] = &["departure", "end_step"];
const FU_SV66_KEYS: &[&str] = &["entry_counter", "haste_duration"];
const FU_SV107_KEYS: &[&str] = &["quality"];
const FU_SV108_KEYS: &[&str] = &["count", "subtype", "tokens"];
const FU_SV109_KEYS: &[&str] = &["base_stats", "entry_counter", "keyword", "subtype"];
const ENTRY_COUNTER_OBJ_KEYS: &[&str] = &["amount", "counter_name"];

const CTX_CARD_LKI_KEYS: &[&str] = &[
    "card",
    "controller",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
];
const CTX_CARD_LKI_TRANSFORMED_KEYS: &[&str] = &[
    "card",
    "controller",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
    "transformed_entry",
];
const DEATH_ENCHANTMENT_RETURN_KEYS: &[&str] = &[
    "card",
    "controller",
    "death_enchantment_return_version",
    "entry_counter",
    "expected_zone_change_counter",
    "op",
    "schema_version",
    "source",
    "tapped",
];

const ATTACHMENT_RETURN_KEYS: &[&str] = &[
    "attachment_return",
    "op",
    "phase",
    "schema_version",
    "source",
];
const ATTACHMENT_RETURN_INNER_KEYS: &[&str] = &[
    "graveyard_scope",
    "schema_version",
    "timing",
    "transformed",
];
const ATTACHED_DEATH_REATTACHMENT_KEYS: &[&str] = &[
    "arrivals",
    "attached_death_reattachment_version",
    "aura",
    "op",
    "stage",
];

const PREPARE_GY_AURA_KEYS: &[&str] = &["aura", "card", "op"];
const REANIMATE_ATTACHED_AURA_KEYS: &[&str] = &[
    "aura",
    "aura_incarnation",
    "event_code",
    "link_annotation",
    "op",
];
const REANIMATE_ATTACHED_AURA_LINKED_KEYS: &[&str] = &[
    "aura",
    "aura_incarnation",
    "card",
    "linked_enchantment_entry_version",
    "op",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= 6 (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_sentinel(value: &Value, expected: &str, label: &str) -> LoweringResult<()> {
    let got = exact_str(value, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label} must be `{expected}` (got `{got}`)"
        )));
    }
    Ok(())
}

/// Top-level strict typed representation of all Wave 8E extended reanimation instructions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateExtSpec {
    Followup(ReanimateFollowupInst),
    ContextCardLki(ContextCardLkiSpec),
    DeathEnchantmentReturn(DeathEnchantmentReturnSpec),
    AttachmentReturn(AttachmentReturnSpec),
    AttachedDeathReattachment(AttachedDeathReattachmentSpec),
    PrepareGraveyardCreatureAura(PrepareGraveyardCreatureAuraSpec),
    ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec),
}

/// Delayed departure action scheduled by `reanimate.followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateDeparture {
    Exile,
    Bounce,
    Sacrifice,
}

/// End-step timing for delayed departure triggers in `reanimate.followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateEndStep {
    Next,
    ControllersNext,
}

/// Duration of granted haste in `reanimate.followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateHasteDuration {
    ZoneObject,
    UntilEndOfTurn,
}

/// Target/selection mode for `reanimate` with `followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateFollowupTarget {
    /// `"card": "$target.0"`.
    Target0,
    /// `"selection": "controller_graveyard_top_creature"` (sv=20: Corpse Dance, Shallow Grave).
    ControllerGraveyardTopCreature,
}

/// Named entry counter payload (`{ "amount": N, "counter_name": "..." }`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct ReanimateEntryCounterSpec {
    pub amount: u32,
    pub counter_name: String,
    pub counter_kind: CounterKind,
}

/// Qualitative followup flag for `schema_version = 107`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateFollowupQuality {
    Haste,
    IndestructibleOwnTurnScry,
}

/// Strict payload for `reanimate.followup` across all mined schema versions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateFollowupPayload {
    /// `schema_version = 4` or `20`.
    DelayedDepartureAndHaste {
        departure: ReanimateDeparture,
        end_step: ReanimateEndStep,
        haste_duration: ReanimateHasteDuration,
        power_boost: i32,
    },
    /// `schema_version = 5` (adds `exile_on_leave`).
    DelayedDepartureWithLeaveExile {
        departure: ReanimateDeparture,
        end_step: ReanimateEndStep,
        exile_on_leave: bool,
        haste_duration: ReanimateHasteDuration,
        power_boost: i32,
    },
    /// `schema_version = 8` (Footsteps of the Goryo).
    DelayedDepartureOnly {
        departure: ReanimateDeparture,
        end_step: ReanimateEndStep,
    },
    /// `schema_version = 66` (Rydia, Summoner of Mist).
    EntryCounterAndHaste {
        entry_counter: ReanimateEntryCounterSpec,
        haste_duration: ReanimateHasteDuration,
    },
    /// `schema_version = 107` (Fated Return, Grave Upheaval, Liliana emblem).
    Quality(ReanimateFollowupQuality),
    /// `schema_version = 108` (Return Upon the Tide).
    SubtypeBonusTokens {
        count: u32,
        subtype: String,
        tokens: String,
    },
    /// `schema_version = 109` (Excava, the Risen Past).
    SpiritTransformOverride {
        base_power: i32,
        base_toughness: i32,
        entry_counter: ReanimateEntryCounterSpec,
        keyword: String,
        subtype: String,
    },
}

/// Strict parsed `reanimate` instruction carrying a `followup` clause.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct ReanimateFollowupInst {
    pub inner_schema_version: u16,
    pub target: ReanimateFollowupTarget,
    pub tapped: bool,
    pub followup: ReanimateFollowupPayload,
}

/// Controller target for `$context.card` LKI return instructions.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ContextCardController {
    ContextOwner,
    Controller,
}

/// Strict entry counter field on `$context.card` LKI `reanimate` (`null` or `"+1/+1"`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ContextEntryCounter {
    None,
    Named(CounterKind),
}

/// Strict parsed `reanimate` instruction bound to `$context.card` + `$context.card_zone_change_counter`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct ContextCardLkiSpec {
    pub inner_schema_version: u16,
    pub controller: ContextCardController,
    pub entry_counter: ContextEntryCounter,
    pub tapped: bool,
    pub transformed_entry: bool,
}

/// Strict parsed `reanimate` instruction carrying `death_enchantment_return_version = 1`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct DeathEnchantmentReturnSpec {
    pub version: u32,
    pub inner_schema_version: u16,
    pub controller: ContextCardController,
    pub entry_counter: ContextEntryCounter,
    pub tapped: bool,
}

/// Graveyard scope for `attachment_return`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum AttachmentReturnGraveyardScope {
    Any,
    Controller,
}

/// Timing for `attachment_return`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum AttachmentReturnTiming {
    Immediate,
    NextEndStep,
}

/// Strict parsed `reanimate` instruction carrying `attachment_return` (`schema_version = 7`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct AttachmentReturnSpec {
    pub inner_schema_version: u16,
    pub nested_schema_version: u16,
    pub graveyard_scope: AttachmentReturnGraveyardScope,
    pub timing: AttachmentReturnTiming,
    pub transformed: bool,
}

/// Strict parsed `reanimate` instruction carrying `attached_death_reattachment_version = 1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct AttachedDeathReattachmentSpec {
    pub version: u32,
    pub stage_creature: bool,
}

/// Strict parsed `prepare_graveyard_creature_aura` (Animate Dead).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct PrepareGraveyardCreatureAuraSpec;

/// Variant of `reanimate_attached_creature_aura`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ReanimateAttachedCreatureAuraKind {
    /// Animate Dead trigger form (`event_code`, `link_annotation`).
    TriggeredLinkedReturn,
    /// Necromancy form (`card: "$target.0"`, `linked_enchantment_entry_version: 1`).
    LinkedEnchantmentEntry { version: u32 },
}

/// Strict parsed `reanimate_attached_creature_aura`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct ReanimateAttachedCreatureAuraSpec {
    pub kind: ReanimateAttachedCreatureAuraKind,
}

fn parse_departure(value: &Value, label: &str) -> LoweringResult<ReanimateDeparture> {
    match exact_str(value, label)? {
        "exile" => Ok(ReanimateDeparture::Exile),
        "bounce" => Ok(ReanimateDeparture::Bounce),
        "sacrifice" => Ok(ReanimateDeparture::Sacrifice),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported departure `{other}`"
        ))),
    }
}

fn parse_end_step(value: &Value, label: &str) -> LoweringResult<ReanimateEndStep> {
    match exact_str(value, label)? {
        "next" => Ok(ReanimateEndStep::Next),
        "controllers_next" => Ok(ReanimateEndStep::ControllersNext),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported end_step `{other}`"
        ))),
    }
}

fn parse_haste_duration(value: &Value, label: &str) -> LoweringResult<ReanimateHasteDuration> {
    match exact_str(value, label)? {
        "zone_object" => Ok(ReanimateHasteDuration::ZoneObject),
        "until_end_of_turn" => Ok(ReanimateHasteDuration::UntilEndOfTurn),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported haste_duration `{other}`"
        ))),
    }
}

fn parse_entry_counter_obj(
    value: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<ReanimateEntryCounterSpec> {
    let map = require_obj(value, label)?;
    if !has_exact_keys(map, ENTRY_COUNTER_OBJ_KEYS) {
        return Err(LoweringError::native(format!(
            "{label} must have exact keys {ENTRY_COUNTER_OBJ_KEYS:?}"
        )));
    }
    let amount = exact_u32(&map["amount"], &format!("{label}.amount"))?;
    if amount == 0 {
        return Err(LoweringError::native(format!(
            "{label}.amount must be positive"
        )));
    }
    let counter_name = exact_nonempty_str(&map["counter_name"], &format!("{label}.counter_name"))?;
    let counter_kind = lower_counter_kind(counter_name, schema_version)?;
    Ok(ReanimateEntryCounterSpec {
        amount,
        counter_name: counter_name.to_owned(),
        counter_kind,
    })
}

fn parse_context_controller(value: &Value, label: &str) -> LoweringResult<ContextCardController> {
    match exact_str(value, label)? {
        REF_CONTEXT_OWNER => Ok(ContextCardController::ContextOwner),
        REF_CONTROLLER => Ok(ContextCardController::Controller),
        other => Err(LoweringError::native(format!(
            "{label} must be `$context.owner` or `$controller` (got `{other}`)"
        ))),
    }
}

fn parse_context_entry_counter(
    value: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<ContextEntryCounter> {
    if value.is_null() {
        return Ok(ContextEntryCounter::None);
    }
    let name = exact_nonempty_str(value, label)?;
    let kind = lower_counter_kind(name, schema_version)?;
    Ok(ContextEntryCounter::Named(kind))
}

fn parse_inner_sv(value: &Value, label: &str) -> LoweringResult<u16> {
    let raw = exact_u64(value, label)?;
    u16::try_from(raw).map_err(|_| LoweringError::native(format!("{label} exceeds u16 range")))
}

/// Strictly parse a `reanimate` instruction carrying a `followup` field.
pub fn parse_reanimate_followup(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ReanimateFollowupInst> {
    require_v6(schema_version, "reanimate.followup")?;
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["controller"], REF_CONTROLLER, "reanimate.controller")?;

    let target = if has_exact_keys(map, FOLLOWUP_TARGET_KEYS) {
        require_sentinel(&map["card"], REF_TARGET_0, "reanimate.card")?;
        ReanimateFollowupTarget::Target0
    } else if has_exact_keys(map, FOLLOWUP_TOP_CREATURE_KEYS) {
        require_sentinel(
            &map["selection"],
            "controller_graveyard_top_creature",
            "reanimate.selection",
        )?;
        ReanimateFollowupTarget::ControllerGraveyardTopCreature
    } else {
        return Err(LoweringError::native(
            "reanimate.followup instruction keys do not match target or top-creature shape",
        ));
    };

    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
    let fu = require_obj(&map["followup"], "reanimate.followup")?;

    let followup = match inner_sv {
        4 | 20 => {
            if inner_sv == 20 && target != ReanimateFollowupTarget::ControllerGraveyardTopCreature {
                return Err(LoweringError::native(
                    "reanimate.followup schema_version 20 requires selection `controller_graveyard_top_creature`",
                ));
            }
            if !has_exact_keys(fu, FU_SV4_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv={inner_sv} must have exact keys {FU_SV4_KEYS:?}"
                )));
            }
            let power_boost = exact_i32(&fu["power_boost"], "reanimate.followup.power_boost")?;
            if power_boost < 0 {
                return Err(LoweringError::native(
                    "reanimate.followup.power_boost must be non-negative",
                ));
            }
            ReanimateFollowupPayload::DelayedDepartureAndHaste {
                departure: parse_departure(&fu["departure"], "reanimate.followup.departure")?,
                end_step: parse_end_step(&fu["end_step"], "reanimate.followup.end_step")?,
                haste_duration: parse_haste_duration(
                    &fu["haste_duration"],
                    "reanimate.followup.haste_duration",
                )?,
                power_boost,
            }
        }
        5 => {
            if !has_exact_keys(fu, FU_SV5_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=5 must have exact keys {FU_SV5_KEYS:?}"
                )));
            }
            let power_boost = exact_i32(&fu["power_boost"], "reanimate.followup.power_boost")?;
            if power_boost < 0 {
                return Err(LoweringError::native(
                    "reanimate.followup.power_boost must be non-negative",
                ));
            }
            ReanimateFollowupPayload::DelayedDepartureWithLeaveExile {
                departure: parse_departure(&fu["departure"], "reanimate.followup.departure")?,
                end_step: parse_end_step(&fu["end_step"], "reanimate.followup.end_step")?,
                exile_on_leave: exact_bool(
                    &fu["exile_on_leave"],
                    "reanimate.followup.exile_on_leave",
                )?,
                haste_duration: parse_haste_duration(
                    &fu["haste_duration"],
                    "reanimate.followup.haste_duration",
                )?,
                power_boost,
            }
        }
        8 => {
            if !has_exact_keys(fu, FU_SV8_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=8 must have exact keys {FU_SV8_KEYS:?}"
                )));
            }
            ReanimateFollowupPayload::DelayedDepartureOnly {
                departure: parse_departure(&fu["departure"], "reanimate.followup.departure")?,
                end_step: parse_end_step(&fu["end_step"], "reanimate.followup.end_step")?,
            }
        }
        66 => {
            if !has_exact_keys(fu, FU_SV66_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=66 must have exact keys {FU_SV66_KEYS:?}"
                )));
            }
            ReanimateFollowupPayload::EntryCounterAndHaste {
                entry_counter: parse_entry_counter_obj(
                    &fu["entry_counter"],
                    schema_version,
                    "reanimate.followup.entry_counter",
                )?,
                haste_duration: parse_haste_duration(
                    &fu["haste_duration"],
                    "reanimate.followup.haste_duration",
                )?,
            }
        }
        107 => {
            if !has_exact_keys(fu, FU_SV107_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=107 must have exact keys {FU_SV107_KEYS:?}"
                )));
            }
            let quality = match exact_str(&fu["quality"], "reanimate.followup.quality")? {
                "haste" => ReanimateFollowupQuality::Haste,
                "indestructible_own_turn_scry" => {
                    ReanimateFollowupQuality::IndestructibleOwnTurnScry
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "reanimate.followup.quality has unsupported value `{other}`"
                    )));
                }
            };
            ReanimateFollowupPayload::Quality(quality)
        }
        108 => {
            if !has_exact_keys(fu, FU_SV108_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=108 must have exact keys {FU_SV108_KEYS:?}"
                )));
            }
            let count = exact_u32(&fu["count"], "reanimate.followup.count")?;
            if count == 0 {
                return Err(LoweringError::native(
                    "reanimate.followup.count must be positive",
                ));
            }
            let subtype = exact_nonempty_str(&fu["subtype"], "reanimate.followup.subtype")?;
            let tokens = exact_nonempty_str(&fu["tokens"], "reanimate.followup.tokens")?;
            ReanimateFollowupPayload::SubtypeBonusTokens {
                count,
                subtype: subtype.to_owned(),
                tokens: tokens.to_owned(),
            }
        }
        109 => {
            if !has_exact_keys(fu, FU_SV109_KEYS) {
                return Err(LoweringError::native(format!(
                    "reanimate.followup sv=109 must have exact keys {FU_SV109_KEYS:?}"
                )));
            }
            let stats = fu["base_stats"]
                .as_array()
                .ok_or_else(|| LoweringError::native("reanimate.followup.base_stats must be a 2-element array"))?;
            if stats.len() != 2 {
                return Err(LoweringError::native(
                    "reanimate.followup.base_stats must have exactly 2 elements",
                ));
            }
            let base_power = exact_i32(&stats[0], "reanimate.followup.base_stats[0]")?;
            let base_toughness = exact_i32(&stats[1], "reanimate.followup.base_stats[1]")?;
            if base_power < 0 || base_toughness < 0 {
                return Err(LoweringError::native(
                    "reanimate.followup.base_stats values must be non-negative",
                ));
            }
            let entry_counter = parse_entry_counter_obj(
                &fu["entry_counter"],
                schema_version,
                "reanimate.followup.entry_counter",
            )?;
            let keyword = exact_nonempty_str(&fu["keyword"], "reanimate.followup.keyword")?;
            let subtype = exact_nonempty_str(&fu["subtype"], "reanimate.followup.subtype")?;
            ReanimateFollowupPayload::SpiritTransformOverride {
                base_power,
                base_toughness,
                entry_counter,
                keyword: keyword.to_owned(),
                subtype: subtype.to_owned(),
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported reanimate.followup schema_version {other}"
            )));
        }
    };

    Ok(ReanimateFollowupInst {
        inner_schema_version: inner_sv,
        target,
        tapped,
        followup,
    })
}

/// Strictly parse a `$context.card` LKI `reanimate` instruction.
pub fn parse_context_card_lki(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ContextCardLkiSpec> {
    require_v6(schema_version, "reanimate.$context.card")?;
    let has_transformed = if has_exact_keys(map, CTX_CARD_LKI_KEYS) {
        false
    } else if has_exact_keys(map, CTX_CARD_LKI_TRANSFORMED_KEYS) {
        true
    } else {
        return Err(LoweringError::native(
            "reanimate.$context.card instruction keys do not match expected LKI shape",
        ));
    };

    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["card"], REF_CONTEXT_CARD, "reanimate.card")?;
    require_sentinel(
        &map["expected_zone_change_counter"],
        REF_CONTEXT_ZCC,
        "reanimate.expected_zone_change_counter",
    )?;
    require_sentinel(&map["source"], REF_STACK, "reanimate.source")?;

    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 2 {
        return Err(LoweringError::native(format!(
            "reanimate.$context.card requires schema_version 2 (got {inner_sv})"
        )));
    }
    let controller = parse_context_controller(&map["controller"], "reanimate.controller")?;
    let entry_counter = parse_context_entry_counter(
        &map["entry_counter"],
        schema_version,
        "reanimate.entry_counter",
    )?;
    let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
    let transformed_entry = if has_transformed {
        exact_bool(&map["transformed_entry"], "reanimate.transformed_entry")?
    } else {
        false
    };

    Ok(ContextCardLkiSpec {
        inner_schema_version: inner_sv,
        controller,
        entry_counter,
        tapped,
        transformed_entry,
    })
}

/// Strictly parse a `death_enchantment_return_version` `reanimate` instruction.
pub fn parse_death_enchantment_return(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<DeathEnchantmentReturnSpec> {
    require_v6(schema_version, "reanimate.death_enchantment_return_version")?;
    if !has_exact_keys(map, DEATH_ENCHANTMENT_RETURN_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.death_enchantment_return_version must have exact keys {DEATH_ENCHANTMENT_RETURN_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["card"], REF_CONTEXT_CARD, "reanimate.card")?;
    require_sentinel(
        &map["expected_zone_change_counter"],
        REF_CONTEXT_ZCC,
        "reanimate.expected_zone_change_counter",
    )?;
    require_sentinel(&map["source"], REF_STACK, "reanimate.source")?;

    let version = exact_u32(
        &map["death_enchantment_return_version"],
        "reanimate.death_enchantment_return_version",
    )?;
    if version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported death_enchantment_return_version {version} (expected 1)"
        )));
    }
    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 2 {
        return Err(LoweringError::native(format!(
            "reanimate.death_enchantment_return_version requires schema_version 2 (got {inner_sv})"
        )));
    }
    let controller = parse_context_controller(&map["controller"], "reanimate.controller")?;
    let entry_counter = parse_context_entry_counter(
        &map["entry_counter"],
        schema_version,
        "reanimate.entry_counter",
    )?;
    let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;

    Ok(DeathEnchantmentReturnSpec {
        version,
        inner_schema_version: inner_sv,
        controller,
        entry_counter,
        tapped,
    })
}

/// Strictly parse an `attachment_return` `reanimate` instruction (`schema_version = 7`).
pub fn parse_attachment_return(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AttachmentReturnSpec> {
    require_v6(schema_version, "reanimate.attachment_return")?;
    if !has_exact_keys(map, ATTACHMENT_RETURN_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return must have exact keys {ATTACHMENT_RETURN_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["phase"], "start", "reanimate.phase")?;
    require_sentinel(
        &map["source"],
        REF_ATTACHMENT_DEPARTURE_SOURCE,
        "reanimate.source",
    )?;
    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 7 {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return requires schema_version 7 (got {inner_sv})"
        )));
    }
    let nested = require_obj(&map["attachment_return"], "reanimate.attachment_return")?;
    if !has_exact_keys(nested, ATTACHMENT_RETURN_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return payload must have exact keys {ATTACHMENT_RETURN_INNER_KEYS:?}"
        )));
    }
    let nested_sv = parse_inner_sv(
        &nested["schema_version"],
        "reanimate.attachment_return.schema_version",
    )?;
    if nested_sv != 1 && nested_sv != 2 {
        return Err(LoweringError::native(format!(
            "unsupported reanimate.attachment_return.schema_version {nested_sv} (expected 1 or 2)"
        )));
    }
    let graveyard_scope = match exact_str(
        &nested["graveyard_scope"],
        "reanimate.attachment_return.graveyard_scope",
    )? {
        "any" => AttachmentReturnGraveyardScope::Any,
        "controller" => AttachmentReturnGraveyardScope::Controller,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported attachment_return.graveyard_scope `{other}`"
            )));
        }
    };
    let timing = match exact_str(&nested["timing"], "reanimate.attachment_return.timing")? {
        "immediate" => AttachmentReturnTiming::Immediate,
        "next_end_step" => AttachmentReturnTiming::NextEndStep,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported attachment_return.timing `{other}`"
            )));
        }
    };
    let transformed = exact_bool(
        &nested["transformed"],
        "reanimate.attachment_return.transformed",
    )?;

    Ok(AttachmentReturnSpec {
        inner_schema_version: inner_sv,
        nested_schema_version: nested_sv,
        graveyard_scope,
        timing,
        transformed,
    })
}

/// Strictly parse an `attached_death_reattachment_version` `reanimate` instruction (Gift of Immortality).
pub fn parse_attached_death_reattachment(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AttachedDeathReattachmentSpec> {
    require_v6(
        schema_version,
        "reanimate.attached_death_reattachment_version",
    )?;
    if !has_exact_keys(map, ATTACHED_DEATH_REATTACHMENT_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attached_death_reattachment_version must have exact keys {ATTACHED_DEATH_REATTACHMENT_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(
        &map["arrivals"],
        REF_CONTEXT_DEATH_BATTLEFIELD_ARRIVALS,
        "reanimate.arrivals",
    )?;
    require_sentinel(
        &map["aura"],
        REF_CONTEXT_ATTACHMENT_DEPARTURE_SOURCE,
        "reanimate.aura",
    )?;
    require_sentinel(&map["stage"], "creature", "reanimate.stage")?;
    let version = exact_u32(
        &map["attached_death_reattachment_version"],
        "reanimate.attached_death_reattachment_version",
    )?;
    if version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported attached_death_reattachment_version {version} (expected 1)"
        )));
    }
    Ok(AttachedDeathReattachmentSpec {
        version,
        stage_creature: true,
    })
}

/// Strictly parse `prepare_graveyard_creature_aura` or `reanimate_attached_creature_aura`.
pub fn parse_linked_aura_reanimate_op(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ReanimateExtSpec> {
    require_v6(schema_version, "linked_aura_reanimate_op")?;
    let op = exact_str(&map["op"], "op")?;
    match op {
        "prepare_graveyard_creature_aura" => {
            if !has_exact_keys(map, PREPARE_GY_AURA_KEYS) {
                return Err(LoweringError::native(format!(
                    "prepare_graveyard_creature_aura must have exact keys {PREPARE_GY_AURA_KEYS:?}"
                )));
            }
            require_sentinel(&map["aura"], REF_CARD, "prepare_graveyard_creature_aura.aura")?;
            require_sentinel(
                &map["card"],
                REF_TARGET_0,
                "prepare_graveyard_creature_aura.card",
            )?;
            Ok(ReanimateExtSpec::PrepareGraveyardCreatureAura(
                PrepareGraveyardCreatureAuraSpec,
            ))
        }
        "reanimate_attached_creature_aura" => {
            if has_exact_keys(map, REANIMATE_ATTACHED_AURA_KEYS) {
                require_sentinel(
                    &map["aura"],
                    REF_SOURCE,
                    "reanimate_attached_creature_aura.aura",
                )?;
                require_sentinel(
                    &map["aura_incarnation"],
                    REF_CONTEXT_OBJECT_IDENTITY,
                    "reanimate_attached_creature_aura.aura_incarnation",
                )?;
                require_sentinel(
                    &map["event_code"],
                    EVENT_CODE_AURA_LINKED_GY_RETURN,
                    "reanimate_attached_creature_aura.event_code",
                )?;
                require_sentinel(
                    &map["link_annotation"],
                    LINK_ANNOTATION_GY_AURA_CREATURE,
                    "reanimate_attached_creature_aura.link_annotation",
                )?;
                Ok(ReanimateExtSpec::ReanimateAttachedCreatureAura(
                    ReanimateAttachedCreatureAuraSpec {
                        kind: ReanimateAttachedCreatureAuraKind::TriggeredLinkedReturn,
                    },
                ))
            } else if has_exact_keys(map, REANIMATE_ATTACHED_AURA_LINKED_KEYS) {
                require_sentinel(
                    &map["aura"],
                    REF_SOURCE,
                    "reanimate_attached_creature_aura.aura",
                )?;
                require_sentinel(
                    &map["aura_incarnation"],
                    REF_CONTEXT_OBJECT_IDENTITY,
                    "reanimate_attached_creature_aura.aura_incarnation",
                )?;
                require_sentinel(
                    &map["card"],
                    REF_TARGET_0,
                    "reanimate_attached_creature_aura.card",
                )?;
                let version = exact_u32(
                    &map["linked_enchantment_entry_version"],
                    "reanimate_attached_creature_aura.linked_enchantment_entry_version",
                )?;
                if version != 1 {
                    return Err(LoweringError::native(format!(
                        "unsupported linked_enchantment_entry_version {version} (expected 1)"
                    )));
                }
                Ok(ReanimateExtSpec::ReanimateAttachedCreatureAura(
                    ReanimateAttachedCreatureAuraSpec {
                        kind: ReanimateAttachedCreatureAuraKind::LinkedEnchantmentEntry { version },
                    },
                ))
            } else {
                Err(LoweringError::native(
                    "reanimate_attached_creature_aura keys do not match triggered or linked-entry shape",
                ))
            }
        }
        other => Err(LoweringError::native(format!(
            "unsupported linked aura reanimate op `{other}`"
        ))),
    }
}

/// Unified strict dispatcher for all Wave 8E extended reanimation instructions.
pub fn parse_reanimate_ext(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ReanimateExtSpec> {
    require_v6(schema_version, "reanimate_ext")?;
    let op = exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("reanimate_ext instruction missing `op`"))?,
        "op",
    )?;
    match op {
        "prepare_graveyard_creature_aura" | "reanimate_attached_creature_aura" => {
            parse_linked_aura_reanimate_op(map, schema_version)
        }
        "reanimate" => {
            if map.contains_key("followup") {
                Ok(ReanimateExtSpec::Followup(parse_reanimate_followup(
                    map,
                    schema_version,
                )?))
            } else if map.contains_key("death_enchantment_return_version") {
                Ok(ReanimateExtSpec::DeathEnchantmentReturn(
                    parse_death_enchantment_return(map, schema_version)?,
                ))
            } else if map.contains_key("expected_zone_change_counter")
                || map.get("card").and_then(Value::as_str) == Some(REF_CONTEXT_CARD)
            {
                Ok(ReanimateExtSpec::ContextCardLki(parse_context_card_lki(
                    map,
                    schema_version,
                )?))
            } else if map.contains_key("attachment_return") {
                Ok(ReanimateExtSpec::AttachmentReturn(parse_attachment_return(
                    map,
                    schema_version,
                )?))
            } else if map.contains_key("attached_death_reattachment_version") {
                Ok(ReanimateExtSpec::AttachedDeathReattachment(
                    parse_attached_death_reattachment(map, schema_version)?,
                ))
            } else {
                Err(LoweringError::native(
                    "plain `reanimate` is not handled by w8_reanimate_ext",
                ))
            }
        }
        other => Err(LoweringError::native(format!(
            "unsupported opcode `{other}` for w8_reanimate_ext"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().expect("test JSON object").clone()
    }

    #[test]
    fn followup_specs_parse_and_reject_unknown_or_pre_v6() {
        let puppeteer = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "controllers_next",
                "haste_duration": "zone_object",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 4,
            "tapped": false
        }));
        let parsed = parse_reanimate_followup(&puppeteer, 6).unwrap();
        assert_eq!(parsed.inner_schema_version, 4);
        assert_eq!(parsed.target, ReanimateFollowupTarget::Target0);
        assert!(matches!(
            parsed.followup,
            ReanimateFollowupPayload::DelayedDepartureAndHaste {
                departure: ReanimateDeparture::Exile,
                end_step: ReanimateEndStep::ControllersNext,
                haste_duration: ReanimateHasteDuration::ZoneObject,
                power_boost: 0,
            }
        ));
        assert!(parse_reanimate_followup(&puppeteer, 5).is_err());

        let corpse_dance = as_map(json!({
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "next",
                "haste_duration": "until_end_of_turn",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 20,
            "selection": "controller_graveyard_top_creature",
            "tapped": false
        }));
        assert_eq!(
            parse_reanimate_followup(&corpse_dance, 6).unwrap().target,
            ReanimateFollowupTarget::ControllerGraveyardTopCreature
        );

        let moira = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "next",
                "exile_on_leave": true,
                "haste_duration": "zone_object",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 5,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&moira, 6).unwrap().followup,
            ReanimateFollowupPayload::DelayedDepartureWithLeaveExile {
                exile_on_leave: true,
                ..
            }
        ));

        let footsteps = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "departure": "sacrifice", "end_step": "next" },
            "op": "reanimate",
            "schema_version": 8,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&footsteps, 6).unwrap().followup,
            ReanimateFollowupPayload::DelayedDepartureOnly {
                departure: ReanimateDeparture::Sacrifice,
                end_step: ReanimateEndStep::Next,
            }
        ));

        let rydia = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "entry_counter": { "amount": 1, "counter_name": "finality" },
                "haste_duration": "until_end_of_turn"
            },
            "op": "reanimate",
            "schema_version": 66,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&rydia, 6).unwrap().followup,
            ReanimateFollowupPayload::EntryCounterAndHaste { .. }
        ));

        let fated = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "quality": "indestructible_own_turn_scry" },
            "op": "reanimate",
            "schema_version": 107,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&fated, 6).unwrap().followup,
            ReanimateFollowupPayload::Quality(ReanimateFollowupQuality::IndestructibleOwnTurnScry)
        ));

        let return_tide = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "count": 2, "subtype": "elf", "tokens": "elf_warrior_1_1_green" },
            "op": "reanimate",
            "schema_version": 108,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&return_tide, 6).unwrap().followup,
            ReanimateFollowupPayload::SubtypeBonusTokens { count: 2, .. }
        ));

        let excava = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "base_stats": [1, 1],
                "entry_counter": { "amount": 1, "counter_name": "finality" },
                "keyword": "Flying",
                "subtype": "spirit"
            },
            "op": "reanimate",
            "schema_version": 109,
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_followup(&excava, 6).unwrap().followup,
            ReanimateFollowupPayload::SpiritTransformOverride {
                base_power: 1,
                base_toughness: 1,
                ..
            }
        ));

        let bad_sv = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "quality": "unknown" },
            "op": "reanimate",
            "schema_version": 107,
            "tapped": false
        }));
        assert!(parse_reanimate_followup(&bad_sv, 6).is_err());
    }

    #[test]
    fn context_card_lki_and_death_enchantment_return_parse_strictly() {
        let demonic_gifts = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        let parsed = parse_context_card_lki(&demonic_gifts, 6).unwrap();
        assert_eq!(parsed.controller, ContextCardController::ContextOwner);
        assert_eq!(parsed.entry_counter, ContextEntryCounter::None);
        assert!(!parsed.transformed_entry);

        let ojer_taq = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true,
            "transformed_entry": true
        }));
        assert!(parse_context_card_lki(&ojer_taq, 6).unwrap().transformed_entry);

        let undying_malice = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true
        }));
        assert!(matches!(
            parse_context_card_lki(&undying_malice, 6).unwrap().entry_counter,
            ContextEntryCounter::Named(_)
        ));

        let enduring = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 1,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        assert_eq!(parse_death_enchantment_return(&enduring, 6).unwrap().version, 1);

        let bad_ver = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 2,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        assert!(parse_death_enchantment_return(&bad_ver, 6).is_err());
    }

    #[test]
    fn attachment_return_and_reattachment_parse_strictly() {
        let endless_evil = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 2,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        let parsed = parse_attachment_return(&endless_evil, 6).unwrap();
        assert_eq!(parsed.nested_schema_version, 2);
        assert_eq!(parsed.graveyard_scope, AttachmentReturnGraveyardScope::Any);
        assert_eq!(parsed.timing, AttachmentReturnTiming::Immediate);
        assert!(!parsed.transformed);

        let ghoulish = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 1,
                "timing": "next_end_step",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert_eq!(
            parse_attachment_return(&ghoulish, 6).unwrap().timing,
            AttachmentReturnTiming::NextEndStep
        );

        let screams = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "controller",
                "schema_version": 1,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert_eq!(
            parse_attachment_return(&screams, 6).unwrap().graveyard_scope,
            AttachmentReturnGraveyardScope::Controller
        );

        let gift = as_map(json!({
            "arrivals": "$context.death_battlefield_arrivals",
            "attached_death_reattachment_version": 1,
            "aura": "$context.attachment_departure_source",
            "op": "reanimate",
            "stage": "creature"
        }));
        assert_eq!(parse_attached_death_reattachment(&gift, 6).unwrap().version, 1);

        let bad_phase = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 2,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "end",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert!(parse_attachment_return(&bad_phase, 6).is_err());
    }

    #[test]
    fn linked_aura_reanimate_specs_parse_strictly() {
        let animate_dead_prep = as_map(json!({
            "aura": "$card",
            "card": "$target.0",
            "op": "prepare_graveyard_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&animate_dead_prep, 6).unwrap(),
            ReanimateExtSpec::PrepareGraveyardCreatureAura(_)
        ));

        let animate_dead_trig = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "event_code": "aura.linked_graveyard_return",
            "link_annotation": "linked_graveyard_aura_creature",
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&animate_dead_trig, 6).unwrap(),
            ReanimateExtSpec::ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec {
                kind: ReanimateAttachedCreatureAuraKind::TriggeredLinkedReturn
            })
        ));

        let necromancy = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "card": "$target.0",
            "linked_enchantment_entry_version": 1,
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&necromancy, 6).unwrap(),
            ReanimateExtSpec::ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec {
                kind: ReanimateAttachedCreatureAuraKind::LinkedEnchantmentEntry { version: 1 }
            })
        ));

        let bad_link = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "card": "$target.0",
            "linked_enchantment_entry_version": 99,
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(parse_linked_aura_reanimate_op(&bad_link, 6).is_err());
    }

    #[test]
    fn dispatcher_routes_all_reanimate_ext_families_and_rejects_plain_reanimate() {
        let plain = as_map(json!({
            "card": "$target.0",
            "controller": "$controller",
            "op": "reanimate",
            "tapped": false
        }));
        assert!(parse_reanimate_ext(&plain, 6).is_err());
        assert!(parse_reanimate_ext(&plain, 5).is_err());

        let unknown_op = as_map(json!({ "op": "draw", "amount": 1 }));
        assert!(parse_reanimate_ext(&unknown_op, 6).is_err());

        let enduring = as_map(json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 1,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        }));
        assert!(matches!(
            parse_reanimate_ext(&enduring, 6).unwrap(),
            ReanimateExtSpec::DeathEnchantmentReturn(_)
        ));
    }
}
