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

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_keys as has_exact_keys,
    exact_nonempty_str, exact_str, exact_u32, exact_u64, require_v6_version_paren as require_v6,
};
use crate::lowering::instructions::zone_moves::context_return_reanimate_ext::{
    ContextCardLkiSpec, DeathEnchantmentReturnSpec, REF_CONTEXT_CARD, parse_context_card_lki,
    parse_death_enchantment_return,
};
use crate::lowering::instructions::zone_moves::reattachment::{
    AttachedDeathReattachmentSpec, AttachmentReturnSpec, PrepareGraveyardCreatureAuraSpec,
    ReanimateAttachedCreatureAuraSpec, parse_attached_death_reattachment, parse_attachment_return,
    parse_linked_aura_reanimate_op,
};
use crate::lowering::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::instruction::CounterKind;

/// Exact sentinel strings referenced by extended `reanimate` instructions.
pub(crate) const REF_TARGET_0: &str = "$target.0";
pub(crate) const REF_CONTROLLER: &str = "$controller";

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

pub(crate) fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

pub(crate) fn require_sentinel(value: &Value, expected: &str, label: &str) -> LoweringResult<()> {
    let got = exact_str(value, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label} must be `{expected}` (got `{got}`)"
        )));
    }
    Ok(())
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateExtSpec {
    Followup(ReanimateFollowupInst),
    ContextCardLki(ContextCardLkiSpec),
    DeathEnchantmentReturn(DeathEnchantmentReturnSpec),
    AttachmentReturn(AttachmentReturnSpec),
    AttachedDeathReattachment(AttachedDeathReattachmentSpec),
    PrepareGraveyardCreatureAura(PrepareGraveyardCreatureAuraSpec),
    ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateDeparture {
    Exile,
    Bounce,
    Sacrifice,
}

/// End-step timing for delayed departure triggers in `reanimate.followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateEndStep {
    Next,
    ControllersNext,
}

/// Duration of granted haste in `reanimate.followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateHasteDuration {
    ZoneObject,
    UntilEndOfTurn,
}

/// Target/selection mode for `reanimate` with `followup`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateFollowupTarget {
    /// `"card": "$target.0"`.
    Target0,
    /// `"selection": "controller_graveyard_top_creature"` (sv=20: Corpse Dance, Shallow Grave).
    ControllerGraveyardTopCreature,
}

/// Named entry counter payload (`{ "amount": N, "counter_name": "..." }`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct ReanimateEntryCounterSpec {
    pub(crate) amount: u32,
    pub(crate) counter_name: String,
    pub(crate) counter_kind: CounterKind,
}

/// Qualitative followup flag for `schema_version = 107`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateFollowupQuality {
    Haste,
    IndestructibleOwnTurnScry,
}

/// Strict payload for `reanimate.followup` across all mined schema versions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateFollowupPayload {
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
pub(crate) struct ReanimateFollowupInst {
    pub(crate) inner_schema_version: u16,
    pub(crate) target: ReanimateFollowupTarget,
    pub(crate) tapped: bool,
    pub(crate) followup: ReanimateFollowupPayload,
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

pub(crate) fn parse_inner_sv(value: &Value, label: &str) -> LoweringResult<u16> {
    let raw = exact_u64(value, label)?;
    u16::try_from(raw).map_err(|_| LoweringError::native(format!("{label} exceeds u16 range")))
}

/// Strictly parse a `reanimate` instruction carrying a `followup` field.
pub(crate) fn parse_reanimate_followup(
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
            let stats = fu["base_stats"].as_array().ok_or_else(|| {
                LoweringError::native("reanimate.followup.base_stats must be a 2-element array")
            })?;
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

/// Unified strict dispatcher for all Wave 8E extended reanimation instructions.
pub(crate) fn parse_reanimate_ext(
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
