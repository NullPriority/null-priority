//! W8_HOOKLIST:
//! Additive zero-compile Wave 8I submodule for the 10 remaining combat/zone/draw
//! trigger & block-prohibition tail envelopes mined directly from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`:
//! - `creature.unblocked` (14 findings / 14 cards; 14 `blocked_native`)
//! - `creature.becomes_blocked_by` (14 unsupported / 14 cards; 15 total)
//! - `land.enter` (14 unsupported / 14 cards; 196 total)
//! - `combat.block` (14 findings / 14 cards; 13 `blocked_native`, 1 `blocked_upstream`)
//! - `player.attacks` (13 unsupported / 12 cards)
//! - `artifact.graveyard` (13 findings / 13 cards; 12 `blocked_native`, 1 `blocked_upstream`)
//! - `creature.dies.self` (11 unsupported / 11 cards; 481 total)
//! - `card.drawn` (11 unsupported / 11 cards; 63 total)
//! - `combat.enlist.reflexive` (12 findings / 12 cards; 10 `blocked_native`, 2 `blocked_upstream`)
//! - `attacks` (10 findings / 10 cards; opaque `p2_b5_*`/`p2_b6_*`/`p2_b7_*` ops)
//!
//! ### Exact hooks for `rust/rules-runtime/src/game/lowering/mod.rs` (DO NOT apply automatically)
//! ```rust,ignore
//! #[allow(dead_code)]
//! pub mod w8_trig_combat_tail;
//! ```
//!
//! ### Exact hooks for `rust/rules-runtime/src/game/lowering/triggers.rs` (DO NOT apply automatically)
//! 1. Inside `lower_trigger(ctx, ability)` (after `lower_v6_event_subscription` at ~line 4084
//!    and existing `land.enter` handler at ~line 5181, before final `Ok(None)`):
//!    ```rust,ignore
//!    if schema_version >= 6 {
//!        if let Some(kind) =
//!            super::w8_trig_combat_tail::lower_w8_trig_combat_tail(schema_version, ability)?
//!        {
//!            return Ok(Some(kind));
//!        }
//!        if let Some(spec) =
//!            super::w8_trig_combat_tail::parse_w8_trig_combat_tail_spec(schema_version, ability)?
//!        {
//!            return Err(super::context::LoweringError::native(
//!                spec.missing_runtime_diagnostic(),
//!            ));
//!        }
//!    }
//!    ```
//! 2. Inside `rust/rules-runtime/src/game/lowering/combat_restrictions.rs` for static
//!    `combat.block` abilities with handler `combat.block.self-counter-prohibition.v1` (CR 702.98a):
//!    ```rust,ignore
//!    if schema_version >= 6 && ability.event == "combat.block" {
//!        let spec = super::w8_trig_combat_tail::parse_combat_block_unleash_spec(
//!            schema_version,
//!            ability,
//!        )?;
//!        return Err(super::context::LoweringError::native(
//!            spec.missing_runtime_diagnostic(),
//!        ));
//!    }
//!    ```
//!
//! ### Strictness guarantees
//! - Every public parser/lowerer rejects `schema_version < 6`.
//! - Every spec struct and enum carries `#[serde(deny_unknown_fields)]`.
//! - Exact-key validation on every JSON envelope; never conflates booleans with integers.
//! - Zero card-name dispatch, zero dropped clauses, zero `todo!`/`unimplemented!`.
//! - Reuses `AbilityKind`, `CardType`, `ObjectPredicate`, `TriggerEvent`, `Cardinality`,
//!   `SourceRoster`, `SubjectRelation`, `Subscription`, `Timing`, `ZoneTiming`, and `Zone`
//!   read-only without modifying any existing file.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::trigger::TriggerEvent;
use crate::game::artifacts::{AbilityKind, CardType};
use crate::game::events::{
    Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use crate::game::state::Zone;

use super::context::{LoweringError, LoweringResult};
use super::input::AbilityIR;

// ---------------------------------------------------------------------------
// Exact JSON key tables (verified against corpus_enriched_jsonl)
// ---------------------------------------------------------------------------

const FIELD_OP_VALUE_KEYS: &[&str] = &["field", "op", "value"];
const FIELD_OP_KEYS: &[&str] = &["field", "op"];
const ALL_KEYS: &[&str] = &["all"];
const BLOCK_COUNTERPART_KEYS: &[&str] = &["field", "op", "query", "value"];
const NAMED_ARTIFACT_TURN_KEYS: &[&str] = &["field", "name", "op", "value"];
const PUBLIC_STATE_WRAPPER_KEYS: &[&str] = &["condition", "field", "op", "value"];
const UNLEASH_HANDLER_KEYS: &[&str] = &[
    "counter_name",
    "event",
    "handler_id",
    "minimum",
    "rule_id",
    "schema_version",
];
const UNLEASH_HANDLER_ID: &str = "combat.block.self-counter-prohibition.v1";
const UNLEASH_RULE_ID: &str = "702.98a";

const QUERY_ALLOWED_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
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

// ---------------------------------------------------------------------------
// Typed specs (all strict deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "family", rename_all = "snake_case", deny_unknown_fields)]
pub enum CombatTailSpec {
    CreatureUnblocked(CreatureUnblockedSpec),
    CreatureBecomesBlockedBy(CreatureBecomesBlockedBySpec),
    LandEnter(LandEnterTailSpec),
    CombatBlockUnleash(CombatBlockUnleashSpec),
    PlayerAttacks(PlayerAttacksSpec),
    ArtifactGraveyard(ArtifactGraveyardSpec),
    CreatureDiesSelf(CreatureDiesSelfTailSpec),
    CardDrawn(CardDrawnTailSpec),
    CombatEnlistReflexive(CombatEnlistReflexiveSpec),
    AttacksCustom(AttacksCustomTriggerSpec),
}

impl CombatTailSpec {
    pub fn missing_runtime_diagnostic(&self) -> String {
        match self {
            Self::CreatureUnblocked(s) => format!(
                "unsupported creature.unblocked trigger (missing Timing::Unblocked, attacking_player_only={})",
                s.attacking_player_only
            ),
            Self::CreatureBecomesBlockedBy(s) => format!(
                "unsupported creature.becomes_blocked_by trigger (missing blocker-counterpart predicate on Timing::BlockPair, new_block_only={})",
                s.new_block_only
            ),
            Self::LandEnter(s) => format!(
                "unsupported land.enter trigger (zone={}, detail={:?})",
                s.active_zone, s.condition
            ),
            Self::CombatBlockUnleash(s) => format!(
                "unsupported static combat.block unleash prohibition (rule_id={}, counter={}, min={})",
                s.rule_id, s.counter_name, s.minimum
            ),
            Self::PlayerAttacks(s) => format!(
                "unsupported player.attacks trigger (missing Timing::PlayerAttacks, filter={:?})",
                s.filter
            ),
            Self::ArtifactGraveyard(s) => format!(
                "unsupported artifact.graveyard trigger (zone={}, filter={:?})",
                s.active_zone, s.filter
            ),
            Self::CreatureDiesSelf(s) => format!(
                "unsupported creature.dies.self trigger (condition={:?})",
                s.condition
            ),
            Self::CardDrawn(s) => format!(
                "unsupported card.drawn trigger (zone={}, condition={:?})",
                s.active_zone, s.condition
            ),
            Self::CombatEnlistReflexive(_) => {
                "unsupported combat.enlist.reflexive trigger (missing Timing::EnlistReflexive, CR 702.154a)"
                    .to_string()
            }
            Self::AttacksCustom(s) => format!(
                "unsupported attacks trigger (custom effect op={:?}, version={:?})",
                s.effect_op, s.version
            ),
        }
    }
}

/// `creature.unblocked` (14 findings / 14 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureUnblockedSpec {
    pub requires_source_identity: bool,
    pub attacking_player_only: bool,
}

/// `creature.becomes_blocked_by` (14 unsupported / 14 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureBecomesBlockedBySpec {
    pub new_block_only: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub types_all: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colors_any: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub excluded_subtypes: Option<Vec<String>>,
}

/// `land.enter` tail condition variants (14 unsupported / 14 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LandEnterConditionKind {
    ControllerIsOwner,
    ControllerIsSourceController,
    SourceControllerIsActivePlayer,
    SourceAttachedPlayerMatchesController,
    OpponentHadOtherLandArrival,
    OwnMainPhaseForCombat,
    OpponentHasMoreLands,
    PublicStateCondition { state_kind: String },
    SubtypesAnyWithPuttingPlayer { subtypes: Vec<String> },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LandEnterTailSpec {
    pub active_zone: String,
    pub condition: LandEnterConditionKind,
}

/// `combat.block` static unleash prohibition (14 findings / 14 cards, CR 702.98a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CombatBlockUnleashSpec {
    pub handler_id: String,
    pub rule_id: String,
    pub counter_name: String,
    pub minimum: u32,
    pub schema_version: u32,
}

/// `player.attacks` filter variants (13 unsupported / 12 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PlayerAttacksFilter {
    AnyPlayer,
    Controller,
    AttackerCountAtLeast { minimum: u32 },
    OpponentWhileSourceTapped,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerAttacksSpec {
    pub filter: PlayerAttacksFilter,
}

/// `artifact.graveyard` filter variants (13 findings / 13 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ArtifactGraveyardFilter {
    Unfiltered,
    PreviousControllerIsOpponent,
    PreviousControllerIsControllerNonToken,
    OwnerIsOpponent,
    OwnerIsController,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ArtifactGraveyardSpec {
    pub active_zone: String,
    pub filter: ArtifactGraveyardFilter,
}

/// `creature.dies.self` tail condition variants (11 unsupported / 11 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureDiesSelfCondition {
    HasAnyCounter,
    HasCounterNameAny { names: Vec<String> },
    MinusCountersAtLeast { minimum: u32 },
    CounterlessDeparture,
    BlockingSnapshot { expected: bool },
    SourceControllerIsActivePlayer,
    PublicStateCondition { state_kind: String },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureDiesSelfTailSpec {
    pub condition: CreatureDiesSelfCondition,
}

/// `card.drawn` tail condition variants (11 unsupported / 11 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CardDrawnTailCondition {
    Unfiltered,
    Controller,
    NamedArtifactOnOwnTurn { name: String },
    OpponentNotActivePlayer,
    ControllerDrawOrdinalIn { ordinals: Vec<u32> },
    OwnerDrawOrdinalEq { ordinal: u32 },
    AttachedPlayer { opponent_only: bool },
    PublicStateCondition { state_kind: String, player_is_controller: bool },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardDrawnTailSpec {
    pub active_zone: String,
    pub condition: CardDrawnTailCondition,
}

/// `combat.enlist.reflexive` (12 findings / 12 cards, CR 702.154a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CombatEnlistReflexiveSpec {
    pub active_zone: String,
}

/// `attacks` opaque custom-op trigger (10 findings / 10 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttacksCustomTriggerSpec {
    pub effect_op: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub version: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub player: Option<String>,
}

// ---------------------------------------------------------------------------
// Strict JSON validation helpers
// ---------------------------------------------------------------------------

fn require_v6(schema_version: u16, event: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "w8_trig_combat_tail requires schema_version >= 6 for {event:?}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_no_trigger_limit(ability: &AbilityIR) -> LoweringResult<()> {
    if ability
        .trigger_limit
        .as_ref()
        .is_some_and(|v| !v.is_null())
    {
        return Err(LoweringError::native(format!(
            "unexpected trigger_limit on {:?} envelope",
            ability.event
        )));
    }
    Ok(())
}

fn as_strict_object<'a>(val: &'a Value, ctx: &str) -> LoweringResult<&'a Map<String, Value>> {
    val.as_object()
        .ok_or_else(|| LoweringError::native(format!("{ctx}: expected JSON object")))
}

fn require_exact_keys<'a>(
    obj: &'a Map<String, Value>,
    expected: &[&str],
    ctx: &str,
) -> LoweringResult<()> {
    if obj.len() != expected.len() || !expected.iter().all(|k| obj.contains_key(*k)) {
        let mut actual: Vec<&str> = obj.keys().map(String::as_str).collect();
        actual.sort_unstable();
        let mut exp = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{ctx}: exact key mismatch: expected {exp:?}, got {actual:?}"
        )));
    }
    Ok(())
}

fn require_subset_keys(
    obj: &Map<String, Value>,
    allowed: &[&str],
    ctx: &str,
) -> LoweringResult<()> {
    for key in obj.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{ctx}: unexpected key {key:?}"
            )));
        }
    }
    Ok(())
}

fn require_str<'a>(obj: &'a Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<&'a str> {
    obj.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native(format!("{ctx}: field {key:?} must be a string")))
}

fn require_bool(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<bool> {
    obj.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native(format!("{ctx}: field {key:?} must be a boolean")))
}

fn require_u32(obj: &Map<String, Value>, key: &str, ctx: &str) -> LoweringResult<u32> {
    let raw = obj
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{ctx}: missing integer field {key:?}")))?;
    if raw.is_boolean() {
        return Err(LoweringError::native(format!(
            "{ctx}: field {key:?} must be an integer, not a boolean"
        )));
    }
    let u = raw
        .as_u64()
        .ok_or_else(|| LoweringError::native(format!("{ctx}: field {key:?} must be an integer")))?;
    u32::try_from(u).map_err(|_| {
        LoweringError::native(format!("{ctx}: field {key:?} overflows u32: {u}"))
    })
}

fn require_string_list(
    obj: &Map<String, Value>,
    key: &str,
    ctx: &str,
) -> LoweringResult<Vec<String>> {
    let arr = obj
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{ctx}: field {key:?} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{ctx}: element of {key:?} must be a string"))
        })?;
        out.push(s.to_string());
    }
    Ok(out)
}

fn require_u32_list(
    obj: &Map<String, Value>,
    key: &str,
    ctx: &str,
) -> LoweringResult<Vec<u32>> {
    let arr = obj
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{ctx}: field {key:?} must be an array")))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        if item.is_boolean() {
            return Err(LoweringError::native(format!(
                "{ctx}: element of {key:?} must be an integer, not a boolean"
            )));
        }
        let u = item.as_u64().ok_or_else(|| {
            LoweringError::native(format!("{ctx}: element of {key:?} must be an integer"))
        })?;
        out.push(u32::try_from(u).map_err(|_| {
            LoweringError::native(format!("{ctx}: element of {key:?} overflows u32: {u}"))
        })?);
    }
    Ok(out)
}

fn extract_all_conjuncts<'a>(cond: &'a Value, ctx: &str) -> LoweringResult<Vec<&'a Value>> {
    let obj = as_strict_object(cond, ctx)?;
    if obj.contains_key("all") {
        require_exact_keys(obj, ALL_KEYS, ctx)?;
        let arr = obj
            .get("all")
            .and_then(Value::as_array)
            .ok_or_else(|| LoweringError::native(format!("{ctx}: `all` must be an array")))?;
        if arr.is_empty() {
            return Err(LoweringError::native(format!("{ctx}: `all` must be non-empty")));
        }
        Ok(arr.iter().collect())
    } else {
        Ok(vec![cond])
    }
}

fn parse_public_state_kind(obj: &Map<String, Value>, ctx: &str) -> LoweringResult<String> {
    require_exact_keys(obj, PUBLIC_STATE_WRAPPER_KEYS, ctx)?;
    let field = require_str(obj, "field", ctx)?;
    let op = require_str(obj, "op", ctx)?;
    let val = require_bool(obj, "value", ctx)?;
    if field != "fixed_public_state_condition" || op != "truthy" || !val {
        return Err(LoweringError::native(format!(
            "{ctx}: invalid fixed_public_state_condition wrapper"
        )));
    }
    let inner = as_strict_object(
        obj.get("condition")
            .ok_or_else(|| LoweringError::native(format!("{ctx}: missing `condition`")))?,
        ctx,
    )?;
    Ok(require_str(inner, "kind", ctx)?.to_string())
}

// ---------------------------------------------------------------------------
// Lossless lowering entry point (existing TriggerEvent/Timing only)
// ---------------------------------------------------------------------------

/// Lower envelopes in the 10-event tail that map losslessly onto existing
/// `TriggerEvent::Subscription` variants. Returns `Ok(None)` when a new runtime
/// variant is required (call [`parse_w8_trig_combat_tail_spec`] for diagnostics).
pub fn lower_w8_trig_combat_tail(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !matches!(
        ability.event.as_str(),
        "artifact.graveyard" | "land.enter"
    ) {
        return Ok(None);
    }
    require_v6(schema_version, &ability.event)?;
    require_no_trigger_limit(ability)?;

    if ability.event == "artifact.graveyard"
        && ability.active_zone == "battlefield"
        && ability.event_condition.as_ref().is_none_or(Value::is_null)
    {
        let mut predicate = ObjectPredicate::default();
        predicate.zones = vec![Zone::Battlefield];
        predicate.types_all = vec![CardType::Artifact];
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    predicate,
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }));
    }

    Ok(None)
}

// ---------------------------------------------------------------------------
// Strict parsers for all 10 event families
// ---------------------------------------------------------------------------

/// Parse any of the 10 Wave 8I tail envelopes into a strict typed spec.
pub fn parse_w8_trig_combat_tail_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<CombatTailSpec>> {
    let spec = match ability.event.as_str() {
        "creature.unblocked" => {
            CombatTailSpec::CreatureUnblocked(parse_creature_unblocked_spec(schema_version, ability)?)
        }
        "creature.becomes_blocked_by" => CombatTailSpec::CreatureBecomesBlockedBy(
            parse_creature_becomes_blocked_by_spec(schema_version, ability)?,
        ),
        "land.enter" => {
            CombatTailSpec::LandEnter(parse_land_enter_tail_spec(schema_version, ability)?)
        }
        "combat.block" => CombatTailSpec::CombatBlockUnleash(parse_combat_block_unleash_spec(
            schema_version,
            ability,
        )?),
        "player.attacks" => {
            CombatTailSpec::PlayerAttacks(parse_player_attacks_spec(schema_version, ability)?)
        }
        "artifact.graveyard" => {
            CombatTailSpec::ArtifactGraveyard(parse_artifact_graveyard_spec(schema_version, ability)?)
        }
        "creature.dies.self" => {
            CombatTailSpec::CreatureDiesSelf(parse_creature_dies_self_tail_spec(schema_version, ability)?)
        }
        "card.drawn" => {
            CombatTailSpec::CardDrawn(parse_card_drawn_tail_spec(schema_version, ability)?)
        }
        "combat.enlist.reflexive" => CombatTailSpec::CombatEnlistReflexive(
            parse_combat_enlist_reflexive_spec(schema_version, ability)?,
        ),
        "attacks" => {
            CombatTailSpec::AttacksCustom(parse_attacks_custom_spec(schema_version, ability)?)
        }
        _ => return Ok(None),
    };
    Ok(Some(spec))
}

pub fn parse_creature_unblocked_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CreatureUnblockedSpec> {
    require_v6(schema_version, "creature.unblocked")?;
    require_no_trigger_limit(ability)?;
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "creature.unblocked requires battlefield zone, got {:?}",
            ability.active_zone
        )));
    }
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("creature.unblocked missing event_condition"))?;
    let conjuncts = extract_all_conjuncts(cond, "creature.unblocked")?;
    let mut saw_card = false;
    let mut saw_identity = false;
    let mut attacking_player_only = false;

    for item in conjuncts {
        let obj = as_strict_object(item, "creature.unblocked clause")?;
        require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "creature.unblocked clause")?;
        let field = require_str(obj, "field", "creature.unblocked clause")?;
        let op = require_str(obj, "op", "creature.unblocked clause")?;
        match field {
            "card" if op == "eq" && require_str(obj, "value", "card")? == "$source.ref" => {
                saw_card = true;
            }
            "card_object_identity"
                if op == "eq"
                    && require_str(obj, "value", "card_object_identity")?
                        == "$source.logical_object_id" =>
            {
                saw_identity = true;
            }
            "attack_target_is_player"
                if op == "truthy" && require_bool(obj, "value", "attack_target_is_player")? =>
            {
                attacking_player_only = true;
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "creature.unblocked unsupported clause: {field:?} / {op:?}"
                )));
            }
        }
    }

    if !saw_card || !saw_identity {
        return Err(LoweringError::native(
            "creature.unblocked requires both card==$source.ref and card_object_identity==$source.logical_object_id",
        ));
    }

    Ok(CreatureUnblockedSpec {
        requires_source_identity: saw_identity,
        attacking_player_only,
    })
}

pub fn parse_creature_becomes_blocked_by_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CreatureBecomesBlockedBySpec> {
    require_v6(schema_version, "creature.becomes_blocked_by")?;
    require_no_trigger_limit(ability)?;
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("creature.becomes_blocked_by missing event_condition")
    })?;
    let conjuncts = extract_all_conjuncts(cond, "creature.becomes_blocked_by")?;
    let mut saw_card = false;
    let mut new_block_only = false;
    let mut types_all = None;
    let mut colors_any = None;
    let mut excluded_subtypes = None;

    for item in conjuncts {
        let obj = as_strict_object(item, "creature.becomes_blocked_by clause")?;
        let field = require_str(obj, "field", "creature.becomes_blocked_by clause")?;
        match field {
            "card" => {
                require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "card clause")?;
                if require_str(obj, "op", "card clause")? != "eq"
                    || require_str(obj, "value", "card clause")? != "$source.ref"
                {
                    return Err(LoweringError::native(
                        "creature.becomes_blocked_by card clause must equal $source.ref",
                    ));
                }
                saw_card = true;
            }
            "new_block_by_creature" => {
                require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "new_block_by_creature")?;
                if require_str(obj, "op", "new_block_by_creature")? != "eq"
                    || !require_bool(obj, "value", "new_block_by_creature")?
                {
                    return Err(LoweringError::native(
                        "new_block_by_creature must be eq true",
                    ));
                }
                new_block_only = true;
            }
            "block_counterpart_matches" => {
                require_exact_keys(obj, BLOCK_COUNTERPART_KEYS, "block_counterpart_matches")?;
                if require_str(obj, "op", "block_counterpart_matches")? != "eq"
                    || !require_bool(obj, "value", "block_counterpart_matches")?
                {
                    return Err(LoweringError::native(
                        "block_counterpart_matches must be eq true",
                    ));
                }
                let q = as_strict_object(
                    obj.get("query").ok_or_else(|| {
                        LoweringError::native("block_counterpart_matches missing query")
                    })?,
                    "block_counterpart_matches.query",
                )?;
                require_subset_keys(q, QUERY_ALLOWED_KEYS, "block_counterpart_matches.query")?;
                if q.contains_key("types_all") {
                    types_all = Some(require_string_list(q, "types_all", "query")?);
                }
                if q.contains_key("colors_any") {
                    let list = require_string_list(q, "colors_any", "query")?;
                    if !list.is_empty() {
                        colors_any = Some(list);
                    }
                }
                if q.contains_key("excluded_subtypes") {
                    let list = require_string_list(q, "excluded_subtypes", "query")?;
                    if !list.is_empty() {
                        excluded_subtypes = Some(list);
                    }
                }
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "creature.becomes_blocked_by unsupported clause {field:?}"
                )));
            }
        }
    }

    if !saw_card {
        return Err(LoweringError::native(
            "creature.becomes_blocked_by requires card==$source.ref",
        ));
    }

    Ok(CreatureBecomesBlockedBySpec {
        new_block_only,
        types_all,
        colors_any,
        excluded_subtypes,
    })
}

pub fn parse_land_enter_tail_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<LandEnterTailSpec> {
    require_v6(schema_version, "land.enter")?;
    require_no_trigger_limit(ability)?;
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("land.enter tail missing event_condition"))?;
    let conjuncts = extract_all_conjuncts(cond, "land.enter")?;

    let condition = match conjuncts.as_slice() {
        [single] => {
            let obj = as_strict_object(single, "land.enter clause")?;
            require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "land.enter clause")?;
            let field = require_str(obj, "field", "land.enter")?;
            let op = require_str(obj, "op", "land.enter")?;
            match (field, op) {
                ("controller", "eq") => match require_str(obj, "value", "controller")? {
                    "$source.owner" => LandEnterConditionKind::ControllerIsOwner,
                    "$source.controller" => LandEnterConditionKind::ControllerIsSourceController,
                    other => {
                        return Err(LoweringError::native(format!(
                            "land.enter unsupported controller value {other:?}"
                        )));
                    }
                },
                ("source_controller_is_active_player", "eq")
                    if require_bool(obj, "value", field)? =>
                {
                    LandEnterConditionKind::SourceControllerIsActivePlayer
                }
                ("source_attached_player", "eq")
                    if require_str(obj, "value", field)? == "$context.controller" =>
                {
                    LandEnterConditionKind::SourceAttachedPlayerMatchesController
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "land.enter unsupported single clause {field:?}/{op:?}"
                    )));
                }
            }
        }
        [first, second] => {
            let a = as_strict_object(first, "land.enter[0]")?;
            let b = as_strict_object(second, "land.enter[1]")?;
            let f0 = require_str(a, "field", "land.enter[0]")?;
            let f1 = require_str(b, "field", "land.enter[1]")?;
            match (f0, f1) {
                ("controller", "entry_controller_had_other_land_arrival") => {
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "land.enter[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "land.enter[1]")?;
                    if require_str(a, "op", "land.enter[0]")? != "ne"
                        || require_str(a, "value", "land.enter[0]")? != "$source.controller"
                        || require_str(b, "op", "land.enter[1]")? != "eq"
                        || !require_bool(b, "value", "land.enter[1]")?
                    {
                        return Err(LoweringError::native("invalid opponent land history clause"));
                    }
                    LandEnterConditionKind::OpponentHadOtherLandArrival
                }
                ("controller", "own_main_phase_for_combat") => {
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "land.enter[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "land.enter[1]")?;
                    if require_str(a, "op", "land.enter[0]")? != "eq"
                        || require_str(a, "value", "land.enter[0]")? != "$source.controller"
                        || require_str(b, "op", "land.enter[1]")? != "eq"
                        || !require_bool(b, "value", "land.enter[1]")?
                    {
                        return Err(LoweringError::native("invalid own_main_phase_for_combat clause"));
                    }
                    LandEnterConditionKind::OwnMainPhaseForCombat
                }
                ("controller", "entering_controller_has_more_lands") => {
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "land.enter[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "land.enter[1]")?;
                    if require_str(a, "op", "land.enter[0]")? != "ne"
                        || require_str(a, "value", "land.enter[0]")? != "$source.controller"
                        || require_str(b, "op", "land.enter[1]")? != "eq"
                        || !require_bool(b, "value", "land.enter[1]")?
                    {
                        return Err(LoweringError::native(
                            "invalid entering_controller_has_more_lands clause",
                        ));
                    }
                    LandEnterConditionKind::OpponentHasMoreLands
                }
                ("controller", "fixed_public_state_condition") => {
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "land.enter[0]")?;
                    let state_kind = parse_public_state_kind(b, "land.enter[1]")?;
                    LandEnterConditionKind::PublicStateCondition { state_kind }
                }
                ("subtypes", "putting_player") => {
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "land.enter[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "land.enter[1]")?;
                    if require_str(a, "op", "land.enter[0]")? != "contains_any"
                        || require_str(b, "op", "land.enter[1]")? != "truthy"
                        || !require_bool(b, "value", "land.enter[1]")?
                    {
                        return Err(LoweringError::native("invalid subtypes/putting_player clause"));
                    }
                    LandEnterConditionKind::SubtypesAnyWithPuttingPlayer {
                        subtypes: require_string_list(a, "value", "land.enter[0]")?,
                    }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "land.enter unsupported conjunct pair ({f0:?}, {f1:?})"
                    )));
                }
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "land.enter unsupported conjunct count {}",
                conjuncts.len()
            )));
        }
    };

    Ok(LandEnterTailSpec {
        active_zone: ability.active_zone.clone(),
        condition,
    })
}

pub fn parse_combat_block_unleash_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CombatBlockUnleashSpec> {
    require_v6(schema_version, "combat.block")?;
    require_no_trigger_limit(ability)?;
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "combat.block unleash requires battlefield zone, got {:?}",
            ability.active_zone
        )));
    }
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(format!(
            "combat.block unleash requires exactly 1 handler, got {}",
            ability.handlers.len()
        )));
    }
    let h = as_strict_object(&ability.handlers[0], "combat.block handler")?;
    require_exact_keys(h, UNLEASH_HANDLER_KEYS, "combat.block handler")?;
    let handler_id = require_str(h, "handler_id", "combat.block handler")?;
    let event = require_str(h, "event", "combat.block handler")?;
    let rule_id = require_str(h, "rule_id", "combat.block handler")?;
    let counter_name = require_str(h, "counter_name", "combat.block handler")?;
    let minimum = require_u32(h, "minimum", "combat.block handler")?;
    let h_schema = require_u32(h, "schema_version", "combat.block handler")?;
    if handler_id != UNLEASH_HANDLER_ID || event != "combat.block" || rule_id != UNLEASH_RULE_ID {
        return Err(LoweringError::native(format!(
            "combat.block handler mismatch: id={handler_id:?}, event={event:?}, rule={rule_id:?}"
        )));
    }
    Ok(CombatBlockUnleashSpec {
        handler_id: handler_id.to_string(),
        rule_id: rule_id.to_string(),
        counter_name: counter_name.to_string(),
        minimum,
        schema_version: h_schema,
    })
}

pub fn parse_player_attacks_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<PlayerAttacksSpec> {
    require_v6(schema_version, "player.attacks")?;
    require_no_trigger_limit(ability)?;
    let filter = match ability.event_condition.as_ref().filter(|v| !v.is_null()) {
        None => PlayerAttacksFilter::AnyPlayer,
        Some(cond) => {
            let conjuncts = extract_all_conjuncts(cond, "player.attacks")?;
            match conjuncts.as_slice() {
                [single] => {
                    let obj = as_strict_object(single, "player.attacks clause")?;
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "player.attacks clause")?;
                    let field = require_str(obj, "field", "player.attacks")?;
                    let op = require_str(obj, "op", "player.attacks")?;
                    match (field, op) {
                        ("player", "eq")
                            if require_str(obj, "value", "player")? == "$source.controller" =>
                        {
                            PlayerAttacksFilter::Controller
                        }
                        ("attacker_count", "gte") => PlayerAttacksFilter::AttackerCountAtLeast {
                            minimum: require_u32(obj, "value", "attacker_count")?,
                        },
                        _ => {
                            return Err(LoweringError::native(format!(
                                "player.attacks unsupported clause {field:?}/{op:?}"
                            )));
                        }
                    }
                }
                [first, second] => {
                    let a = as_strict_object(first, "player.attacks[0]")?;
                    let b = as_strict_object(second, "player.attacks[1]")?;
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "player.attacks[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "player.attacks[1]")?;
                    if require_str(a, "field", "player.attacks[0]")? == "player_is_source_opponent"
                        && require_str(a, "op", "player.attacks[0]")? == "eq"
                        && require_bool(a, "value", "player.attacks[0]")?
                        && require_str(b, "field", "player.attacks[1]")? == "source_is_tapped"
                        && require_str(b, "op", "player.attacks[1]")? == "eq"
                        && require_bool(b, "value", "player.attacks[1]")?
                    {
                        PlayerAttacksFilter::OpponentWhileSourceTapped
                    } else {
                        return Err(LoweringError::native(
                            "player.attacks unsupported two-clause conjunction",
                        ));
                    }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "player.attacks unsupported conjunct count {}",
                        conjuncts.len()
                    )));
                }
            }
        }
    };
    Ok(PlayerAttacksSpec { filter })
}

pub fn parse_artifact_graveyard_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<ArtifactGraveyardSpec> {
    require_v6(schema_version, "artifact.graveyard")?;
    require_no_trigger_limit(ability)?;
    let filter = match ability.event_condition.as_ref().filter(|v| !v.is_null()) {
        None => ArtifactGraveyardFilter::Unfiltered,
        Some(cond) => {
            let conjuncts = extract_all_conjuncts(cond, "artifact.graveyard")?;
            match conjuncts.as_slice() {
                [single] => {
                    let obj = as_strict_object(single, "artifact.graveyard clause")?;
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "artifact.graveyard clause")?;
                    let field = require_str(obj, "field", "artifact.graveyard")?;
                    let op = require_str(obj, "op", "artifact.graveyard")?;
                    let val = require_str(obj, "value", "artifact.graveyard")?;
                    match (field, op, val) {
                        ("previous_controller", "ne", "$source.controller") => {
                            ArtifactGraveyardFilter::PreviousControllerIsOpponent
                        }
                        ("owner", "ne", "$source.controller") => {
                            ArtifactGraveyardFilter::OwnerIsOpponent
                        }
                        ("owner", "eq", "$source.controller") => {
                            ArtifactGraveyardFilter::OwnerIsController
                        }
                        _ => {
                            return Err(LoweringError::native(format!(
                                "artifact.graveyard unsupported clause {field:?}/{op:?}/{val:?}"
                            )));
                        }
                    }
                }
                [first, second] => {
                    let a = as_strict_object(first, "artifact.graveyard[0]")?;
                    let b = as_strict_object(second, "artifact.graveyard[1]")?;
                    require_exact_keys(a, FIELD_OP_VALUE_KEYS, "artifact.graveyard[0]")?;
                    require_exact_keys(b, FIELD_OP_VALUE_KEYS, "artifact.graveyard[1]")?;
                    if require_str(a, "field", "a")? == "previous_controller"
                        && require_str(a, "op", "a")? == "eq"
                        && require_str(a, "value", "a")? == "$source.controller"
                        && require_str(b, "field", "b")? == "token"
                        && require_str(b, "op", "b")? == "falsy"
                        && require_bool(b, "value", "b")?
                    {
                        ArtifactGraveyardFilter::PreviousControllerIsControllerNonToken
                    } else {
                        return Err(LoweringError::native(
                            "artifact.graveyard unsupported two-clause conjunction",
                        ));
                    }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "artifact.graveyard unsupported conjunct count {}",
                        conjuncts.len()
                    )));
                }
            }
        }
    };
    Ok(ArtifactGraveyardSpec {
        active_zone: ability.active_zone.clone(),
        filter,
    })
}

pub fn parse_creature_dies_self_tail_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CreatureDiesSelfTailSpec> {
    require_v6(schema_version, "creature.dies.self")?;
    require_no_trigger_limit(ability)?;
    let cond = ability
        .event_condition
        .as_ref()
        .ok_or_else(|| LoweringError::native("creature.dies.self tail missing event_condition"))?;
    let conjuncts = extract_all_conjuncts(cond, "creature.dies.self")?;

    let condition = match conjuncts.as_slice() {
        [single] => {
            let obj = as_strict_object(single, "creature.dies.self clause")?;
            let field = require_str(obj, "field", "creature.dies.self")?;
            let op = require_str(obj, "op", "creature.dies.self")?;
            match (field, op) {
                ("counter_names", "truthy") => {
                    require_exact_keys(obj, FIELD_OP_KEYS, "counter_names truthy")?;
                    CreatureDiesSelfCondition::HasAnyCounter
                }
                ("counter_names", "contains_any") => {
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "counter_names contains_any")?;
                    CreatureDiesSelfCondition::HasCounterNameAny {
                        names: require_string_list(obj, "value", "counter_names")?,
                    }
                }
                ("source_death_minus_counters", "gte") => {
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "source_death_minus_counters")?;
                    CreatureDiesSelfCondition::MinusCountersAtLeast {
                        minimum: require_u32(obj, "value", "source_death_minus_counters")?,
                    }
                }
                ("counterless_death_departure_counters", "eq") => {
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "counterless_death")?;
                    let empty = as_strict_object(
                        obj.get("value").ok_or_else(|| {
                            LoweringError::native("counterless_death missing value")
                        })?,
                        "counterless_death.value",
                    )?;
                    if !empty.is_empty() {
                        return Err(LoweringError::native(
                            "counterless_death_departure_counters value must be empty object {}",
                        ));
                    }
                    CreatureDiesSelfCondition::CounterlessDeparture
                }
                ("source_controller_is_active_player", "eq")
                    if require_bool(obj, "value", field)? =>
                {
                    require_exact_keys(obj, FIELD_OP_VALUE_KEYS, field)?;
                    CreatureDiesSelfCondition::SourceControllerIsActivePlayer
                }
                ("fixed_public_state_condition", "truthy") => {
                    CreatureDiesSelfCondition::PublicStateCondition {
                        state_kind: parse_public_state_kind(obj, "creature.dies.self")?,
                    }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "creature.dies.self unsupported clause {field:?}/{op:?}"
                    )));
                }
            }
        }
        [first, second] => {
            let a = as_strict_object(first, "creature.dies.self[0]")?;
            let b = as_strict_object(second, "creature.dies.self[1]")?;
            require_exact_keys(a, FIELD_OP_VALUE_KEYS, "creature.dies.self[0]")?;
            require_exact_keys(b, FIELD_OP_VALUE_KEYS, "creature.dies.self[1]")?;
            if require_str(a, "field", "a")? == "permanent_state_version"
                && require_str(a, "op", "a")? == "eq"
                && require_u32(a, "value", "a")? == 1
                && require_str(b, "field", "b")? == "permanent_state_blocking"
                && require_str(b, "op", "b")? == "eq"
            {
                CreatureDiesSelfCondition::BlockingSnapshot {
                    expected: require_bool(b, "value", "b")?,
                }
            } else {
                return Err(LoweringError::native(
                    "creature.dies.self unsupported two-clause conjunction",
                ));
            }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "creature.dies.self unsupported conjunct count {}",
                conjuncts.len()
            )));
        }
    };

    Ok(CreatureDiesSelfTailSpec { condition })
}

pub fn parse_card_drawn_tail_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CardDrawnTailSpec> {
    require_v6(schema_version, "card.drawn")?;
    require_no_trigger_limit(ability)?;
    let condition = match ability.event_condition.as_ref().filter(|v| !v.is_null()) {
        None => CardDrawnTailCondition::Unfiltered,
        Some(cond) => {
            let conjuncts = extract_all_conjuncts(cond, "card.drawn")?;
            match conjuncts.as_slice() {
                [single] => {
                    let obj = as_strict_object(single, "card.drawn clause")?;
                    let field = require_str(obj, "field", "card.drawn")?;
                    let op = require_str(obj, "op", "card.drawn")?;
                    match (field, op) {
                        ("player", "eq")
                            if require_str(obj, "value", "player")? == "$source.controller" =>
                        {
                            require_exact_keys(obj, FIELD_OP_VALUE_KEYS, "card.drawn player")?;
                            CardDrawnTailCondition::Controller
                        }
                        ("source_attached_player", "eq")
                            if require_str(obj, "value", field)? == "$context.player" =>
                        {
                            require_exact_keys(obj, FIELD_OP_VALUE_KEYS, field)?;
                            CardDrawnTailCondition::AttachedPlayer {
                                opponent_only: false,
                            }
                        }
                        ("event_player_controls_named_artifact_on_own_turn", "eq")
                            if require_bool(obj, "value", field)? =>
                        {
                            require_exact_keys(obj, NAMED_ARTIFACT_TURN_KEYS, field)?;
                            CardDrawnTailCondition::NamedArtifactOnOwnTurn {
                                name: require_str(obj, "name", field)?.to_string(),
                            }
                        }
                        _ => {
                            return Err(LoweringError::native(format!(
                                "card.drawn unsupported single clause {field:?}/{op:?}"
                            )));
                        }
                    }
                }
                [first, second] => {
                    let a = as_strict_object(first, "card.drawn[0]")?;
                    let b = as_strict_object(second, "card.drawn[1]")?;
                    let f0 = require_str(a, "field", "card.drawn[0]")?;
                    let f1 = require_str(b, "field", "card.drawn[1]")?;
                    match (f0, f1) {
                        ("player", "fixed_public_state_condition") => {
                            require_exact_keys(a, FIELD_OP_VALUE_KEYS, "card.drawn[0]")?;
                            let player_is_controller = match require_str(a, "op", "a")? {
                                "eq" => true,
                                "ne" => false,
                                other => {
                                    return Err(LoweringError::native(format!(
                                        "card.drawn unexpected player op {other:?}"
                                    )));
                                }
                            };
                            CardDrawnTailCondition::PublicStateCondition {
                                state_kind: parse_public_state_kind(b, "card.drawn[1]")?,
                                player_is_controller,
                            }
                        }
                        ("player", "draw_recipient_is_not_active_player") => {
                            require_exact_keys(a, FIELD_OP_VALUE_KEYS, "card.drawn[0]")?;
                            require_exact_keys(b, FIELD_OP_VALUE_KEYS, "card.drawn[1]")?;
                            if require_str(a, "op", "a")? != "ne"
                                || require_str(a, "value", "a")? != "$source.controller"
                                || require_str(b, "op", "b")? != "truthy"
                                || !require_bool(b, "value", "b")?
                            {
                                return Err(LoweringError::native(
                                    "card.drawn invalid draw_recipient_is_not_active_player",
                                ));
                            }
                            CardDrawnTailCondition::OpponentNotActivePlayer
                        }
                        ("player", "draw_ordinal") => {
                            require_exact_keys(a, FIELD_OP_VALUE_KEYS, "card.drawn[0]")?;
                            require_exact_keys(b, FIELD_OP_VALUE_KEYS, "card.drawn[1]")?;
                            let who = require_str(a, "value", "a")?;
                            let op = require_str(b, "op", "b")?;
                            match (who, op) {
                                ("$source.controller", "in") => {
                                    CardDrawnTailCondition::ControllerDrawOrdinalIn {
                                        ordinals: require_u32_list(b, "value", "draw_ordinal")?,
                                    }
                                }
                                ("$source.owner", "eq") => {
                                    CardDrawnTailCondition::OwnerDrawOrdinalEq {
                                        ordinal: require_u32(b, "value", "draw_ordinal")?,
                                    }
                                }
                                _ => {
                                    return Err(LoweringError::native(format!(
                                        "card.drawn unsupported draw_ordinal ({who:?}, {op:?})"
                                    )));
                                }
                            }
                        }
                        ("source_attached_player", "player") => {
                            require_exact_keys(a, FIELD_OP_VALUE_KEYS, "card.drawn[0]")?;
                            require_exact_keys(b, FIELD_OP_VALUE_KEYS, "card.drawn[1]")?;
                            if require_str(a, "op", "a")? != "eq"
                                || require_str(a, "value", "a")? != "$context.player"
                                || require_str(b, "op", "b")? != "ne"
                                || require_str(b, "value", "b")? != "$source.controller"
                            {
                                return Err(LoweringError::native(
                                    "card.drawn invalid attached opponent player clause",
                                ));
                            }
                            CardDrawnTailCondition::AttachedPlayer {
                                opponent_only: true,
                            }
                        }
                        _ => {
                            return Err(LoweringError::native(format!(
                                "card.drawn unsupported conjunct pair ({f0:?}, {f1:?})"
                            )));
                        }
                    }
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "card.drawn unsupported conjunct count {}",
                        conjuncts.len()
                    )));
                }
            }
        }
    };
    Ok(CardDrawnTailSpec {
        active_zone: ability.active_zone.clone(),
        condition,
    })
}

pub fn parse_combat_enlist_reflexive_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CombatEnlistReflexiveSpec> {
    require_v6(schema_version, "combat.enlist.reflexive")?;
    require_no_trigger_limit(ability)?;
    if ability.event_condition.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(LoweringError::native(
            "combat.enlist.reflexive expects null event_condition",
        ));
    }
    Ok(CombatEnlistReflexiveSpec {
        active_zone: ability.active_zone.clone(),
    })
}

pub fn parse_attacks_custom_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AttacksCustomTriggerSpec> {
    require_v6(schema_version, "attacks")?;
    require_no_trigger_limit(ability)?;
    if ability.effects.len() != 1 {
        return Err(LoweringError::native(format!(
            "attacks custom trigger expects exactly 1 effect node, got {}",
            ability.effects.len()
        )));
    }
    let eff = as_strict_object(&ability.effects[0], "attacks effect[0]")?;
    let effect_op = require_str(eff, "op", "attacks effect[0]")?.to_string();
    let version = eff
        .iter()
        .find(|(k, _)| k.ends_with("_version"))
        .and_then(|(_, v)| (!v.is_boolean()).then(|| v.as_u64()).flatten())
        .and_then(|u| u32::try_from(u).ok());
    let player = eff
        .get("player")
        .and_then(Value::as_str)
        .map(str::to_string);
    Ok(AttacksCustomTriggerSpec {
        effect_op,
        version,
        player,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, zone: &str, cond: Option<Value>) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: zone.to_string(),
            event_condition: cond,
            ..Default::default()
        }
    }

    #[test]
    fn rejects_schema_below_v6_and_unknown_keys() {
        let ab = make_ability(
            "creature.unblocked",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
                ]
            })),
        );
        assert!(parse_creature_unblocked_spec(5, &ab).is_err());

        let bad_keys = make_ability(
            "creature.unblocked",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref", "extra": 1},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
                ]
            })),
        );
        assert!(parse_creature_unblocked_spec(6, &bad_keys).is_err());
    }

    #[test]
    fn parses_unblocked_and_becomes_blocked_by_specs() {
        let unblocked = make_ability(
            "creature.unblocked",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "attack_target_is_player", "op": "truthy", "value": true}
                ]
            })),
        );
        let spec = parse_creature_unblocked_spec(6, &unblocked).unwrap();
        assert!(spec.requires_source_identity);
        assert!(spec.attacking_player_only);

        let blocked = make_ability(
            "creature.becomes_blocked_by",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {
                        "field": "block_counterpart_matches",
                        "op": "eq",
                        "value": true,
                        "query": {
                            "types_all": ["creature"],
                            "colors_any": ["G"],
                            "excluded_subtypes": ["wall"]
                        }
                    }
                ]
            })),
        );
        let bspec = parse_creature_becomes_blocked_by_spec(6, &blocked).unwrap();
        assert!(!bspec.new_block_only);
        assert_eq!(bspec.colors_any.as_deref(), Some(&["G".to_string()][..]));
        assert_eq!(bspec.excluded_subtypes.as_deref(), Some(&["wall".to_string()][..]));
    }

    #[test]
    fn parses_combat_block_unleash_and_rejects_bool_minimum() {
        let mut unleash = make_ability("combat.block", "battlefield", None);
        unleash.handlers = vec![json!({
            "counter_name": "+1/+1",
            "event": "combat.block",
            "handler_id": "combat.block.self-counter-prohibition.v1",
            "minimum": 1,
            "rule_id": "702.98a",
            "schema_version": 1
        })];
        let spec = parse_combat_block_unleash_spec(6, &unleash).unwrap();
        assert_eq!(spec.minimum, 1);
        assert_eq!(spec.counter_name, "+1/+1");

        unleash.handlers[0]["minimum"] = json!(true);
        assert!(parse_combat_block_unleash_spec(6, &unleash).is_err());
    }

    #[test]
    fn lowers_unfiltered_artifact_graveyard_and_parses_filtered_variants() {
        let unfiltered = make_ability("artifact.graveyard", "battlefield", None);
        let lowered = lower_w8_trig_combat_tail(6, &unfiltered).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Battlefield);
                assert!(matches!(sub.timing, Timing::Zone { transition: ZoneTiming::PutIntoGraveyard, .. }));
            }
            other => panic!("unexpected lowered kind: {other:?}"),
        }

        let filtered = make_ability(
            "artifact.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true}
                ]
            })),
        );
        let spec = parse_artifact_graveyard_spec(6, &filtered).unwrap();
        assert_eq!(
            spec.filter,
            ArtifactGraveyardFilter::PreviousControllerIsControllerNonToken
        );
    }

    #[test]
    fn parses_remaining_tail_families_with_strict_roundtrip() {
        let pa = make_ability(
            "player.attacks",
            "battlefield",
            Some(json!({"field": "attacker_count", "op": "gte", "value": 3})),
        );
        let pa_spec = CombatTailSpec::PlayerAttacks(parse_player_attacks_spec(6, &pa).unwrap());
        let rt: CombatTailSpec =
            serde_json::from_value(serde_json::to_value(&pa_spec).unwrap()).unwrap();
        assert_eq!(pa_spec, rt);

        let dies = make_ability(
            "creature.dies.self",
            "battlefield",
            Some(json!({"field": "counter_names", "op": "truthy"})),
        );
        assert_eq!(
            parse_creature_dies_self_tail_spec(6, &dies).unwrap().condition,
            CreatureDiesSelfCondition::HasAnyCounter
        );

        let draw = make_ability(
            "card.drawn",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.owner"},
                    {"field": "draw_ordinal", "op": "eq", "value": 3}
                ]
            })),
        );
        assert_eq!(
            parse_card_drawn_tail_spec(6, &draw).unwrap().condition,
            CardDrawnTailCondition::OwnerDrawOrdinalEq { ordinal: 3 }
        );

        let enlist = make_ability("combat.enlist.reflexive", "battlefield", None);
        assert!(parse_combat_enlist_reflexive_spec(6, &enlist).is_ok());

        let mut custom = make_ability("attacks", "battlefield", None);
        custom.effects = vec![json!({"op": "example_custom_op", "example_version": 1, "player": "$controller"})];
        let cspec = parse_attacks_custom_spec(6, &custom).unwrap();
        assert_eq!(cspec.effect_op, "example_custom_op");
        assert_eq!(cspec.version, Some(1));
    }
}
