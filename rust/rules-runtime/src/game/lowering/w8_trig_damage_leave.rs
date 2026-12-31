//! W8_HOOKLIST:
//! Wave 8G zero-compile additive lowering submodule covering the 4 residual
//! trigger-envelope blockers mined from `np_project_v6_wave7_final/results.jsonl`
//! joined with `corpus_enriched_jsonl` (152 distinct cards / 154 findings total;
//! 149 commander-legal cards / 151 commander-legal findings):
//! 1. `unsupported damage.dealt trigger envelope (active_zone="battlefield")`
//!    (40 commander-legal cards / 42 total findings)
//! 2. `unsupported ability envelope for event "creature.dies"`
//!    (41 commander-legal cards / 42 findings)
//! 3. `unsupported ability envelope for event "permanent.leave"`
//!    (42 commander-legal cards / 43 commander-legal findings / 44 total)
//! 4. `unsupported damage.dealt.self trigger envelope (active_zone="battlefield")`
//!    (26 commander-legal cards / 26 findings: 20 `renown` keyword triggers +
//!    6 `fixed_public_state_condition` intervening triggers)
//!
//! ### Module status & ownership (`w8_dedupe_audit.md`)
//! Already declared as `#[allow(dead_code)] pub mod w8_trig_damage_leave;` in
//! `rust/rules-runtime/src/game/lowering/mod.rs` (line 178).
//!
//! `w8_trig_dies_combat.rs` is the **live winner** for shared `damage.dealt`,
//! `damage.received`, `creature.dies`, `permanent.graveyard`, and
//! `permanent.leave` envelopes. This module is strictly a **fallback residual
//! handler**:
//! - Handles `damage.dealt.self` (not covered by `w8_trig_dies_combat.rs`).
//! - Handles residual `damage.dealt`, `creature.dies`, and `permanent.leave`
//!   envelopes only after `w8_trig_dies_combat::lower_w8_trig_dies_combat`
//!   returns `Ok(None)`.
//! - Returns `Ok(None)` for `damage.received` and `permanent.graveyard`.
//!
//! ### Exact hook for `rust/rules-runtime/src/game/lowering/triggers.rs`
//! Inside `lower_trigger(ctx, ability)`, **strictly after**
//! `super::w8_trig_dies_combat::lower_w8_trig_dies_combat(schema_version, ability)?`
//! returns `Ok(None)` (and after `lower_legacy_trigger(...)` if emitting a
//! fail-closed diagnostic so legacy matchers and existing `is_none()` tests
//! such as `bad_dies_tapped` / `bad_leave_dest` stay intact):
//! ```rust,ignore
//! if schema_version >= 6 {
//!     if let Some(spec) =
//!         super::w8_trig_damage_leave::parse_damage_or_leave_trigger(schema_version, ability)?
//!     {
//!         // Caller converts `DamageLeaveTriggerSpec` into runtime `TriggerEvent`
//!         // once corresponding runtime variants land. Never drops clauses.
//!         return Err(LoweringError::native(format!(
//!             "unsupported {} trigger envelope (w8g_spec={})",
//!             ability.event,
//!             spec.kind_tag()
//!         )));
//!     }
//! }
//! ```
//!
//! ### Safety invariants
//! - Strictly gated on `schema_version >= 6`.
//! - Every typed spec struct carries `#[serde(deny_unknown_fields)]`.
//! - Exact-key validators reject unknown JSON keys, non-object envelopes, and
//!   bool/integer conflation.
//! - Zero card-name dispatch, zero `todo!`/`unimplemented!`, zero dropped clauses.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};
use super::input::AbilityIR;

pub const EVENT_DAMAGE_DEALT: &str = "damage.dealt";
pub const EVENT_DAMAGE_DEALT_SELF: &str = "damage.dealt.self";
pub const EVENT_CREATURE_DIES: &str = "creature.dies";
pub const EVENT_PERMANENT_LEAVE: &str = "permanent.leave";

const MAX_CONDITION_DEPTH: usize = 8;

/// Normalized active zone accepted by this module.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerActiveZone {
    Battlefield,
    Graveyard,
}

/// Top-level strict typed spec emitted for the 4 Wave 8G trigger classes.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "spec_kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageLeaveTriggerSpec {
    RenownSelfDamage(RenownSelfDamageSpec),
    SelfDamagePublicState(SelfDamagePublicStateSpec),
    DamageDealtSnapshot(DamageDealtSnapshotSpec),
    CreatureDiesSnapshot(CreatureDiesSnapshotSpec),
    PermanentLeaveSnapshot(PermanentLeaveSnapshotSpec),
}

impl DamageLeaveTriggerSpec {
    pub fn kind_tag(&self) -> &'static str {
        match self {
            Self::RenownSelfDamage(_) => "renown_self_damage",
            Self::SelfDamagePublicState(_) => "self_damage_public_state",
            Self::DamageDealtSnapshot(_) => "damage_dealt_snapshot",
            Self::CreatureDiesSnapshot(_) => "creature_dies_snapshot",
            Self::PermanentLeaveSnapshot(_) => "permanent_leave_snapshot",
        }
    }
}

/// `damage.dealt.self` renown keyword trigger (`handlers[0].fragment.kind == "damage_keyword_trigger"`).
/// Matches 20/26 commander-legal `damage.dealt.self` cards (amounts observed: 1, 2, 6).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RenownSelfDamageSpec {
    pub active_zone: TriggerActiveZone,
    pub amount: u32,
    pub handler_schema_version: u32,
    pub fragment_schema_version: u32,
}

/// Raw `handlers[]` entry for `damage_keyword_trigger`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RawHandlerEntry {
    pub event: String,
    pub fragment: RawDamageKeywordFragment,
    pub handler_id: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RawDamageKeywordFragment {
    pub kind: String,
    pub value: RawRenownValue,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RawRenownValue {
    pub amount: u32,
    pub kind: String,
    pub schema_version: u32,
}

/// `damage.dealt.self` intervening `fixed_public_state_condition` trigger.
/// Matches 6/26 commander-legal `damage.dealt.self` cards.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelfDamagePublicStateSpec {
    pub active_zone: TriggerActiveZone,
    pub requires_combat_damage_to_player: bool,
    pub public_condition_kind: String,
    pub public_condition_schema_version: u32,
    pub amount: Option<u32>,
    pub fact: Option<String>,
}

/// Structured sub-classification for `damage.dealt` (`active_zone = "battlefield"`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageDealtEnvelopeKind {
    CombatPlayerSubtypeFilter,
    CombatPlayerArtifactCreature,
    CombatPlayerPowerAboveBase,
    CombatPlayerGoadedOpponent,
    CombatPlayerDealerEnteredThisTurn,
    CombatPlayerTurnedFaceUpThisTurn,
    CombatPlayerSourceOrSubtypeBatch,
    CombatPlayerAttachedActiveTurn,
    CombatPlayerEnchantedOrSource,
    DamageToControllerFromOpponentOrOwner,
    DamageToSelfPermanent,
    DamagePlayerAmountThreshold,
    MultiEventSubscription,
    UnfilteredOrOther,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageDealtSnapshotSpec {
    pub active_zone: TriggerActiveZone,
    pub kind: DamageDealtEnvelopeKind,
    pub has_batch_coverage: bool,
    pub has_trigger_limit: bool,
    pub clause_count: usize,
    pub field_names: Vec<String>,
}

/// Structured sub-classification for `creature.dies`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDiesEnvelopeKind {
    SourceDealtDamageThisTurn,
    FixedPublicStateCondition,
    PermanentStateSnapshot,
    DepartureCounterSnapshot,
    CounterNamesPredicate,
    SourceAnnotationPredicate,
    AloneCombatDeathSnapshot,
    PowerOrToughnessDisjunction,
    ExcludedKeywordPredicate,
    ActivePlayerControllerGate,
    OwnerOrControllerObserver,
    MultiEventSubscription,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureDiesSnapshotSpec {
    pub active_zone: TriggerActiveZone,
    pub kind: CreatureDiesEnvelopeKind,
    pub has_intervening_condition: bool,
    pub clause_count: usize,
    pub field_names: Vec<String>,
}

/// Structured sub-classification for `permanent.leave`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PermanentLeaveEnvelopeKind {
    SelfToGraveyard,
    SelfToGraveyardOrExile,
    SelfOrOtherToGraveyardOrExile,
    DepartureCounterSnapshot,
    PermanentStateSnapshot,
    DestinationSetFilter,
    DestinationExcludedGraveyard,
    AttachedPermanentDeparture,
    CounterNamesFilter,
    ActivePlayerControllerGate,
    OtherLegendaryToGraveyard,
    NonCreatureToHand,
    OtherNonLandToHand,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentLeaveSnapshotSpec {
    pub active_zone: TriggerActiveZone,
    pub kind: PermanentLeaveEnvelopeKind,
    pub has_trigger_limit: bool,
    pub clause_count: usize,
    pub field_names: Vec<String>,
}

/// Strict typed parser for Wave 8G `damage.dealt`, `damage.dealt.self`,
/// `creature.dies`, and `permanent.leave` envelopes.
///
/// Returns `Ok(None)` for unrelated events or `schema_version < 6`.
/// Returns `Err(LoweringError)` on malformed JSON shapes, unknown keys, or
/// inconsistent field types (never drops clauses).
pub fn parse_damage_or_leave_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<DamageLeaveTriggerSpec>> {
    if schema_version < 6 {
        return Ok(None);
    }
    match ability.event.as_str() {
        EVENT_DAMAGE_DEALT_SELF => parse_damage_dealt_self(ability).map(Some),
        EVENT_DAMAGE_DEALT => parse_damage_dealt(ability).map(Some),
        EVENT_CREATURE_DIES => parse_creature_dies(ability).map(Some),
        EVENT_PERMANENT_LEAVE => parse_permanent_leave(ability).map(Some),
        _ => Ok(None),
    }
}

fn require_exact_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    context: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{context}: unexpected key {key:?}"
            )));
        }
    }
    Ok(())
}

fn parse_active_zone(zone: &str, allow_graveyard: bool) -> LoweringResult<TriggerActiveZone> {
    match zone {
        "battlefield" => Ok(TriggerActiveZone::Battlefield),
        "graveyard" if allow_graveyard => Ok(TriggerActiveZone::Graveyard),
        other => Err(LoweringError::native(format!(
            "unsupported active_zone {other:?} for wave8g trigger envelope"
        ))),
    }
}

fn require_strict_bool(value: &Value, expected: bool, context: &str) -> LoweringResult<()> {
    match value.as_bool() {
        Some(v) if v == expected => Ok(()),
        Some(v) => Err(LoweringError::native(format!(
            "{context}: expected bool {expected}, got {v}"
        ))),
        None => Err(LoweringError::native(format!(
            "{context}: expected strict bool, got non-bool"
        ))),
    }
}

fn parse_strict_u32(value: &Value, context: &str) -> LoweringResult<u32> {
    if value.is_boolean() {
        return Err(LoweringError::native(format!(
            "{context}: expected unsigned integer, got bool"
        )));
    }
    let raw = value
        .as_u64()
        .ok_or_else(|| LoweringError::native(format!("{context}: expected unsigned integer")))?;
    u32::try_from(raw)
        .map_err(|_| LoweringError::native(format!("{context}: integer out of u32 range")))
}

fn collect_condition_fields(
    node: &Value,
    depth: usize,
    fields: &mut Vec<String>,
    clause_count: &mut usize,
) -> LoweringResult<()> {
    if depth > MAX_CONDITION_DEPTH {
        return Err(LoweringError::native(
            "wave8g trigger condition exceeds max nesting depth",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("wave8g trigger condition node must be a JSON object")
    })?;

    if map.len() == 1 && map.contains_key("all") {
        let items = map["all"].as_array().ok_or_else(|| {
            LoweringError::native("wave8g trigger 'all' clause must be an array")
        })?;
        for item in items {
            collect_condition_fields(item, depth + 1, fields, clause_count)?;
        }
        return Ok(());
    }
    if map.len() == 1 && map.contains_key("any") {
        let items = map["any"].as_array().ok_or_else(|| {
            LoweringError::native("wave8g trigger 'any' clause must be an array")
        })?;
        for item in items {
            collect_condition_fields(item, depth + 1, fields, clause_count)?;
        }
        return Ok(());
    }
    if map.len() == 1 && map.contains_key("not") {
        return collect_condition_fields(&map["not"], depth + 1, fields, clause_count);
    }
    if map.len() == 1 && map.contains_key("event_subscriptions") {
        let subs = map["event_subscriptions"].as_array().ok_or_else(|| {
            LoweringError::native("wave8g trigger 'event_subscriptions' must be an array")
        })?;
        for sub in subs {
            let sub_map = sub.as_object().ok_or_else(|| {
                LoweringError::native("wave8g event_subscriptions entry must be an object")
            })?;
            require_exact_keys(
                sub_map,
                &["event", "condition"],
                "wave8g event_subscriptions entry",
            )?;
            let _ = sub_map
                .get("event")
                .and_then(Value::as_str)
                .ok_or_else(|| {
                    LoweringError::native("wave8g event_subscriptions entry requires string event")
                })?;
            if let Some(sub_cond) = sub_map.get("condition")
                && !sub_cond.is_null()
            {
                collect_condition_fields(sub_cond, depth + 1, fields, clause_count)?;
            }
        }
        push_unique(fields, "event_subscriptions".to_string());
        *clause_count += 1;
        return Ok(());
    }

    require_exact_keys(
        map,
        &["field", "op", "value", "condition"],
        "wave8g predicate leaf",
    )?;
    let field = map
        .get("field")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("wave8g predicate leaf requires string field"))?;
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("wave8g predicate leaf requires string op"))?;
    if op.is_empty() {
        return Err(LoweringError::native(
            "wave8g predicate leaf op cannot be empty",
        ));
    }
    if let Some(val) = map.get("value") {
        if val.is_null() && op != "eq" && op != "ne" {
            return Err(LoweringError::native(format!(
                "wave8g predicate leaf {field:?} uses null value with op {op:?}"
            )));
        }
    }
    push_unique(fields, field.to_string());
    *clause_count += 1;
    Ok(())
}

fn push_unique(items: &mut Vec<String>, value: String) {
    if !items.iter().any(|existing| existing == &value) {
        items.push(value);
    }
}

fn has_field(fields: &[String], name: &str) -> bool {
    fields.iter().any(|f| f == name)
}

fn extract_public_state_leaf<'a>(node: &'a Value) -> LoweringResult<Option<&'a Map<String, Value>>> {
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage.dealt.self condition must be a JSON object")
    })?;
    if map.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition") {
        require_exact_keys(
            map,
            &["field", "op", "value", "condition"],
            "fixed_public_state_condition",
        )?;
        return Ok(Some(map));
    }
    if map.len() == 1 && map.contains_key("all") {
        let items = map["all"].as_array().ok_or_else(|| {
            LoweringError::native("damage.dealt.self 'all' clause must be an array")
        })?;
        for item in items {
            if let Some(found) = extract_public_state_leaf(item)? {
                return Ok(Some(found));
            }
        }
    }
    Ok(None)
}

fn parse_damage_dealt_self(ability: &AbilityIR) -> LoweringResult<DamageLeaveTriggerSpec> {
    let active_zone = parse_active_zone(&ability.active_zone, false)?;
    if ability.trigger_limit.is_some() {
        return Err(LoweringError::native(
            "damage.dealt.self wave8g envelope does not accept trigger_limit",
        ));
    }
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("damage.dealt.self wave8g envelope requires event_condition")
    })?;
    let cond_map = cond.as_object().ok_or_else(|| {
        LoweringError::native("damage.dealt.self event_condition must be a JSON object")
    })?;

    // Path 1: Renown keyword trigger (20/26 cards).
    if cond_map.get("field").and_then(Value::as_str)
        == Some("renown_combat_damage_player_unrenowned")
    {
        require_exact_keys(cond_map, &["field", "op"], "renown event_condition")?;
        if cond_map.get("op").and_then(Value::as_str) != Some("truthy") {
            return Err(LoweringError::native(
                "renown event_condition requires op == \"truthy\"",
            ));
        }
        if ability.handlers.len() != 1 {
            return Err(LoweringError::native(
                "renown event_condition requires exactly 1 handler entry",
            ));
        }
        let raw: RawHandlerEntry =
            serde_json::from_value(ability.handlers[0].clone()).map_err(|e| {
                LoweringError::native(format!("invalid renown handler entry: {e}"))
            })?;
        if raw.event != EVENT_DAMAGE_DEALT_SELF
            || raw.fragment.kind != "damage_keyword_trigger"
            || raw.fragment.value.kind != "renown"
        {
            return Err(LoweringError::native(
                "renown handler must match damage_keyword_trigger/renown on damage.dealt.self",
            ));
        }
        if raw.fragment.value.amount == 0 {
            return Err(LoweringError::native(
                "renown amount must be strictly positive",
            ));
        }
        return Ok(DamageLeaveTriggerSpec::RenownSelfDamage(
            RenownSelfDamageSpec {
                active_zone,
                amount: raw.fragment.value.amount,
                handler_schema_version: raw.schema_version,
                fragment_schema_version: raw.fragment.value.schema_version,
            },
        ));
    }

    // Path 2: Intervening fixed_public_state_condition (6/26 cards).
    let public_leaf = extract_public_state_leaf(cond)?.ok_or_else(|| {
        LoweringError::native(
            "unsupported damage.dealt.self envelope: expected renown or fixed_public_state_condition",
        )
    })?;
    if public_leaf.get("op").and_then(Value::as_str) != Some("truthy") {
        return Err(LoweringError::native(
            "fixed_public_state_condition requires op == \"truthy\"",
        ));
    }
    if let Some(val) = public_leaf.get("value") {
        require_strict_bool(val, true, "fixed_public_state_condition.value")?;
    }
    let inner = public_leaf
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("fixed_public_state_condition requires nested condition object")
        })?;
    let kind = inner
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| {
            LoweringError::native("fixed_public_state_condition.condition requires string kind")
        })?
        .to_string();
    let cond_schema_version = inner
        .get("schema_version")
        .ok_or_else(|| {
            LoweringError::native(
                "fixed_public_state_condition.condition requires schema_version",
            )
        })
        .and_then(|v| parse_strict_u32(v, "fixed_public_state_condition.schema_version"))?;
    let amount = match inner.get("amount") {
        None | Some(Value::Null) => None,
        Some(v) => Some(parse_strict_u32(v, "fixed_public_state_condition.amount")?),
    };
    let fact = match inner.get("fact") {
        None | Some(Value::Null) => None,
        Some(v) => Some(
            v.as_str()
                .ok_or_else(|| {
                    LoweringError::native("fixed_public_state_condition.fact must be string or null")
                })?
                .to_string(),
        ),
    };
    let mut fields = Vec::new();
    let mut clause_count = 0usize;
    collect_condition_fields(cond, 0, &mut fields, &mut clause_count)?;
    let requires_combat_damage_to_player = has_field(&fields, "combat")
        && has_field(&fields, "target_kind")
        && has_field(&fields, "source_logical_object_id");

    Ok(DamageLeaveTriggerSpec::SelfDamagePublicState(
        SelfDamagePublicStateSpec {
            active_zone,
            requires_combat_damage_to_player,
            public_condition_kind: kind,
            public_condition_schema_version: cond_schema_version,
            amount,
            fact,
        },
    ))
}

fn parse_damage_dealt(ability: &AbilityIR) -> LoweringResult<DamageLeaveTriggerSpec> {
    let active_zone = parse_active_zone(&ability.active_zone, false)?;
    let mut fields = Vec::new();
    let mut clause_count = 0usize;
    if let Some(cond) = ability.event_condition.as_ref() {
        collect_condition_fields(cond, 0, &mut fields, &mut clause_count)?;
    }
    let kind = if has_field(&fields, "event_subscriptions") {
        DamageDealtEnvelopeKind::MultiEventSubscription
    } else if has_field(&fields, "source_power_above_base") {
        DamageDealtEnvelopeKind::CombatPlayerPowerAboveBase
    } else if has_field(&fields, "goaded_creature_hit_opponent") {
        DamageDealtEnvelopeKind::CombatPlayerGoadedOpponent
    } else if has_field(&fields, "combat_damage_dealer_entered_this_turn") {
        DamageDealtEnvelopeKind::CombatPlayerDealerEnteredThisTurn
    } else if has_field(&fields, "source_turned_face_up_this_turn") {
        DamageDealtEnvelopeKind::CombatPlayerTurnedFaceUpThisTurn
    } else if has_field(&fields, "source_or_controlled_enchanted_combat_player") {
        DamageDealtEnvelopeKind::CombatPlayerEnchantedOrSource
    } else if has_field(&fields, "source_attachment_target_ref") {
        DamageDealtEnvelopeKind::CombatPlayerAttachedActiveTurn
    } else if has_field(&fields, "target") && has_field(&fields, "source_owner") {
        DamageDealtEnvelopeKind::DamageToControllerFromOpponentOrOwner
    } else if has_field(&fields, "target") && has_field(&fields, "target_logical_object_id") {
        DamageDealtEnvelopeKind::DamageToSelfPermanent
    } else if has_field(&fields, "amount") && has_field(&fields, "source_logical_object_id") {
        DamageDealtEnvelopeKind::CombatPlayerSourceOrSubtypeBatch
    } else if has_field(&fields, "amount") {
        DamageDealtEnvelopeKind::DamagePlayerAmountThreshold
    } else if has_field(&fields, "source_subtypes") {
        DamageDealtEnvelopeKind::CombatPlayerSubtypeFilter
    } else if has_field(&fields, "source_types") && has_field(&fields, "combat") {
        DamageDealtEnvelopeKind::CombatPlayerArtifactCreature
    } else {
        DamageDealtEnvelopeKind::UnfilteredOrOther
    };

    Ok(DamageLeaveTriggerSpec::DamageDealtSnapshot(
        DamageDealtSnapshotSpec {
            active_zone,
            kind,
            has_batch_coverage: ability.has_coverage("one_or_more_event_batch")
                || ability.has_coverage("cr-603-2c-one-or-more-batch"),
            has_trigger_limit: ability.trigger_limit.is_some(),
            clause_count,
            field_names: fields,
        },
    ))
}

fn parse_creature_dies(ability: &AbilityIR) -> LoweringResult<DamageLeaveTriggerSpec> {
    let active_zone = parse_active_zone(&ability.active_zone, true)?;
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("creature.dies wave8g envelope requires event_condition")
    })?;
    let mut fields = Vec::new();
    let mut clause_count = 0usize;
    collect_condition_fields(cond, 0, &mut fields, &mut clause_count)?;

    let kind = if has_field(&fields, "event_subscriptions") {
        CreatureDiesEnvelopeKind::MultiEventSubscription
    } else if has_field(&fields, "source_dealt_damage_to_dead_incarnation_this_turn") {
        CreatureDiesEnvelopeKind::SourceDealtDamageThisTurn
    } else if has_field(&fields, "fixed_public_state_condition") {
        CreatureDiesEnvelopeKind::FixedPublicStateCondition
    } else if has_field(&fields, "alone_combat_death_snapshot.was_attacking_alone")
        || has_field(&fields, "alone_combat_death_snapshot.was_blocking_alone")
    {
        CreatureDiesEnvelopeKind::AloneCombatDeathSnapshot
    } else if has_field(&fields, "departure_counter_copy_has_counters") {
        CreatureDiesEnvelopeKind::DepartureCounterSnapshot
    } else if has_field(&fields, "permanent_state_version") {
        CreatureDiesEnvelopeKind::PermanentStateSnapshot
    } else if has_field(&fields, "counter_names") {
        CreatureDiesEnvelopeKind::CounterNamesPredicate
    } else if fields
        .iter()
        .any(|f| f.starts_with("source_annotation."))
    {
        CreatureDiesEnvelopeKind::SourceAnnotationPredicate
    } else if has_field(&fields, "power") && has_field(&fields, "toughness") {
        CreatureDiesEnvelopeKind::PowerOrToughnessDisjunction
    } else if has_field(&fields, "keywords") {
        CreatureDiesEnvelopeKind::ExcludedKeywordPredicate
    } else if has_field(&fields, "source_controller_is_active_player") {
        CreatureDiesEnvelopeKind::ActivePlayerControllerGate
    } else {
        CreatureDiesEnvelopeKind::OwnerOrControllerObserver
    };

    Ok(DamageLeaveTriggerSpec::CreatureDiesSnapshot(
        CreatureDiesSnapshotSpec {
            active_zone,
            kind,
            has_intervening_condition: has_field(&fields, "fixed_public_state_condition")
                || ability.has_coverage("intervening_condition"),
            clause_count,
            field_names: fields,
        },
    ))
}

fn parse_permanent_leave(ability: &AbilityIR) -> LoweringResult<DamageLeaveTriggerSpec> {
    let active_zone = parse_active_zone(&ability.active_zone, false)?;
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("permanent.leave wave8g envelope requires event_condition")
    })?;
    let mut fields = Vec::new();
    let mut clause_count = 0usize;
    collect_condition_fields(cond, 0, &mut fields, &mut clause_count)?;

    let raw_cond = cond.to_string();
    let kind = if has_field(&fields, "departure_counter_snapshot")
        || has_field(&fields, "departure_counter_copy_has_counters")
    {
        PermanentLeaveEnvelopeKind::DepartureCounterSnapshot
    } else if has_field(&fields, "permanent_state_version") {
        PermanentLeaveEnvelopeKind::PermanentStateSnapshot
    } else if has_field(&fields, "attachments") {
        PermanentLeaveEnvelopeKind::AttachedPermanentDeparture
    } else if has_field(&fields, "counter_names") {
        PermanentLeaveEnvelopeKind::CounterNamesFilter
    } else if has_field(&fields, "source_controller_is_active_player") {
        PermanentLeaveEnvelopeKind::ActivePlayerControllerGate
    } else if has_field(&fields, "supertypes") && raw_cond.contains("\"graveyard\"") {
        PermanentLeaveEnvelopeKind::OtherLegendaryToGraveyard
    } else if raw_cond.contains("\"op\":\"in\"") && raw_cond.contains("\"to\"") {
        PermanentLeaveEnvelopeKind::DestinationSetFilter
    } else if raw_cond.contains("\"op\":\"ne\"")
        && raw_cond.contains("\"field\":\"to\"")
        && raw_cond.contains("\"graveyard\"")
    {
        PermanentLeaveEnvelopeKind::DestinationExcludedGraveyard
    } else if has_field(&fields, "card_object_identity") && raw_cond.contains("\"exile\"") {
        PermanentLeaveEnvelopeKind::SelfOrOtherToGraveyardOrExile
    } else if raw_cond.contains("\"graveyard\"") && raw_cond.contains("\"exile\"") {
        PermanentLeaveEnvelopeKind::SelfToGraveyardOrExile
    } else if raw_cond.contains("\"hand\"") && raw_cond.contains("\"land\"") {
        PermanentLeaveEnvelopeKind::OtherNonLandToHand
    } else if raw_cond.contains("\"hand\"") && raw_cond.contains("\"creature\"") {
        PermanentLeaveEnvelopeKind::NonCreatureToHand
    } else {
        PermanentLeaveEnvelopeKind::SelfToGraveyard
    };

    Ok(DamageLeaveTriggerSpec::PermanentLeaveSnapshot(
        PermanentLeaveSnapshotSpec {
            active_zone,
            kind,
            has_trigger_limit: ability.trigger_limit.is_some(),
            clause_count,
            field_names: fields,
        },
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, active_zone: &str, cond: Option<Value>) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition: cond,
            ..AbilityIR::default()
        }
    }

    #[test]
    fn schema_gate_ignores_v5_envelopes() {
        let ab = make_ability(
            EVENT_DAMAGE_DEALT_SELF,
            "battlefield",
            Some(json!({"field": "renown_combat_damage_player_unrenowned", "op": "truthy"})),
        );
        assert_eq!(parse_damage_or_leave_trigger(5, &ab).unwrap(), None);
        assert_eq!(parse_damage_or_leave_trigger(0, &ab).unwrap(), None);
    }

    #[test]
    fn parses_renown_self_damage_strictly() {
        let mut ab = make_ability(
            EVENT_DAMAGE_DEALT_SELF,
            "battlefield",
            Some(json!({"field": "renown_combat_damage_player_unrenowned", "op": "truthy"})),
        );
        ab.handlers = vec![json!({
            "event": "damage.dealt.self",
            "handler_id": "h1",
            "schema_version": 1,
            "fragment": {
                "kind": "damage_keyword_trigger",
                "value": { "amount": 2, "kind": "renown", "schema_version": 1 }
            }
        })];
        let spec = parse_damage_or_leave_trigger(6, &ab).unwrap().unwrap();
        assert_eq!(
            spec,
            DamageLeaveTriggerSpec::RenownSelfDamage(RenownSelfDamageSpec {
                active_zone: TriggerActiveZone::Battlefield,
                amount: 2,
                handler_schema_version: 1,
                fragment_schema_version: 1,
            })
        );
    }

    #[test]
    fn rejects_unknown_keys_and_bool_int_conflation() {
        let mut bad_renown = make_ability(
            EVENT_DAMAGE_DEALT_SELF,
            "battlefield",
            Some(json!({"field": "renown_combat_damage_player_unrenowned", "op": "truthy", "extra": 1})),
        );
        bad_renown.handlers = vec![json!({
            "event": "damage.dealt.self",
            "handler_id": "h1",
            "schema_version": 1,
            "fragment": {
                "kind": "damage_keyword_trigger",
                "value": { "amount": 1, "kind": "renown", "schema_version": 1 }
            }
        })];
        assert!(parse_damage_or_leave_trigger(6, &bad_renown).is_err());

        let bad_pub = make_ability(
            EVENT_DAMAGE_DEALT_SELF,
            "battlefield",
            Some(json!({
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": true,
                "condition": {
                    "kind": "controller_hand_count_at_least",
                    "amount": true,
                    "schema_version": 1
                }
            })),
        );
        assert!(parse_damage_or_leave_trigger(6, &bad_pub).is_err());
    }

    #[test]
    fn classifies_damage_dealt_and_creature_dies_snapshots() {
        let dmg = make_ability(
            EVENT_DAMAGE_DEALT,
            "battlefield",
            Some(json!({"all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_power_above_base", "op": "eq", "value": true}
            ]})),
        );
        match parse_damage_or_leave_trigger(6, &dmg).unwrap().unwrap() {
            DamageLeaveTriggerSpec::DamageDealtSnapshot(spec) => {
                assert_eq!(spec.kind, DamageDealtEnvelopeKind::CombatPlayerPowerAboveBase);
                assert_eq!(spec.clause_count, 5);
            }
            other => panic!("unexpected spec: {other:?}"),
        }

        let dies = make_ability(
            EVENT_CREATURE_DIES,
            "battlefield",
            Some(json!({"field": "source_dealt_damage_to_dead_incarnation_this_turn", "op": "eq", "value": true})),
        );
        match parse_damage_or_leave_trigger(6, &dies).unwrap().unwrap() {
            DamageLeaveTriggerSpec::CreatureDiesSnapshot(spec) => {
                assert_eq!(spec.kind, CreatureDiesEnvelopeKind::SourceDealtDamageThisTurn);
                assert_eq!(spec.active_zone, TriggerActiveZone::Battlefield);
            }
            other => panic!("unexpected spec: {other:?}"),
        }
    }

    #[test]
    fn classifies_permanent_leave_and_rejects_bad_zone() {
        let leave = make_ability(
            EVENT_PERMANENT_LEAVE,
            "battlefield",
            Some(json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "to", "op": "in", "value": ["command", "exile", "hand", "library"]}
            ]})),
        );
        match parse_damage_or_leave_trigger(6, &leave).unwrap().unwrap() {
            DamageLeaveTriggerSpec::PermanentLeaveSnapshot(spec) => {
                assert_eq!(spec.kind, PermanentLeaveEnvelopeKind::DestinationSetFilter);
                assert_eq!(spec.clause_count, 3);
            }
            other => panic!("unexpected spec: {other:?}"),
        }

        let bad_zone = make_ability(
            EVENT_PERMANENT_LEAVE,
            "graveyard",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
        );
        assert!(parse_damage_or_leave_trigger(6, &bad_zone).is_err());
    }
}
