//! Standalone closed lowering helpers for W9 `#20` `creature.dies` observer triggers.
//!
//! Lowers exact corpus-verified `event_condition` envelopes directly into
//! [`crate::game::effects::w9_dies_observer::DiesObserverFilter`] without editing
//! any existing module.
//!
//! ## Corpus Verification (`np_project_v6_wave5/results.jsonl` + `corpus_enriched_jsonl`)
//! Verified against all 152 `unsupported ability envelope for event "creature.dies"`
//! findings (150 distinct cards, 103 solo):
//! - **K1a** (`50` / `35` solo, e.g. *Demonic Vigor*):
//!   `{"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}`
//! - **K1b** (`3` / `2` solo, e.g. *Slayer's Plate*):
//!   K1a + `{"field": "subtypes", "op": "contains_any", "value": ["human"]}`
//! - **K3a** (`14+`, e.g. *Midnight Entourage*, *Vengeful Dead*, *Scion of Opulence*,
//!   *Totentanz, Swarm Piper*, *Minotaur, Roxxon CEO*, *Xathrid Necromancer*):
//!   `ANY(card == "$source.ref", ALL(card != "$source.ref", ...))` with optional
//!   nested `all`, `types: ["creature"]`, `subtypes contains_any [...]`,
//!   `controller == "$source.controller"`, and `token == false`
//! - **K3b** (`6` / `5` solo, e.g. *Greenwarden of Murasa*):
//!   `ALL(card == "$source.ref", card_object_identity == "$source.logical_object_id")`
//! - **K4** (`14+`, e.g. *Skyclave Shadowcat*, *Blowfly Infestation*, *Rayblade Trooper*,
//!   *Basri's Lieutenant*, *Slurrk, All-Ingesting*, *Promising Duskmage*):
//!   `counter_names contains_any ["+1/+1" | "-1/-1"]` with optional
//!   `types: ["creature"]`, `controller == "$source.controller"`, `token == false`,
//!   or combined with K3a/K3b
//! - **K5a** (`7` / `7` solo, e.g. *Grim Harvest*, `active_zone: "graveyard"`):
//!   `{"field": "owner", "op": "eq", "value": "$source.owner"}` (optional `token == false`)
//! - **K5b** (`3` / `1` solo, e.g. *Field of Souls*):
//!   `ALL(owner == "$source.controller", token == false)`
//! - **K5c** (`4`, e.g. *Kheru Bloodsucker*, *Massacre Girl, Known Killer*):
//!   `controller == "$source.controller"|"ne"` + `toughness` bound (`gte`, `gt`, `lte`, `lt`)
//!   + optional `types: ["creature"]`
//! - **K5d** (`2` / `0` solo, e.g. *Grim Feast*):
//!   `{"field": "owner", "op": "ne", "value": "$source.controller"}`
//!
//! Explicitly out of scope (fails closed):
//! - **K2** (`16` / `10` solo, e.g. *Blood Cultist*):
//!   `source_dealt_damage_to_dead_incarnation_this_turn` (requires turn-scoped damage ledger)
//! - Non-`+1/+1`/`-1/-1` counter names (e.g. `bounty`, `slime`), `counter_names:count_gte`,
//!   standalone `card != "$source.ref"` (*Grakmaw*), `previous_controller`,
//!   `source_annotation.*`, `fixed_public_state_condition`, and `event_subscriptions`.
//!
//! ## Wiring Snippet (do NOT apply in standalone blitz)
//!
//! ### 1. `src/game/lowering/mod.rs`
//! ```rust,ignore
//! pub mod w9_dies_trigger;
//! ```
//!
//! ### 2. `src/game/lowering/triggers.rs` (near `lower_state_qualified_dies`, line ~1801)
//! ```rust,ignore
//! fn lower_dies_observer_extension(ability: &AbilityIR) -> LoweringResult<Option<LoweredDiesObserver>> {
//!     super::w9_dies_trigger::lower_dies_observer(ability)
//! }
//!
//! // Inside `lower_entry_trigger_extension` (when `!ability.has_coverage(COVERAGE_INTERVENING)`):
//! //   if let Some(kind) = lower_evolve_trigger(ability)? {
//! //       return Ok(Some(kind));
//! //   }
//! //   if let Some(kind) = lower_state_qualified_dies(ability)? {
//! //       return Ok(Some(kind));
//! //   }
//! //   if let Some(lowered) = super::w9_dies_trigger::lower_dies_observer(ability)? {
//! //       // Emit extended Timing::Zone { transition: ZoneTiming::Dies, .. } carrying
//! //       // `lowered.filter` (and register `lowered.source` on `Subscription`).
//! //       // Ensure `events/occurrences.rs` passes `DepartureReceipt` (with
//! //       // `DepartureDemand { effective: true, attachments: true, .. }` for K1)
//! //       // and pre-departure `counters_before` (for K4) to
//! //       // `effects::w9_dies_observer::matches_dies_observer`.
//! //   }
//! //
//! // Note: K5a (*Grim Harvest*) uses `active_zone == "graveyard"`; call
//! // `lower_dies_observer(ability)` from a path that permits both `"battlefield"`
//! // and `"graveyard"` (as `lower_trigger` already allows in `eligible_shell`).
//! ```

use serde_json::{Map, Value};

use crate::game::artifacts::CounterKind;
use crate::game::effects::w9_dies_observer::{
    DiesControllerRelation, DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
    ToughnessBound,
};
use crate::game::events::SourceRoster;

use super::context::{LoweringError, LoweringResult};
use super::input::AbilityIR;

const MAX_AST_DEPTH: u8 = 8;

/// A lowered `#20 creature.dies` observer subscription descriptor ready to be
/// attached to `Timing::Zone { transition: ZoneTiming::Dies, .. }` once the
/// artifact schema carries `DiesObserverFilter`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LoweredDiesObserver {
    pub source: SourceRoster,
    pub filter: DiesObserverFilter,
}

/// Lower a `creature.dies` [`AbilityIR`] into a closed [`LoweredDiesObserver`].
///
/// Returns:
/// - `Ok(None)` when the ability is not a `creature.dies` trigger, uses an
///   unsupported `active_zone`, has unsupported envelope fields, or uses a
///   condition outside the closed K1/K3/K4/K5 subset.
/// - `Err(_)` for explicit fail-closed diagnostics (e.g. K2 damage-ledger shape
///   or malformed known-shape predicates).
pub fn lower_dies_observer(ability: &AbilityIR) -> LoweringResult<Option<LoweredDiesObserver>> {
    if ability.event != "creature.dies" {
        return Ok(None);
    }
    let source = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" => SourceRoster::Graveyard,
        _ => return Ok(None),
    };
    if !ability.handlers.is_empty()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.destination.is_some()
        || ability.effects.is_empty()
    {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let Some(filter) = lower_dies_observer_condition(condition)? else {
        return Ok(None);
    };
    Ok(Some(LoweredDiesObserver { source, filter }))
}

/// Lower a raw `event_condition` JSON value for `creature.dies` into a closed
/// [`DiesObserverFilter`].
pub fn lower_dies_observer_condition(condition: &Value) -> LoweringResult<Option<DiesObserverFilter>> {
    let mut clauses = Vec::new();
    if !flatten_all(condition, MAX_AST_DEPTH, &mut clauses) {
        return Ok(None);
    }
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut filter = DiesObserverFilter::default();
    let mut saw_card_eq_self = false;
    let mut saw_logical_id_eq_self = false;
    let mut saw_self_or_matching = false;
    let mut saw_attached = false;
    let mut saw_controller = false;
    let mut saw_owner = false;
    let mut saw_non_token = false;
    let mut saw_subtypes = false;
    let mut saw_toughness = false;
    let mut saw_counter = false;
    let mut saw_creature_type = false;

    for clause in clauses {
        if let Some(map) = clause.as_object() {
            if map.len() == 1 && map.contains_key("any") {
                if saw_self_or_matching {
                    return Ok(None);
                }
                let Some(branch_filter) = parse_self_or_matching_any(map.get("any").unwrap()) else {
                    return Ok(None);
                };
                saw_self_or_matching = true;
                if !merge_self_or_matching(
                    &mut filter,
                    branch_filter,
                    &mut saw_controller,
                    &mut saw_non_token,
                    &mut saw_subtypes,
                    &mut saw_creature_type,
                ) {
                    return Ok(None);
                }
                continue;
            }
            if map.len() == 1 && map.contains_key("event_subscriptions") {
                return Ok(None);
            }
        }

        let Some((field, op, value)) = as_atom(clause) else {
            return Ok(None);
        };

        match (field, op) {
            ("source_dealt_damage_to_dead_incarnation_this_turn", _) => {
                return Err(LoweringError::native(
                    "creature.dies K2 (`source_dealt_damage_to_dead_incarnation_this_turn`) requires a turn-scoped damage ledger cleared in cleanup",
                ));
            }
            ("attachments", "contains_any") => {
                if saw_attached || !is_single_string_array(value, "$source.ref") {
                    return Ok(None);
                }
                saw_attached = true;
            }
            ("card", "eq") => {
                if saw_card_eq_self || value.as_str() != Some("$source.ref") {
                    return Ok(None);
                }
                saw_card_eq_self = true;
            }
            ("card_object_identity", "eq") => {
                if saw_logical_id_eq_self || value.as_str() != Some("$source.logical_object_id") {
                    return Ok(None);
                }
                saw_logical_id_eq_self = true;
            }
            ("types", "contains_any") => {
                if !is_single_string_array(value, "creature") || saw_creature_type {
                    return Ok(None);
                }
                saw_creature_type = true;
            }
            ("subtypes", "contains_any") => {
                if saw_subtypes {
                    return Ok(None);
                }
                let Some(subtypes) = parse_nonempty_string_list(value) else {
                    return Ok(None);
                };
                saw_subtypes = true;
                filter.subtypes_any = subtypes;
            }
            ("controller", "eq") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_controller = true;
                filter.controller = DiesControllerRelation::SourceController;
            }
            ("controller", "ne") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_controller = true;
                filter.controller = DiesControllerRelation::NotSourceController;
            }
            ("owner", "eq") => {
                if saw_owner {
                    return Ok(None);
                }
                match value.as_str() {
                    Some("$source.owner") => filter.owner = DiesOwnerRelation::SourceOwner,
                    Some("$source.controller") => filter.owner = DiesOwnerRelation::SourceController,
                    _ => return Ok(None),
                }
                saw_owner = true;
            }
            ("owner", "ne") => {
                if saw_owner || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_owner = true;
                filter.owner = DiesOwnerRelation::NotSourceController;
            }
            ("token", "eq") => {
                if saw_non_token || value.as_bool() != Some(false) {
                    return Ok(None);
                }
                saw_non_token = true;
                filter.non_token_only = true;
            }
            ("toughness", op @ ("gte" | "gt" | "lte" | "lt")) => {
                if saw_toughness {
                    return Ok(None);
                }
                let Some(bound) = parse_toughness_bound(op, value) else {
                    return Ok(None);
                };
                saw_toughness = true;
                filter.toughness = Some(bound);
            }
            ("counter_names", "contains_any") => {
                if saw_counter {
                    return Ok(None);
                }
                let Some(kind) = parse_supported_counter(value) else {
                    return Ok(None);
                };
                saw_counter = true;
                filter.required_counter = Some(kind);
            }
            _ => return Ok(None),
        }
    }

    // `card_object_identity == $source.logical_object_id` is only valid paired with `card == $source.ref`.
    if saw_logical_id_eq_self && !saw_card_eq_self {
        return Ok(None);
    }

    // Reject conflicting subject selectors.
    let subject_modes = usize::from(saw_attached)
        + usize::from(saw_self_or_matching)
        + usize::from(saw_card_eq_self);
    if subject_modes > 1 {
        return Ok(None);
    }

    filter.subject = if saw_attached {
        DiesSubjectFilter::AttachedToSource
    } else if saw_self_or_matching {
        DiesSubjectFilter::SelfOrMatching
    } else if saw_card_eq_self {
        DiesSubjectFilter::SelfIncarnation
    } else {
        DiesSubjectFilter::Any
    };

    filter.require_creature = true;

    // Require at least one recognized narrowing predicate beyond `types: ["creature"]`.
    let has_narrowing = filter.subject != DiesSubjectFilter::Any
        || filter.controller != DiesControllerRelation::Any
        || filter.owner != DiesOwnerRelation::Any
        || filter.non_token_only
        || !filter.subtypes_any.is_empty()
        || filter.toughness.is_some()
        || filter.required_counter.is_some();
    if !has_narrowing {
        return Ok(None);
    }

    Ok(Some(filter))
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

struct SelfOrMatchingBranch {
    controller: DiesControllerRelation,
    non_token_only: bool,
    subtypes_any: Vec<String>,
    saw_creature_type: bool,
}

fn parse_self_or_matching_any(any_val: &Value) -> Option<SelfOrMatchingBranch> {
    let branches = any_val.as_array()?;
    if branches.len() != 2 {
        return None;
    }

    let (self_branch, other_branch) = if is_card_eq_self(&branches[0]) {
        (&branches[0], &branches[1])
    } else if is_card_eq_self(&branches[1]) {
        (&branches[1], &branches[0])
    } else {
        return None;
    };
    let _ = self_branch;

    let mut other_clauses = Vec::new();
    if !flatten_all(other_branch, MAX_AST_DEPTH, &mut other_clauses) || other_clauses.is_empty() {
        return None;
    }

    let mut saw_card_ne_self = false;
    let mut saw_controller = false;
    let mut saw_non_token = false;
    let mut saw_subtypes = false;
    let mut saw_creature_type = false;

    let mut controller = DiesControllerRelation::Any;
    let mut non_token_only = false;
    let mut subtypes_any = Vec::new();

    for clause in other_clauses {
        let (field, op, value) = as_atom(clause)?;
        match (field, op) {
            ("card", "ne") => {
                if saw_card_ne_self || value.as_str() != Some("$source.ref") {
                    return None;
                }
                saw_card_ne_self = true;
            }
            ("controller", "eq") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return None;
                }
                saw_controller = true;
                controller = DiesControllerRelation::SourceController;
            }
            ("controller", "ne") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return None;
                }
                saw_controller = true;
                controller = DiesControllerRelation::NotSourceController;
            }
            ("types", "contains_any") => {
                if saw_creature_type || !is_single_string_array(value, "creature") {
                    return None;
                }
                saw_creature_type = true;
            }
            ("subtypes", "contains_any") => {
                if saw_subtypes {
                    return None;
                }
                subtypes_any = parse_nonempty_string_list(value)?;
                saw_subtypes = true;
            }
            ("token", "eq") => {
                if saw_non_token || value.as_bool() != Some(false) {
                    return None;
                }
                saw_non_token = true;
                non_token_only = true;
            }
            _ => return None,
        }
    }

    if !saw_card_ne_self {
        return None;
    }

    Some(SelfOrMatchingBranch {
        controller,
        non_token_only,
        subtypes_any,
        saw_creature_type,
    })
}

fn merge_self_or_matching(
    filter: &mut DiesObserverFilter,
    branch: SelfOrMatchingBranch,
    saw_controller: &mut bool,
    saw_non_token: &mut bool,
    saw_subtypes: &mut bool,
    saw_creature_type: &mut bool,
) -> bool {
    if branch.controller != DiesControllerRelation::Any {
        if *saw_controller {
            return false;
        }
        *saw_controller = true;
        filter.controller = branch.controller;
    }
    if branch.non_token_only {
        if *saw_non_token {
            return false;
        }
        *saw_non_token = true;
        filter.non_token_only = true;
    }
    if !branch.subtypes_any.is_empty() {
        if *saw_subtypes {
            return false;
        }
        *saw_subtypes = true;
        filter.subtypes_any = branch.subtypes_any;
    }
    if branch.saw_creature_type {
        *saw_creature_type = true;
    }
    true
}

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn as_atom(node: &Value) -> Option<(&str, &str, &Value)> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) {
        return None;
    }
    let field = map.get("field")?.as_str()?;
    let op = map.get("op")?.as_str()?;
    let value = map.get("value")?;
    Some((field, op, value))
}

fn is_card_eq_self(node: &Value) -> bool {
    matches!(as_atom(node), Some(("card", "eq", Value::String(s))) if s == "$source.ref")
}

fn flatten_all<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    if map.len() == 1
        && let Some(all_val) = map.get("all")
    {
        if depth == 0 {
            return false;
        }
        let Some(children) = all_val.as_array() else {
            return false;
        };
        if children.is_empty() {
            return false;
        }
        for child in children {
            if !flatten_all(child, depth - 1, out) {
                return false;
            }
        }
        return true;
    }
    out.push(node);
    true
}

fn is_single_string_array(value: &Value, expected: &str) -> bool {
    let Some(items) = value.as_array() else {
        return false;
    };
    items.len() == 1 && items[0].as_str() == Some(expected)
}

fn parse_nonempty_string_list(value: &Value) -> Option<Vec<String>> {
    let items = value.as_array()?;
    if items.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = item.as_str()?;
        let trimmed = s.trim();
        if trimmed.is_empty() || trimmed != s {
            return None;
        }
        out.push(trimmed.to_ascii_lowercase());
    }
    Some(out)
}

fn parse_toughness_bound(op: &str, value: &Value) -> Option<ToughnessBound> {
    let raw = value.as_i64()?;
    let n = i32::try_from(raw).ok()?;
    match op {
        "gte" => Some(ToughnessBound::AtLeast(n)),
        "gt" => Some(ToughnessBound::AtLeast(n.checked_add(1)?)),
        "lte" => Some(ToughnessBound::AtMost(n)),
        "lt" => Some(ToughnessBound::AtMost(n.checked_sub(1)?)),
        _ => None,
    }
}

fn parse_supported_counter(value: &Value) -> Option<CounterKind> {
    let items = value.as_array()?;
    if items.len() != 1 {
        return None;
    }
    match items[0].as_str()? {
        "+1/+1" => Some(CounterKind::PlusOnePlusOne),
        "-1/-1" => Some(CounterKind::MinusOneMinusOne),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Unit tests (fixtures copied verbatim from corpus_enriched_jsonl)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn dies_ability(active_zone: &str, condition: Value) -> AbilityIR {
        AbilityIR {
            event: "creature.dies".to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![json!({"op": "draw", "amount": 1})],
            event_condition: Some(condition),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn k1a_demonic_vigor_attached_creature_dies() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "field": "attachments",
                "op": "contains_any",
                "value": ["$source.ref"]
            }),
        );
        let lowered = lower_dies_observer(&ability)
            .expect("should not error")
            .expect("should lower K1a");
        assert_eq!(lowered.source, SourceRoster::Battlefield);
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k1b_slayers_plate_attached_subtype_dies() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                    {"field": "subtypes", "op": "contains_any", "value": ["human"]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&ability)
            .expect("should not error")
            .expect("should lower K1b");
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                subtypes_any: vec!["human".to_string()],
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k3a_midnight_entourage_vengeful_dead_and_nested_scion() {
        let midnight = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["aetherborn"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&midnight).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["aetherborn".to_string()],
                ..DiesObserverFilter::default()
            }
        );

        let vengeful = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&vengeful).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::Any,
                subtypes_any: vec!["zombie".to_string()],
                ..DiesObserverFilter::default()
            }
        );

        let scion = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"all": [
                            {"field": "subtypes", "op": "contains_any", "value": ["vampire"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"}
                        ]},
                        {"field": "token", "op": "eq", "value": false}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&scion).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                non_token_only: true,
                subtypes_any: vec!["vampire".to_string()],
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k3b_greenwarden_self_incarnation() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
                ]
            }),
        );
        let lowered = lower_dies_observer(&ability).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfIncarnation,
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k4_skyclave_blowfly_rayblade_and_slurrk() {
        let skyclave = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&skyclave).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );

        let blowfly = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["-1/-1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&blowfly).unwrap().unwrap().filter,
            DiesObserverFilter {
                required_counter: Some(CounterKind::MinusOneMinusOne),
                ..DiesObserverFilter::default()
            }
        );

        let rayblade = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                    ]},
                    {"field": "token", "op": "eq", "value": false}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&rayblade).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                non_token_only: true,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );

        let slurrk = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"any": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"all": [
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"}
                        ]}
                    ]},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&slurrk).unwrap().unwrap().filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k5_owner_nontoken_and_toughness_bounds() {
        // K5a: Grim Harvest (graveyard active zone)
        let grim_harvest = dies_ability(
            "graveyard",
            json!({"field": "owner", "op": "eq", "value": "$source.owner"}),
        );
        let lowered = lower_dies_observer(&grim_harvest).unwrap().unwrap();
        assert_eq!(lowered.source, SourceRoster::Graveyard);
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            }
        );

        // K5b: Field of Souls
        let field_of_souls = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "eq", "value": false}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&field_of_souls).unwrap().unwrap().filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceController,
                non_token_only: true,
                ..DiesObserverFilter::default()
            }
        );

        // K5c: Kheru Bloodsucker
        let kheru = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "toughness", "op": "gte", "value": 4}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&kheru).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                toughness: Some(ToughnessBound::AtLeast(4)),
                ..DiesObserverFilter::default()
            }
        );

        // K5c variant: Massacre Girl, Known Killer (toughness < 1 => AtMost(0))
        let massacre_girl = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "toughness", "op": "lt", "value": 1}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&massacre_girl).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::NotSourceController,
                toughness: Some(ToughnessBound::AtMost(0)),
                ..DiesObserverFilter::default()
            }
        );

        // K5d: Grim Feast
        let grim_feast = dies_ability(
            "battlefield",
            json!({"field": "owner", "op": "ne", "value": "$source.controller"}),
        );
        assert_eq!(
            lower_dies_observer(&grim_feast).unwrap().unwrap().filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::NotSourceController,
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn fail_closed_on_k2_unknown_counters_and_malformed_shapes() {
        // K2 explicitly returns Err
        let blood_cultist = dies_ability(
            "battlefield",
            json!({
                "field": "source_dealt_damage_to_dead_incarnation_this_turn",
                "op": "eq",
                "value": true
            }),
        );
        assert!(lower_dies_observer(&blood_cultist).is_err());

        // Unsupported counter name (Shay Cormac)
        let bounty = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["bounty"]}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&bounty).unwrap(), None);

        // `token: 0` (int) must NOT be conflated with `false` (bool)
        let int_token = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "eq", "value": 0}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&int_token).unwrap(), None);

        // `card_object_identity` without `card == $source.ref`
        let orphan_id = dies_ability(
            "battlefield",
            json!({
                "field": "card_object_identity",
                "op": "eq",
                "value": "$source.logical_object_id"
            }),
        );
        assert_eq!(lower_dies_observer(&orphan_id).unwrap(), None);

        // Unrelated event
        let mut wrong_event = dies_ability(
            "battlefield",
            json!({"field": "owner", "op": "eq", "value": "$source.owner"}),
        );
        wrong_event.event = "permanent.leave".to_string();
        assert_eq!(lower_dies_observer(&wrong_event).unwrap(), None);
    }
}
