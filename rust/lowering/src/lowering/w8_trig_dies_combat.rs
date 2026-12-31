//! W8_HOOKLIST:
//! Additive zero-compile Wave 8 Batch 2C submodule for remaining commander-legal
//! `creature.dies`, `permanent.graveyard`, `permanent.leave`, `damage.dealt`,
//! `damage.received`, `combat.damage.received`, and `card.drawn` trigger envelopes
//! identified in `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`
//! (186 envelope findings across 184 commander-legal cards).
//!
//! ### Exact hooks for `src/game/lowering/mod.rs` (DO NOT apply automatically)
//! ```rust,ignore
//! pub mod w8_trig_dies_combat;
//! ```
//!
//! ### Exact hooks for `src/game/lowering/triggers.rs` (DO NOT apply automatically)
//! Inside `lower_trigger(ctx, ability)` (after existing `w9_damage_filter`,
//! `w9_dies_trigger`, and legacy matchers, before final `Ok(None)`):
//! ```rust,ignore
//! if schema_version >= 6 {
//!     if let Some(event) =
//!         super::w8_trig_dies_combat::lower_w8_trig_dies_combat(schema_version, ability)?
//!     {
//!         return Ok(Some(AbilityKind::Triggered { event }));
//!     }
//!     if let Some(spec) =
//!         super::w8_trig_dies_combat::classify_missing_trigger(schema_version, ability)
//!     {
//!         return Err(super::context::LoweringError::native(format!(
//!             "unsupported {} trigger envelope (w8_missing_variant={:?}): {}",
//!             ability.event, spec.variant, spec.reason
//!         )));
//!     }
//! }
//! ```
//!
//! ### Zero-dropped-clauses invariant
//! Every matcher strictly requires `schema_version >= 6`, rejects `trigger_limit`,
//! `one_or_more_event_batch` / `cr-603-2c-one-or-more-batch` / intervening tags,
//! flattens only bounded `all` conjunctions (depth <= 8), and rejects any
//! unrecognized field, operator, or value type rather than dropping a clause.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::damage_filter::{
    DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, PowerBound, SeatRelation,
};
use _np_rules_native::game::artifacts::{CardType, TriggerEvent};
use _np_rules_native::game::effects::w9_dies_observer::{
    DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringResult, err};
use super::input::AbilityIR;
use super::predicates::{parse_card_type, parse_keyword};

const MAX_ALL_DEPTH: usize = 8;
const COVERAGE_BATCH_GENERIC: &str = "one_or_more_event_batch";
const COVERAGE_BATCH_CR_603_2C: &str = "cr-603-2c-one-or-more-batch";
const COVERAGE_INTERVENING: &str = "intervening_condition";

/// Typed classification of genuine missing runtime trigger variants/fields
/// across the 7 Wave 8 Batch 2C event classes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MissingTriggerVariant {
    // creature.dies / permanent.graveyard
    SourceDealtDamageToDeadIncarnation,
    DiesOtherSubjectWithCounter,
    PermanentStateSnapshotFilter,
    PowerOrToughnessDisjunction,
    SelfOrMatchingObserver,
    PreviousControllerFilter,
    ExcludedKeywordFilter,
    CounterPresenceOrKindFilter,
    ColorCountFilter,
    SourceControllerIsActivePlayer,
    FixedPublicStateCondition,
    SourceAnnotationCondition,
    AloneCombatDeathSnapshot,
    DepartureCounterSnapshot,
    HauntedPermanentDeparture,
    AttachedPermanentDeparture,
    MultiEventTrigger,

    // permanent.leave
    LeaveToNonGraveyardDestination,
    LeaveToDestinationSet,

    // damage.dealt / damage.received / combat.damage.received
    AttachedPermanentDamageReceived,
    SoulbondPartnerDamageReceived,
    FirstDamageReceivedThisTurn,
    CombatDamageToOwnerOrPlaneswalker,
    DamageAmountThreshold,
    SourceOwnerOrControllerOpponent,
    SourcePowerAboveBase,
    GoadedCreatureHitOpponent,
    SourceTurnedFaceUpThisTurn,
    CombatDamageDealerEnteredThisTurn,
    DealtToEntryPair,
    BreechesBatchDamage,
    SourceOrControlledEnchantedCombat,
    DamageTargetSourceOwner,
    UnfilteredDamageDealt,
    OneOrMoreBatchDamage,

    // card.drawn / zone rosters
    CommandZoneRoster,
    OwnerDrawOrdinal,
    DrawOrdinalSet,
    EnchantedPlayerDraw,
    OffTurnOpponentDraw,
    NamedArtifactOwnerTurnDraw,
}

/// Fail-closed diagnostic payload for an envelope requiring a new runtime variant.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct MissingTriggerSpec {
    pub event: &'static str,
    pub variant: MissingTriggerVariant,
    pub reason: &'static str,
}

fn has_disqualifying_non_batch_envelope(ability: &AbilityIR) -> bool {
    ability.trigger_limit.is_some()
        || ability.has_coverage(COVERAGE_BATCH_CR_603_2C)
        || ability.has_coverage(COVERAGE_INTERVENING)
}

fn strict_eq_bool(value: &Value, expected: bool) -> bool {
    value.as_bool() == Some(expected)
}

fn strict_eq_str(value: &Value, expected: &str) -> bool {
    value.as_str() == Some(expected)
}

fn parse_string_array(value: &Value) -> Option<Vec<String>> {
    let arr = value.as_array()?;
    if arr.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str()?.trim();
        if s.is_empty() || s != item.as_str()? || s.to_lowercase() != s {
            return None;
        }
        if !out.iter().any(|existing: &String| existing == s) {
            out.push(s.to_string());
        }
    }
    Some(out)
}

fn push_unique<T: PartialEq>(target: &mut Vec<T>, item: T) {
    if !target.contains(&item) {
        target.push(item);
    }
}

/// Recursively flatten only `{"all": [...]}` conjunction nodes into leaf clauses.
/// Rejects unknown wrapper keys, non-object nodes, and depth > `MAX_ALL_DEPTH`.
fn flatten_all_clauses<'a>(
    node: &'a Value,
    depth: usize,
    out: &mut Vec<&'a Map<String, Value>>,
) -> LoweringResult<()> {
    if depth > MAX_ALL_DEPTH {
        return Err(err("trigger condition `all` nesting exceeds MAX_ALL_DEPTH"));
    }
    let obj = node
        .as_object()
        .ok_or_else(|| err("trigger condition node must be a JSON object"))?;
    if obj.len() == 1
        && let Some(items) = obj.get("all")
    {
        let arr = items
            .as_array()
            .ok_or_else(|| err("trigger condition `all` must be a JSON array"))?;
        if arr.is_empty() {
            return Err(err("trigger condition `all` must not be empty"));
        }
        for item in arr {
            flatten_all_clauses(item, depth + 1, out)?;
        }
        return Ok(());
    }
    out.push(obj);
    Ok(())
}

/// Ensure a leaf clause object contains only `field`, `op`, and `value` (exact keys).
fn as_exact_predicate(clause: &Map<String, Value>) -> Option<(&str, &str, &Value)> {
    if clause.len() != 3 {
        return None;
    }
    let field = clause.get("field")?.as_str()?;
    let op = clause.get("op")?.as_str()?;
    let value = clause.get("value")?;
    Some((field, op, value))
}

fn parse_i32_strict(value: &Value) -> Option<i32> {
    if value.is_boolean() {
        return None;
    }
    let n = value.as_i64()?;
    i32::try_from(n).ok()
}

fn parse_u32_strict(value: &Value) -> Option<u32> {
    if value.is_boolean() {
        return None;
    }
    let n = value.as_u64()?;
    u32::try_from(n).ok()
}

fn parse_source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

/// Top-level schema-v6-gated lossless lowering entrypoint for Wave 8 Batch 2C.
///
/// Returns:
/// - `Ok(Some(event))` only when every clause in the trigger envelope is mapped
///   losslessly onto an existing read-only `TriggerEvent` variant.
/// - `Ok(None)` when the ability is outside schema v6, outside the 7 target events,
///   or cannot be lowered without dropping a clause.
/// - `Err(_)` on malformed `all` nesting.
pub fn lower_w8_trig_dies_combat(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    if schema_version < 6 {
        return Ok(None);
    }
    if has_disqualifying_non_batch_envelope(ability) {
        return Ok(None);
    }
    let Some(condition) = ability.event_condition.as_ref() else {
        return Ok(None);
    };

    if ability.event == "creature.attacks" {
        if let Some(event) = lower_creature_attacks_min_attackers(ability, condition)? {
            return Ok(Some(event));
        }
        if ability.has_coverage(COVERAGE_BATCH_GENERIC) {
            return Ok(None);
        }
        return lower_creature_attacks_source_alias(ability, condition);
    }

    if ability.has_coverage(COVERAGE_BATCH_GENERIC) && ability.event != "damage.dealt" {
        return Ok(None);
    }

    match ability.event.as_str() {
        "creature.dies" => lower_zone_subscription_exact(
            ability,
            condition,
            ZoneTiming::Dies,
            &["battlefield", "graveyard"],
            false,
        ),
        "permanent.graveyard" => lower_zone_subscription_exact(
            ability,
            condition,
            ZoneTiming::PutIntoGraveyard,
            &["battlefield"],
            false,
        ),
        "permanent.leave" => lower_zone_subscription_exact(
            ability,
            condition,
            ZoneTiming::PutIntoGraveyard,
            &["battlefield"],
            true,
        ),
        "damage.received" => lower_damage_received_self(ability, condition, None),
        "combat.damage.received" => lower_damage_received_self(ability, condition, Some(true)),
        "damage.dealt" => lower_damage_dealt_lossless(ability, condition),
        _ => Ok(None),
    }
}

/// Lossless conjunction matcher for `creature.dies`, `permanent.graveyard`, and
/// `permanent.leave` (when `require_to_graveyard` is true and exact `to == "graveyard"`
/// is present). Maps onto `TriggerEvent::Subscription(Subscription { timing: Timing::Zone { .. } })`.
fn lower_zone_subscription_exact(
    ability: &AbilityIR,
    condition: &Value,
    transition: ZoneTiming,
    allowed_active_zones: &[&str],
    require_to_graveyard: bool,
) -> LoweringResult<Option<TriggerEvent>> {
    if !allowed_active_zones.contains(&ability.active_zone.as_str()) {
        return Ok(None);
    }
    let Some(source) = parse_source_roster(&ability.active_zone) else {
        return Ok(None);
    };

    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..Default::default()
    };
    let mut subject = SubjectRelation::Any;
    let mut token: Option<bool> = None;
    let mut saw_to_graveyard = false;
    let mut saw_narrowing = false;

    for clause in clauses {
        // Support `{"not": {"field": "types" | "keywords" | "subtypes", "op": "contains_any", "value": [...]}}`
        // De Morgan's law makes negated `contains_any` strictly equivalent to `*_none`.
        if clause.len() == 1
            && let Some(inner_val) = clause.get("not")
        {
            let Some(inner_obj) = inner_val.as_object() else {
                return Ok(None);
            };
            let Some((field, op, value)) = as_exact_predicate(inner_obj) else {
                return Ok(None);
            };
            if op != "contains_any" {
                return Ok(None);
            }
            let Some(names) = parse_string_array(value) else {
                return Ok(None);
            };
            match field {
                "types" => {
                    for name in names {
                        let Ok(card_type) = parse_card_type(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.types_none, card_type);
                    }
                }
                "keywords" => {
                    for name in names {
                        let Ok(keyword) = parse_keyword(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut predicate.keywords_none, keyword);
                    }
                }
                "subtypes" => {
                    for name in names {
                        push_unique(&mut predicate.subtypes_none, name);
                    }
                }
                _ => return Ok(None),
            }
            saw_narrowing = true;
            continue;
        }

        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };

        match (field, op) {
            ("from", "eq") if strict_eq_str(value, "battlefield") => {}
            ("to", "eq") if require_to_graveyard && strict_eq_str(value, "graveyard") => {
                saw_to_graveyard = true;
            }
            ("card", "eq") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Other {
                    return Ok(None);
                }
                subject = SubjectRelation::Source;
                saw_narrowing = true;
            }
            ("card", "ne") if strict_eq_str(value, "$source.ref") => {
                if subject == SubjectRelation::Source {
                    return Ok(None);
                }
                subject = SubjectRelation::Other;
                saw_narrowing = true;
            }
            ("owner", "eq") => {
                let relation = match value.as_str() {
                    Some("$source.controller") => SeatRelation::ContextController,
                    Some("$source.owner") => SeatRelation::SourceOwner,
                    _ => return Ok(None),
                };
                if predicate.owner.is_some() && predicate.owner != Some(relation) {
                    return Ok(None);
                }
                predicate.owner = Some(relation);
                saw_narrowing = true;
            }
            ("owner", "ne") if strict_eq_str(value, "$source.controller") => {
                if predicate.owner.is_some() && predicate.owner != Some(SeatRelation::Opponent) {
                    return Ok(None);
                }
                predicate.owner = Some(SeatRelation::Opponent);
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "eq")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::Opponent {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::ContextController;
                saw_narrowing = true;
            }
            ("controller" | "previous_controller", "ne")
                if strict_eq_str(value, "$source.controller") =>
            {
                if predicate.controller == ControllerRelation::ContextController {
                    return Ok(None);
                }
                predicate.controller = ControllerRelation::Opponent;
                saw_narrowing = true;
            }
            ("types", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    let Ok(card_type) = parse_card_type(&name) else {
                        return Ok(None);
                    };
                    push_unique(&mut predicate.types_any, card_type);
                }
                saw_narrowing = true;
            }
            ("subtypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                for name in names {
                    push_unique(&mut predicate.subtypes_any, name);
                }
                saw_narrowing = true;
            }
            ("supertypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() != 1 {
                    return Ok(None);
                }
                if names[0] == "legendary" {
                    if predicate.legendary == Some(false) {
                        return Ok(None);
                    }
                    predicate.legendary = Some(true);
                } else {
                    push_unique(&mut predicate.supertypes_all, names[0].clone());
                }
                saw_narrowing = true;
            }
            ("keywords", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                // Only lossless when there is a single keyword (otherwise `any` != `all`).
                if names.len() != 1 {
                    return Ok(None);
                }
                let Ok(keyword) = parse_keyword(&names[0]) else {
                    return Ok(None);
                };
                push_unique(&mut predicate.keywords_all, keyword);
                saw_narrowing = true;
            }
            ("token", "eq") => {
                let Some(flag) = value.as_bool() else {
                    return Ok(None);
                };
                if token.is_some() && token != Some(flag) {
                    return Ok(None);
                }
                token = Some(flag);
                saw_narrowing = true;
            }
            ("token", "falsy") if strict_eq_bool(value, true) => {
                if token == Some(true) {
                    return Ok(None);
                }
                token = Some(false);
                saw_narrowing = true;
            }
            ("token", "truthy") if strict_eq_bool(value, true) => {
                if token == Some(false) {
                    return Ok(None);
                }
                token = Some(true);
                saw_narrowing = true;
            }
            ("token", "in") => {
                let Some(arr) = value.as_array() else {
                    return Ok(None);
                };
                if arr.is_empty() {
                    return Ok(None);
                }
                let mut saw_false = false;
                let mut saw_true = false;
                for item in arr {
                    match item.as_bool() {
                        Some(false) => saw_false = true,
                        Some(true) => saw_true = true,
                        None => return Ok(None),
                    }
                }
                match (saw_false, saw_true) {
                    (true, false) => {
                        if token == Some(true) {
                            return Ok(None);
                        }
                        token = Some(false);
                        saw_narrowing = true;
                    }
                    (false, true) => {
                        if token == Some(false) {
                            return Ok(None);
                        }
                        token = Some(true);
                        saw_narrowing = true;
                    }
                    (true, true) => {
                        // Tautology (matches both tokens and nontokens).
                    }
                    (false, false) => return Ok(None),
                }
            }
            ("power", "lte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtMost(bound));
                saw_narrowing = true;
            }
            ("power", "gte") => {
                let Some(bound) = parse_i32_strict(value) else {
                    return Ok(None);
                };
                if predicate.power.is_some() {
                    return Ok(None);
                }
                predicate.power = Some(PowerBound::AtLeast(bound));
                saw_narrowing = true;
            }
            ("mana_value", "eq" | "lte" | "gte") => {
                let Some(bound) = parse_u32_strict(value) else {
                    return Ok(None);
                };
                if predicate.mana_value.is_some() {
                    return Ok(None);
                }
                predicate.mana_value = Some(match op {
                    "eq" => ManaValueFilter::Equal(bound),
                    "lte" => ManaValueFilter::AtMost(bound),
                    "gte" => ManaValueFilter::AtLeast(bound),
                    _ => unreachable!(),
                });
                saw_narrowing = true;
            }
            _ => return Ok(None),
        }
    }

    if require_to_graveyard && !saw_to_graveyard {
        return Ok(None);
    }
    if !saw_narrowing {
        return Ok(None);
    }

    // For `creature.dies`, ensure creature type is enforced without dropping existing `types_any`.
    if transition == ZoneTiming::Dies
        && predicate.types_any.is_empty()
        && predicate.types_all.is_empty()
    {
        predicate.types_any.push(CardType::Creature);
    }

    if predicate.validate().is_err() {
        return Ok(None);
    }

    // For `creature.dies` from graveyard, `Timing::Zone` rejects `SourceRoster::Graveyard`.
    // When only `owner == $source.owner` (plus optional `card != $source.ref`, which is
    // tautological under CR 400.7 because a graveyard observer is never on the battlefield),
    // map losslessly onto `TriggerEvent::DiesObserverFiltered`.
    if transition == ZoneTiming::Dies
        && source == SourceRoster::Graveyard
        && matches!(subject, SubjectRelation::Any | SubjectRelation::Other)
        && predicate.owner == Some(SeatRelation::SourceOwner)
        && predicate.controller == ControllerRelation::Any
        && predicate.types_any == [CardType::Creature]
        && predicate.types_all.is_empty()
        && predicate.types_none.is_empty()
        && predicate.subtypes_any.is_empty()
        && predicate.subtypes_none.is_empty()
        && predicate.supertypes_all.is_empty()
        && predicate.keywords_all.is_empty()
        && predicate.keywords_none.is_empty()
        && predicate.power.is_none()
        && predicate.mana_value.is_none()
        && predicate.legendary.is_none()
        && token.is_none()
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Graveyard,
            filter: DiesObserverFilter {
                subject: DiesSubjectFilter::Any,
                require_creature: true,
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            },
        };
        return if event.is_closed() {
            Ok(Some(event))
        } else {
            Ok(None)
        };
    }

    let event = TriggerEvent::Subscription(Subscription {
        source,
        timing: Timing::Zone {
            transition,
            subject,
            predicate,
            token,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

/// Lossless lowering for self-target and controller-target `damage.received` /
/// `combat.damage.received` envelopes (e.g. *Apex Altisaur*, *Black Panther, Most Dangerous*,
/// *Screaming Nemesis*).
fn lower_damage_received_self(
    ability: &AbilityIR,
    condition: &Value,
    default_combat: Option<bool>,
) -> LoweringResult<Option<TriggerEvent>> {
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }
    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut saw_target_self = false;
    let mut saw_target_controller = false;
    let mut saw_target_kind_player = false;
    let mut saw_target_kind_permanent = false;
    let mut combat: Option<bool> = default_combat;

    for clause in clauses {
        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };
        match (field, op) {
            ("target_kind", "eq") if strict_eq_str(value, "permanent") => {
                saw_target_kind_permanent = true;
            }
            ("target_kind", "eq") if strict_eq_str(value, "player") => {
                saw_target_kind_player = true;
            }
            ("target", "eq") if strict_eq_str(value, "$source.ref") => {
                saw_target_self = true;
            }
            ("target", "eq") if strict_eq_str(value, "$source.controller") => {
                saw_target_controller = true;
            }
            ("target_logical_object_id", "eq")
                if strict_eq_str(value, "$source.logical_object_id") => {}
            ("combat" | "is_combat", "eq" | "truthy") => {
                let Some(flag) = value.as_bool() else {
                    return Ok(None);
                };
                if combat.is_some() && combat != Some(flag) {
                    return Ok(None);
                }
                combat = Some(flag);
            }
            _ => return Ok(None),
        }
    }

    if saw_target_self && !saw_target_controller && !saw_target_kind_player {
        let event = TriggerEvent::DamageDealtToSelf { combat };
        return if event.is_closed() {
            Ok(Some(event))
        } else {
            Ok(None)
        };
    }

    if saw_target_controller
        && saw_target_kind_player
        && !saw_target_self
        && !saw_target_kind_permanent
    {
        let filter = DamageDealtFilter {
            combat_only: combat,
            source_relation: DamageSourceRelation::Any,
            source_predicate: None,
            recipient: DamageRecipientFilter::SourceController,
        };
        if filter.validate().is_err() {
            return Ok(None);
        }
        let event = TriggerEvent::DamageDealtFiltered {
            filter,
            batch: false,
        };
        return if event.is_closed() {
            Ok(Some(event))
        } else {
            Ok(None)
        };
    }

    Ok(None)
}

/// Lossless lowering for remaining `damage.dealt` shapes that map cleanly onto
/// `TriggerEvent::DamageDealtToSelf` (*Phyrexian Obliterator*) or
/// `TriggerEvent::DamageDealtFiltered` (multi-`source_types` + `source_colors: []`
/// + `is_combat` alias, e.g. *Glitch Interpreter*, *Sierra* non-batch).
fn lower_damage_dealt_lossless(
    ability: &AbilityIR,
    condition: &Value,
) -> LoweringResult<Option<TriggerEvent>> {
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }

    // First check exact self-target shape (`Phyrexian Obliterator`).
    if !ability.has_coverage(COVERAGE_BATCH_GENERIC)
        && let Some(event) = lower_damage_received_self(ability, condition, None)?
    {
        return Ok(Some(event));
    }

    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut filter = DamageDealtFilter::default();
    let mut source_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..Default::default()
    };
    let mut target_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..Default::default()
    };
    let mut has_source_predicate = false;
    let mut has_target_predicate = false;
    let mut saw_source_relation = false;
    let mut saw_source_logical_id = false;
    let mut saw_player_target = false;
    let mut saw_opponent_target = false;
    let mut saw_permanent_target = false;

    for clause in clauses {
        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };
        match (field, op) {
            ("source_controller", "eq") if strict_eq_str(value, "$source.controller") => {
                if saw_source_relation
                    && filter.source_relation != DamageSourceRelation::ControlledBySourceController
                {
                    return Ok(None);
                }
                filter.source_relation = DamageSourceRelation::ControlledBySourceController;
                saw_source_relation = true;
            }
            ("card" | "source", "eq") if strict_eq_str(value, "$source.ref") => {
                if saw_source_relation && filter.source_relation != DamageSourceRelation::Source {
                    return Ok(None);
                }
                filter.source_relation = DamageSourceRelation::Source;
                saw_source_relation = true;
            }
            ("source_logical_object_id", "eq")
                if strict_eq_str(value, "$source.logical_object_id") =>
            {
                saw_source_logical_id = true;
            }
            ("source_zone", "eq") if strict_eq_str(value, "battlefield") => {}
            ("target_kind", "eq") if strict_eq_str(value, "player") => {
                saw_player_target = true;
            }
            ("target_kind", "eq") if strict_eq_str(value, "permanent") => {
                saw_permanent_target = true;
            }
            ("target", "ne") if strict_eq_str(value, "$source.controller") => {
                saw_opponent_target = true;
            }
            ("target_types", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() == 1 {
                    let Ok(card_type) = parse_card_type(&names[0]) else {
                        return Ok(None);
                    };
                    push_unique(&mut target_predicate.types_all, card_type);
                } else {
                    if !target_predicate.types_any.is_empty() {
                        return Ok(None);
                    }
                    for name in names {
                        let Ok(card_type) = parse_card_type(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut target_predicate.types_any, card_type);
                    }
                }
                has_target_predicate = true;
            }
            ("target_subtypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if !target_predicate.subtypes_any.is_empty() {
                    return Ok(None);
                }
                target_predicate.subtypes_any = names;
                has_target_predicate = true;
            }
            ("combat" | "is_combat", "eq" | "truthy") => {
                let Some(flag) = value.as_bool() else {
                    return Ok(None);
                };
                if filter.combat_only.is_some() && filter.combat_only != Some(flag) {
                    return Ok(None);
                }
                filter.combat_only = Some(flag);
            }
            ("source_types", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() == 1 {
                    let Ok(card_type) = parse_card_type(&names[0]) else {
                        return Ok(None);
                    };
                    push_unique(&mut source_predicate.types_all, card_type);
                } else {
                    if !source_predicate.types_any.is_empty() {
                        return Ok(None);
                    }
                    for name in names {
                        let Ok(card_type) = parse_card_type(&name) else {
                            return Ok(None);
                        };
                        push_unique(&mut source_predicate.types_any, card_type);
                    }
                }
                has_source_predicate = true;
            }
            ("source_subtypes", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if !source_predicate.subtypes_any.is_empty() {
                    return Ok(None);
                }
                source_predicate.subtypes_any = names;
                has_source_predicate = true;
            }
            ("source_keywords", "contains_any") => {
                let Some(names) = parse_string_array(value) else {
                    return Ok(None);
                };
                if names.len() != 1 {
                    return Ok(None);
                }
                let Ok(keyword) = parse_keyword(&names[0]) else {
                    return Ok(None);
                };
                push_unique(&mut source_predicate.keywords_all, keyword);
                has_source_predicate = true;
            }
            ("source_colors", "eq") => {
                let Some(arr) = value.as_array() else {
                    return Ok(None);
                };
                if !arr.is_empty() {
                    return Ok(None);
                }
                source_predicate.colorless = Some(true);
                has_source_predicate = true;
            }
            ("amount", "gt") if parse_i32_strict(value) == Some(0) => {
                // Redundant with CR 120.8 / DamageDealtFilter::matches (amount > 0).
            }
            _ => return Ok(None),
        }
    }

    if !saw_source_relation {
        return Ok(None);
    }
    if saw_source_logical_id && filter.source_relation != DamageSourceRelation::Source {
        return Ok(None);
    }

    match (saw_player_target, saw_permanent_target, saw_opponent_target) {
        (true, false, false) if !has_target_predicate => {
            filter.recipient = DamageRecipientFilter::Player;
        }
        (true, false, true) if !has_target_predicate => {
            filter.recipient = DamageRecipientFilter::OpponentOfSourceController;
        }
        (false, true, false) if has_target_predicate => {
            if target_predicate.validate().is_err() {
                return Ok(None);
            }
            filter.recipient = DamageRecipientFilter::Permanent {
                predicate: target_predicate,
            };
        }
        _ => return Ok(None),
    }
    if has_source_predicate {
        if source_predicate.validate().is_err() {
            return Ok(None);
        }
        filter.source_predicate = Some(source_predicate);
    }
    if filter.validate().is_err() {
        return Ok(None);
    }

    let event = TriggerEvent::DamageDealtFiltered {
        filter,
        batch: ability.has_coverage(COVERAGE_BATCH_GENERIC),
    };
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

/// Lossless lowering for `creature.attacks` batch threshold triggers
/// (`controller == "$source.controller"` AND `attacker_count >= N`, `1 <= N <= 255`),
/// e.g. *Military Intelligence*, *Armasaur Guide*, *Legion's Landing*.
/// Maps onto `Timing::Attack { subject: AttackSubject::ControlledWithMinAttackers { minimum } }`
/// with `Cardinality::OneOrMore`.
fn lower_creature_attacks_min_attackers(
    ability: &AbilityIR,
    condition: &Value,
) -> LoweringResult<Option<TriggerEvent>> {
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if ability.has_coverage("fixed_multi_event_subscription")
        || ability.has_coverage("intervening_condition")
    {
        return Ok(None);
    }
    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.len() != 2 {
        return Ok(None);
    }
    let mut saw_controller = false;
    let mut minimum: Option<u8> = None;
    for clause in clauses {
        let Some((field, op, value)) = as_exact_predicate(clause) else {
            return Ok(None);
        };
        match (field, op) {
            ("controller", "eq") if strict_eq_str(value, "$source.controller") => {
                if saw_controller {
                    return Ok(None);
                }
                saw_controller = true;
            }
            ("attacker_count", "gte") => {
                let Some(n) = parse_u32_strict(value) else {
                    return Ok(None);
                };
                if n == 0 || minimum.is_some() {
                    return Ok(None);
                }
                let Ok(min_u8) = u8::try_from(n) else {
                    return Ok(None);
                };
                minimum = Some(min_u8);
            }
            _ => return Ok(None),
        }
    }
    let (true, Some(minimum)) = (saw_controller, minimum) else {
        return Ok(None);
    };
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Attack {
            subject: AttackSubject::ControlledWithMinAttackers { minimum },
        },
        cardinality: Cardinality::OneOrMore,
        limit: None,
        intervening: None,
    });
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

/// Lossless lowering for the exact `attacker == "$source"` alias on `creature.attacks`
/// (e.g. *Identity Thief*), mapping onto `Timing::Attack { subject: AttackSubject::Source }`.
fn lower_creature_attacks_source_alias(
    ability: &AbilityIR,
    condition: &Value,
) -> LoweringResult<Option<TriggerEvent>> {
    if ability.active_zone != "battlefield" {
        return Ok(None);
    }
    let mut clauses = Vec::new();
    flatten_all_clauses(condition, 0, &mut clauses)?;
    if clauses.len() != 1 {
        return Ok(None);
    }
    let Some((field, op, value)) = as_exact_predicate(clauses[0]) else {
        return Ok(None);
    };
    if field != "attacker" || op != "eq" || !strict_eq_str(value, "$source") {
        return Ok(None);
    }
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Attack {
            subject: AttackSubject::Source,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    if event.is_closed() {
        Ok(Some(event))
    } else {
        Ok(None)
    }
}

/// Fail-closed classifier returning a typed `MissingTriggerSpec` for known
/// unsupported Wave 8 Batch 2C envelopes that require new runtime variants or
/// fields. Returns `None` for events outside the 7 target classes.
pub fn classify_missing_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> Option<MissingTriggerSpec> {
    if schema_version < 6 {
        return None;
    }

    let event_name: &'static str = match ability.event.as_str() {
        "creature.dies" => "creature.dies",
        "permanent.graveyard" => "permanent.graveyard",
        "permanent.leave" => "permanent.leave",
        "damage.dealt" => "damage.dealt",
        "damage.received" => "damage.received",
        "combat.damage.received" => "combat.damage.received",
        "card.drawn" => "card.drawn",
        _ => return None,
    };

    if ability.active_zone == "command" {
        return Some(MissingTriggerSpec {
            event: event_name,
            variant: MissingTriggerVariant::CommandZoneRoster,
            reason: "SourceRoster::Command is not accepted by this Timing variant in events/subscriptions.rs",
        });
    }

    if ability.has_coverage(COVERAGE_BATCH_CR_603_2C)
        || (ability.has_coverage(COVERAGE_BATCH_GENERIC) && event_name != "damage.dealt")
    {
        return Some(MissingTriggerSpec {
            event: event_name,
            variant: MissingTriggerVariant::OneOrMoreBatchDamage,
            reason: "OneOrMore batch semantics require a dedicated batch flag on DamageDealtFiltered",
        });
    }

    let raw = ability.event_condition.as_ref();
    let text = raw.map(Value::to_string).unwrap_or_default();

    let (variant, reason) = match event_name {
        "combat.damage.received" => (
            MissingTriggerVariant::CombatDamageToOwnerOrPlaneswalker,
            "combat.damage.received from graveyard requires CombatDamageToOwnerOrPlaneswalker",
        ),
        "card.drawn" => {
            if text.contains("source_attached_player") {
                (
                    MissingTriggerVariant::EnchantedPlayerDraw,
                    "Timing::Draw lacks an enchanted-player relation",
                )
            } else if text.contains("draw_ordinal") && text.contains("\"in\"") {
                (
                    MissingTriggerVariant::DrawOrdinalSet,
                    "Timing::Draw accepts Option<u32>, not a set of ordinals",
                )
            } else if text.contains("draw_ordinal") && text.contains("$source.owner") {
                (
                    MissingTriggerVariant::OwnerDrawOrdinal,
                    "Timing::Draw lacks an owner PlayerRelation for graveyard draw triggers",
                )
            } else if text.contains("draw_recipient_is_not_active_player") {
                (
                    MissingTriggerVariant::OffTurnOpponentDraw,
                    "Timing::Draw lacks an off-turn active-player guard",
                )
            } else if text.contains("event_player_controls_named_artifact_on_own_turn") {
                (
                    MissingTriggerVariant::NamedArtifactOwnerTurnDraw,
                    "named-artifact control on own turn is not modeled on Timing::Draw",
                )
            } else if text.contains("fixed_public_state_condition") {
                (
                    MissingTriggerVariant::FixedPublicStateCondition,
                    "fixed_public_state_condition requires intervening public-state evaluation",
                )
            } else {
                return None;
            }
        }
        "damage.received" => {
            if text.contains("source_attachment_target_ref") {
                (
                    MissingTriggerVariant::AttachedPermanentDamageReceived,
                    "attached-permanent damage.received requires DamageRecipientFilter::AttachedToSource",
                )
            } else if text.contains("soulbond_partner_logical_object_id") {
                (
                    MissingTriggerVariant::SoulbondPartnerDamageReceived,
                    "soulbond partner damage.received requires SoulbondPartner relation",
                )
            } else if text.contains("first_damage_received_this_turn") {
                (
                    MissingTriggerVariant::FirstDamageReceivedThisTurn,
                    "per-turn first-damage-received guard is not tracked on DamageDealtToSelf",
                )
            } else {
                return None;
            }
        }
        "damage.dealt" => {
            if raw.is_none() || raw == Some(&Value::Null) {
                (
                    MissingTriggerVariant::UnfilteredDamageDealt,
                    "unfiltered damage.dealt requires an explicit unfiltered DamageDealtFilter mode",
                )
            } else if text.contains("source_power_above_base") {
                (
                    MissingTriggerVariant::SourcePowerAboveBase,
                    "source_power_above_base comparison is not in ObjectPredicate",
                )
            } else if text.contains("goaded_creature_hit_opponent") {
                (
                    MissingTriggerVariant::GoadedCreatureHitOpponent,
                    "goaded combat damage tracking is not in DamageDealtFilter",
                )
            } else if text.contains("breeches_batch") {
                (
                    MissingTriggerVariant::BreechesBatchDamage,
                    "breeches_batch requires pirate batch damage state",
                )
            } else if text.contains("source_or_controlled_enchanted_combat_player") {
                (
                    MissingTriggerVariant::SourceOrControlledEnchantedCombat,
                    "source_or_controlled_enchanted_combat_player requires enchantment-status tracking",
                )
            } else if text.contains("source_turned_face_up_this_turn") {
                (
                    MissingTriggerVariant::SourceTurnedFaceUpThisTurn,
                    "turned-face-up-this-turn fact is not in ObjectStatePredicate",
                )
            } else if text.contains("combat_damage_dealer_entered_this_turn") {
                (
                    MissingTriggerVariant::CombatDamageDealerEnteredThisTurn,
                    "entered-this-turn combat damage dealer predicate is not in DamageDealtFilter",
                )
            } else if text.contains("dealt_to_entry_pair") {
                (
                    MissingTriggerVariant::DealtToEntryPair,
                    "entry-pair linked damage tracking is not in DamageDealtFilter",
                )
            } else if text.contains("source_annotation.") {
                (
                    MissingTriggerVariant::SourceAnnotationCondition,
                    "source_annotation reads are not exposed on TriggerEvent",
                )
            } else if text.contains("$context.source_owner") {
                (
                    MissingTriggerVariant::DamageTargetSourceOwner,
                    "DamageRecipientFilter lacks a SourceOwner variant",
                )
            } else if text.contains("source_owner") && text.contains("source_controller") {
                (
                    MissingTriggerVariant::SourceOwnerOrControllerOpponent,
                    "zone-dependent opponent source controller/owner disjunction is not in DamageDealtFilter",
                )
            } else if text.contains("\"amount\"") {
                (
                    MissingTriggerVariant::DamageAmountThreshold,
                    "DamageDealtFilter lacks min/exact amount threshold",
                )
            } else {
                return None;
            }
        }
        "creature.dies" => {
            if text.contains("source_dealt_damage_to_dead_incarnation_this_turn") {
                (
                    MissingTriggerVariant::SourceDealtDamageToDeadIncarnation,
                    "requires per-turn source-to-incarnation damage history",
                )
            } else if text.contains("alone_combat_death_snapshot") {
                (
                    MissingTriggerVariant::AloneCombatDeathSnapshot,
                    "alone combat death snapshot is not in DepartureReceipt",
                )
            } else if text.contains("departure_counter_copy_has_counters") {
                (
                    MissingTriggerVariant::DepartureCounterSnapshot,
                    "departure counter copy snapshot is not exposed on Zone timing",
                )
            } else if text.contains("fixed_public_state_condition") {
                (
                    MissingTriggerVariant::FixedPublicStateCondition,
                    "fixed_public_state_condition requires intervening public-state evaluation",
                )
            } else if text.contains("source_annotation.") {
                (
                    MissingTriggerVariant::SourceAnnotationCondition,
                    "source_annotation reads are not exposed on TriggerEvent",
                )
            } else if text.contains("permanent_state_") {
                (
                    MissingTriggerVariant::PermanentStateSnapshotFilter,
                    "permanent_state_version/attacking/modified snapshot is not on Timing::Zone",
                )
            } else if text.contains("source_controller_is_active_player") {
                (
                    MissingTriggerVariant::SourceControllerIsActivePlayer,
                    "Timing::Zone lacks an active-player guard",
                )
            } else if text.contains("\"power\"") && text.contains("\"toughness\"") {
                (
                    MissingTriggerVariant::PowerOrToughnessDisjunction,
                    "power<=N OR toughness<=N disjunction is not in ObjectPredicate",
                )
            } else if text.contains("counter_names") {
                (
                    MissingTriggerVariant::DiesOtherSubjectWithCounter,
                    "DiesObserverFilter lacks SubjectRelation::Other and generic counter_names",
                )
            } else if text.contains("\"not\"") && text.contains("\"keywords\"") {
                (
                    MissingTriggerVariant::ExcludedKeywordFilter,
                    "excluded keyword filter requires DieObserver/Zone extension",
                )
            } else if text.contains("previous_controller") {
                (
                    MissingTriggerVariant::PreviousControllerFilter,
                    "previous_controller is not distinct from controller in ObjectPredicate",
                )
            } else {
                return None;
            }
        }
        "permanent.graveyard" => {
            if text.contains("haunted_permanent_departure") {
                (
                    MissingTriggerVariant::HauntedPermanentDeparture,
                    "haunt exile-zone departure trigger requires linked haunt state",
                )
            } else if text.contains("attachments") {
                (
                    MissingTriggerVariant::AttachedPermanentDeparture,
                    "attached-permanent graveyard trigger requires Attachment filter on Timing::Zone",
                )
            } else if text.contains("previous_controller") {
                (
                    MissingTriggerVariant::PreviousControllerFilter,
                    "previous_controller is not distinct from controller in ObjectPredicate",
                )
            } else if text.contains("counter_names") {
                (
                    MissingTriggerVariant::CounterPresenceOrKindFilter,
                    "counter_names filter is not exposed on Timing::Zone",
                )
            } else if text.contains("permanent_state_") {
                (
                    MissingTriggerVariant::PermanentStateSnapshotFilter,
                    "permanent_state_version/attacking/modified snapshot is not on Timing::Zone",
                )
            } else if text.contains("card_object_identity") {
                (
                    MissingTriggerVariant::SelfOrMatchingObserver,
                    "self-or-matching disjunction is not expressible on a single Timing::Zone",
                )
            } else {
                return None;
            }
        }
        "permanent.leave" => {
            if text.contains("departure_counter_snapshot")
                || text.contains("departure_counter_copy_has_counters")
                || text.contains("counter_names")
            {
                (
                    MissingTriggerVariant::DepartureCounterSnapshot,
                    "departure counter snapshot is not exposed on Timing::Zone",
                )
            } else if text.contains("attachments") {
                (
                    MissingTriggerVariant::AttachedPermanentDeparture,
                    "attached-permanent leave trigger requires Attachment filter on Timing::Zone",
                )
            } else if text.contains("source_annotation.") {
                (
                    MissingTriggerVariant::SourceAnnotationCondition,
                    "source_annotation reads are not exposed on TriggerEvent",
                )
            } else if text.contains("permanent_state_") {
                (
                    MissingTriggerVariant::PermanentStateSnapshotFilter,
                    "permanent_state_version/attacking/modified snapshot is not on Timing::Zone",
                )
            } else if text.contains("source_controller_is_active_player") {
                (
                    MissingTriggerVariant::SourceControllerIsActivePlayer,
                    "Timing::Zone lacks an active-player guard",
                )
            } else if text.contains("\"in\"") || text.contains("\"any\"") {
                (
                    MissingTriggerVariant::LeaveToDestinationSet,
                    "ZoneTiming lacks multi-destination leave sets (e.g. graveyard|exile, exile|hand|library)",
                )
            } else if text.contains("\"to\"") {
                (
                    MissingTriggerVariant::LeaveToNonGraveyardDestination,
                    "ZoneTiming lacks non-graveyard destination variants (exile, hand, library)",
                )
            } else {
                return None;
            }
        }
        _ => return None,
    };

    Some(MissingTriggerSpec {
        event: event_name,
        variant,
        reason,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, active_zone: &str, condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            key: format!("test:{event}"),
            ability_id: "trigger:front:n1".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            event_condition: condition,
            ..Default::default()
        }
    }

    #[test]
    fn schema_v5_is_gated_out() {
        let ab = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
        );
        assert_eq!(lower_w8_trig_dies_combat(5, &ab).unwrap(), None);
        assert_eq!(classify_missing_trigger(5, &ab), None);
    }

    #[test]
    fn lowers_permanent_graveyard_losslessly() {
        // Kothophed / Patron of the Nezumi
        let kothophed = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
        );
        let ev = lower_w8_trig_dies_combat(6, &kothophed).unwrap().unwrap();
        assert!(matches!(
            ev,
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    token: None,
                    ..
                },
                ..
            })
        ));

        // Prowess of the Fair
        let prowess = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &prowess).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: Some(false),
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_any, vec!["elf".to_string()]);
                assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Shirei, Shizo's Caretaker (nested `all`)
        let shirei = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "power", "op": "lte", "value": 1}
                    ]},
                    {"field": "owner", "op": "eq", "value": "$source.controller"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &shirei).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        predicate,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.power, Some(PowerBound::AtMost(1)));
                assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
            }
            other => panic!("unexpected event: {other:?}"),
        }
    }

    #[test]
    fn lowers_permanent_leave_to_graveyard_and_rejects_other_destinations() {
        // Alabaster Dragon
        let alabaster = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "to", "op": "eq", "value": "graveyard"}
                ]
            })),
        );
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &alabaster).unwrap().unwrap(),
            TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Source,
                    ..
                },
                ..
            })
        ));

        // Yomiji, Who Bars the Way
        let yomiji = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
                    {"field": "to", "op": "eq", "value": "graveyard"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &yomiji).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        subject: SubjectRelation::Other,
                        predicate,
                        ..
                    },
                ..
            }) => assert_eq!(predicate.legendary, Some(true)),
            other => panic!("unexpected event: {other:?}"),
        }

        // Soulherder (to exile) must fail closed
        let soulherder = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "to", "op": "eq", "value": "exile"}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &soulherder).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &soulherder).unwrap().variant,
            MissingTriggerVariant::LeaveToNonGraveyardDestination
        );
    }

    #[test]
    fn lowers_nether_traitor_from_graveyard_and_rejects_grakmaw() {
        // Subscription::validate() rejects SourceRoster::Graveyard on Timing::Zone,
        // so lower_w8_trig_dies_combat maps Nether Traitor losslessly onto
        // TriggerEvent::DiesObserverFiltered { source: SourceRoster::Graveyard, .. }
        // (card != $source.ref is tautological under CR 400.7 for a graveyard observer).
        let nether = make_ability(
            "creature.dies",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.owner"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        assert_eq!(
            lower_w8_trig_dies_combat(6, &nether).unwrap(),
            Some(TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard,
                filter: DiesObserverFilter {
                    subject: DiesSubjectFilter::Any,
                    require_creature: true,
                    owner: DiesOwnerRelation::SourceOwner,
                    ..DiesObserverFilter::default()
                },
            })
        );

        let grakmaw = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &grakmaw).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &grakmaw).unwrap().variant,
            MissingTriggerVariant::DiesOtherSubjectWithCounter
        );
    }

    #[test]
    fn lowers_damage_received_self_and_dealt_lossless_variants() {
        // Apex Altisaur / Black Panther / Screaming Nemesis
        let self_recv = make_ability(
            "damage.received",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target", "op": "eq", "value": "$source.ref"},
                    {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"}
                ]
            })),
        );
        assert_eq!(
            lower_w8_trig_dies_combat(6, &self_recv).unwrap(),
            Some(TriggerEvent::DamageDealtToSelf { combat: None })
        );

        // Phyrexian Obliterator (damage.dealt self-target)
        let obliterator = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target", "op": "eq", "value": "$source.ref"},
                    {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"}
                ]
            })),
        );
        assert_eq!(
            lower_w8_trig_dies_combat(6, &obliterator).unwrap(),
            Some(TriggerEvent::DamageDealtToSelf { combat: None })
        );

        // Glitch Interpreter (colorless creature combat damage to player)
        let glitch = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_zone", "op": "eq", "value": "battlefield"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "source_colors", "op": "eq", "value": []}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &glitch).unwrap().unwrap() {
            TriggerEvent::DamageDealtFiltered { filter, .. } => {
                assert_eq!(filter.combat_only, Some(true));
                assert_eq!(
                    filter.source_relation,
                    DamageSourceRelation::ControlledBySourceController
                );
                let pred = filter.source_predicate.unwrap();
                assert_eq!(pred.colorless, Some(true));
                assert_eq!(pred.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Batched Thopter Spy Network lowers to DamageDealtFiltered with batch: true.
        let mut batched = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true}
                ]
            })),
        );
        batched.coverage.push(COVERAGE_BATCH_GENERIC.to_string());
        match lower_w8_trig_dies_combat(6, &batched).unwrap().unwrap() {
            TriggerEvent::DamageDealtFiltered { filter, batch } => {
                assert!(batch);
                assert_eq!(filter.combat_only, Some(true));
                assert_eq!(
                    filter.source_relation,
                    DamageSourceRelation::ControlledBySourceController
                );
                let pred = filter.source_predicate.unwrap();
                assert_eq!(pred.types_all, vec![CardType::Creature, CardType::Artifact]);
            }
            other => panic!("unexpected event: {other:?}"),
        }
        assert_eq!(
            classify_missing_trigger(6, &batched).unwrap().variant,
            MissingTriggerVariant::OneOrMoreBatchDamage
        );
    }

    #[test]
    fn classifies_missing_card_drawn_and_combat_received_variants() {
        let teferi = make_ability(
            "card.drawn",
            "command",
            Some(json!({"field": "player", "op": "eq", "value": "$source.controller"})),
        );
        assert_eq!(
            classify_missing_trigger(6, &teferi).unwrap().variant,
            MissingTriggerVariant::CommandZoneRoster
        );

        let sneacky = make_ability(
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
            classify_missing_trigger(6, &sneacky).unwrap().variant,
            MissingTriggerVariant::OwnerDrawOrdinal
        );

        let lady_oct = make_ability(
            "card.drawn",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "draw_ordinal", "op": "in", "value": [1, 2]}
                ]
            })),
        );
        assert_eq!(
            classify_missing_trigger(6, &lady_oct).unwrap().variant,
            MissingTriggerVariant::DrawOrdinalSet
        );

        let pharaoh = make_ability(
            "combat.damage.received",
            "graveyard",
            Some(json!({"field": "combat_to_owner_or_walker", "op": "truthy", "value": true})),
        );
        assert_eq!(
            classify_missing_trigger(6, &pharaoh).unwrap().variant,
            MissingTriggerVariant::CombatDamageToOwnerOrPlaneswalker
        );
    }

    #[test]
    fn lowers_luminous_broodmoth_negated_keyword_dies_trigger() {
        use _np_rules_native::game::artifacts::Keyword;

        // Luminous Broodmoth (real corpus shape)
        let broodmoth = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "keywords", "op": "contains_any", "value": ["flying"]}},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &broodmoth).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Any,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.keywords_none, vec![Keyword::Flying]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }
    }

    #[test]
    fn lowers_negated_subtypes_and_mana_value_bounds_losslessly() {
        let ab = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "subtypes", "op": "contains_any", "value": ["human"]}},
                    {"field": "mana_value", "op": "gte", "value": 4}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &ab).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        predicate,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_none, vec!["human".to_string()]);
                assert_eq!(predicate.mana_value, Some(ManaValueFilter::AtLeast(4)));
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Duplicate mana_value bounds fail closed rather than overwriting.
        let dup = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "mana_value", "op": "gte", "value": 2},
                    {"field": "mana_value", "op": "lte", "value": 4}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &dup).unwrap(), None);

        // Negative mana_value fails closed.
        let neg = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "mana_value", "op": "eq", "value": -1})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &neg).unwrap(), None);
    }

    #[test]
    fn unknown_conjunct_never_drops_clauses() {
        let ab = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "ne", "value": "$source.controller"},
                    {"field": "some_future_guard", "op": "eq", "value": true}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &ab).unwrap(), None);
    }

    #[test]
    fn lowers_creature_attacks_min_attackers_batch_and_rejects_extra_guards() {
        let mut military = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_count", "op": "gte", "value": 2}
                ]
            })),
        );
        military.coverage.push(COVERAGE_BATCH_GENERIC.to_string());
        assert_eq!(lower_w8_trig_dies_combat(5, &military).unwrap(), None);
        assert_eq!(
            lower_w8_trig_dies_combat(6, &military).unwrap(),
            Some(TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledWithMinAttackers { minimum: 2 },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            }))
        );

        // Karlach adds first_combat_phase_this_turn and must fail closed.
        let mut karlach = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_count", "op": "gte", "value": 1},
                    {"field": "first_combat_phase_this_turn", "op": "truthy", "value": true}
                ]
            })),
        );
        karlach.coverage.push(COVERAGE_BATCH_GENERIC.to_string());
        assert_eq!(lower_w8_trig_dies_combat(6, &karlach).unwrap(), None);

        // Zero minimum fails closed.
        let zero = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_count", "op": "gte", "value": 0}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &zero).unwrap(), None);
    }

    #[test]
    fn lowers_creature_attacks_source_alias_and_fails_closed_otherwise() {
        // Identity Thief (`attacker == "$source"` on battlefield)
        let identity_thief = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({"field": "attacker", "op": "eq", "value": "$source"})),
        );
        assert_eq!(lower_w8_trig_dies_combat(5, &identity_thief).unwrap(), None);
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &identity_thief)
                .unwrap()
                .unwrap(),
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Source,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })
        ));

        // Graveyard active zone fails closed.
        let gy = make_ability(
            "creature.attacks",
            "graveyard",
            Some(json!({"field": "attacker", "op": "eq", "value": "$source"})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &gy).unwrap(), None);

        // Extra conjuncts (e.g. attacking_alone, defending_player, unknown guard) fail closed.
        let with_extra = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "attacker", "op": "eq", "value": "$source"},
                    {"field": "attacking_alone", "op": "truthy", "value": true}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &with_extra).unwrap(), None);

        // Non-source value fails closed.
        let non_source = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({"field": "attacker", "op": "eq", "value": "$other"})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &non_source).unwrap(), None);
    }

    #[test]
    fn lowers_previous_controller_dies_trigger_and_rejects_garna_state_version() {
        // Diregraf Captain / Plague Belcher (real corpus shape)
        let diregraf = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &diregraf).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.subtypes_any, vec!["zombie".to_string()]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Siege Veteran (real corpus shape with token: falsy)
        let siege_veteran = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["soldier"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &siege_veteran)
            .unwrap()
            .unwrap()
        {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        predicate,
                        token: Some(false),
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.subtypes_any, vec!["soldier".to_string()]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        // Conflicting controller and previous_controller fail closed.
        let conflict = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "previous_controller", "op": "ne", "value": "$source.controller"}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &conflict).unwrap(), None);

        // Garna, Bloodfist of Keld carries permanent_state_version == 1 and must fail closed.
        let garna = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "permanent_state_version", "op": "eq", "value": 1}
                ]
            })),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &garna).unwrap(), None);
        assert_eq!(
            classify_missing_trigger(6, &garna).unwrap().variant,
            MissingTriggerVariant::PermanentStateSnapshotFilter
        );
    }

    #[test]
    fn handles_token_in_boolean_set_losslessly() {
        let with_ctrl = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "in", "value": [false, true]}
                ]
            })),
        );
        match lower_w8_trig_dies_combat(6, &with_ctrl).unwrap().unwrap() {
            TriggerEvent::Subscription(Subscription {
                timing:
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        predicate,
                        token: None,
                        ..
                    },
                ..
            }) => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
            }
            other => panic!("unexpected event: {other:?}"),
        }

        let only_false = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "token", "op": "in", "value": [false]})),
        );
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &only_false).unwrap().unwrap(),
            TriggerEvent::Subscription(Subscription {
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies,
                    token: Some(false),
                    ..
                },
                ..
            })
        ));

        // Tautology alone does not narrow and returns None.
        let tautology_only = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"field": "token", "op": "in", "value": [false, true]})),
        );
        assert_eq!(lower_w8_trig_dies_combat(6, &tautology_only).unwrap(), None);
    }

    #[test]
    fn damage_dealt_filtered_sets_batch_flag_from_coverage() {
        let condition = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "eq", "value": true}
            ]
        });

        let non_batch = make_ability("damage.dealt", "battlefield", Some(condition.clone()));
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &non_batch).unwrap().unwrap(),
            TriggerEvent::DamageDealtFiltered { batch: false, .. }
        ));

        let mut batch = make_ability("damage.dealt", "battlefield", Some(condition.clone()));
        batch.coverage.push(COVERAGE_BATCH_GENERIC.to_string());
        assert!(matches!(
            lower_w8_trig_dies_combat(6, &batch).unwrap().unwrap(),
            TriggerEvent::DamageDealtFiltered { batch: true, .. }
        ));
        assert_eq!(classify_missing_trigger(6, &batch), None);

        let mut cr603 = make_ability("damage.dealt", "battlefield", Some(condition));
        cr603.coverage.push(COVERAGE_BATCH_CR_603_2C.to_string());
        assert_eq!(lower_w8_trig_dies_combat(6, &cr603).unwrap(), None);
        assert!(matches!(
            classify_missing_trigger(6, &cr603),
            Some(MissingTriggerSpec {
                variant: MissingTriggerVariant::OneOrMoreBatchDamage,
                ..
            })
        ));
    }
}
