//! Wave 9/7 closed lowering helpers for `artifacts::damage_filter::DamageDealtFilter`
//! (`#14 damage.dealt` — D1–D4, plus faithful `damage.received` recipient shapes).
//!
//! Shapes below were verified directly against `np_project_v6_wave5/results.jsonl`
//! and `corpus_enriched_jsonl` (182 blocked `damage.dealt` findings on
//! `active_zone = "battlefield"`):
//! - **D1 (controlled creature/artifact/subtype combat damage to player):**
//!   - *Reconnaissance Mission* (19 hits): `source_controller == $source.controller`,
//!     `target_kind == "player"`, `combat truthy true`
//!   - *Professional Face-Breaker* (15 hits, `one_or_more_event_batch`),
//!     *Marisi, Breaker of the Coil* (3 hits): + `source_types contains_any ["creature"]`
//!   - *Rakish Heir* (2 hits), *Ingenious Infiltrator* (2 hits),
//!     *Sharding Sphinx* (2 hits), *Black Widow, Deadly Hunter* (3 hits):
//!     nested `{"all": [{"all": [...]}, ...]}` conjuncts with `source_subtypes`,
//!     `source_types`, and `source_keywords` (`["deathtouch"]`)
//!   - *Thopter Spy Network* (3 hits, batch): two separate `source_types` conjuncts
//!     (`["creature"]` and `["artifact"]`) merged into `types_all`
//!   - *Ray Fillet, Wave Warrior* (3 hits): `source_had_any_counter == true`
//!   - *Oona's Blackguard* (2 hits): `source_had_plus_one_counter == true`
//!   - *SP//dr, Piloted by Peni* (3 hits): `source_permanent_state_version == 1` +
//!     `source_permanent_state_modified == true`
//!   - *Curiosity Crafter* (1 hit): `source_is_creature_token == true`
//!   - *Loki, the Deceiver* (1 hit, batch): `source_subtypes contains_any ["villain"]`
//! - **D2 (attached-source and source-or-attached damage):**
//!   - *Armadillo Cloak* (5 hits): bare `source_attachment_target_ref == $context.source`
//!   - *Umezawa's Jitte* (4 hits): + `combat truthy true`
//!   - *Curiosity* (3 hits): + `target_kind == "player"` + `target != $source.controller`
//!   - *Sigil of Sleep* (3 hits): + `target_kind == "player"`
//!   - *Glamdring* (3 hits): + `target_kind == "player"` + `combat truthy true` +
//!     `source_types contains_any ["creature"]`
//!   - *Acquisition Octopus* (3 hits):
//!     `any([source_logical_object_id == $source.logical_object_id, source_attachment_target_ref == $context.source])`
//!     + `source_zone == "battlefield"` + `target_kind == "player"` + `combat truthy true`
//!     + `source_types contains_any ["creature"]`
//! - **D3 (self-source damage):**
//!   - *Amarant Coral* (4 hits): `source == $source.ref`,
//!     `source_logical_object_id == $source.logical_object_id`, `source_zone == "battlefield"`,
//!     `source_types contains_any ["creature"]`, `combat == true`, `target_kind == "player"`,
//!     `target != $source.controller`
//!   - `target_kind == "permanent"` (+ `target_types` / `target_subtypes` / `not`) ->
//!     `DamageRecipientFilter::Permanent { predicate }`
//!   - `any([target_kind == "player", all([target_kind == "permanent", target_types contains_any ["creature"]])])`
//!     -> `DamageRecipientFilter::PlayerOrCreature`
//! - **D4 (damage dealt to source controller):**
//!   - *Daredevil, Fearless Fighter* (3 hits): `target_kind == "player"`,
//!     `target == $source.controller`
//! - **CR 120.8 / redundant conjuncts:**
//!   - `{"field": "amount", "op": "gt", "value": 0}` is redundant with
//!     `DamageDealtFilter::matches` (`if ctx.amount == 0 { return false; }`).
//!
//! Every unrepresentable clause, operator, non-battlefield zone, conflicting
//! constraint, or non-strict JSON type fails closed with `LoweringError::native`.
//!
//! ## Wiring snippet for `lowering/mod.rs` and `lowering/triggers.rs`
//!
//! In `lowering/mod.rs`:
//! ```rust,ignore
//! pub mod w9_damage_filter;
//! ```
//!
//! In `lowering/triggers.rs`, inside `lower_v6_event_subscription` (after
//! checking `ability.event == "damage.dealt"` and existing narrow matchers, or
//! before `lower_legacy_life_or_damage`):
//! ```rust,ignore
//! if ability.event == "damage.dealt" {
//!     if let Some(filter) =
//!         crate::lowering::triggers::combat::damage::lower_damage_dealt_filter(ctx, ability)?
//!     {
//!         // Wrap `filter` into your `Timing::DamageDealt` / `TriggerEvent::DamageDealt`
//!         // variant once the closed `DamageDealtFilter` slot is added on `Timing` or
//!         // `TriggerEvent`.
//!         return Ok(Some(AbilityKind::Triggered {
//!             event: TriggerEvent::DamageDealtFiltered { filter },
//!         }));
//!     }
//! }
//! ```
//! For batch-tagged abilities (`coverage` contains `"one_or_more_event_batch"`),
//! call `lower_damage_dealt_filter_allowing_batch(ctx, ability)?` and pair the
//! returned `DamageDealtFilter` with the batch-mode subscription flag.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::damage_filter::{
    DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, CounterMinimumFilter, MAX_ANY_OF_BRANCHES, ObjectPredicate,
    ObjectStatePredicate, PowerBound, SeatRelation,
};
use _np_rules_native::game::artifacts::{CardType, Keyword};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{parse_card_type, parse_keyword};

/// Coverage tag emitted on `OneOrMore` batched combat damage triggers
/// (e.g., *Professional Face-Breaker*, *Thopter Spy Network*, *Loki, the Deceiver*).
pub(crate) const COVERAGE_ONE_OR_MORE_BATCH: &str = "one_or_more_event_batch";

/// Alternate CR 603.2c batch coverage tag emitted on cards such as
/// *Sierra, Nuka's Biggest Fan*.
pub(crate) const COVERAGE_CR_603_2C_BATCH: &str = "cr-603-2c-one-or-more-batch";

/// Return true when an ability carries either recognized `OneOrMore` batch tag.
fn is_one_or_more_batch(ability: &AbilityIR) -> bool {
    ability.has_coverage(COVERAGE_ONE_OR_MORE_BATCH)
        || ability.has_coverage(COVERAGE_CR_603_2C_BATCH)
}

/// Hard guard against pathological nesting in `{"all": [...]}` envelopes.
const MAX_ALL_FLATTEN_DEPTH: usize = 8;

/// Strict helper for constructing a native lowering failure.
/// Strictly compare two JSON values without conflating `1`/`0` with `true`/`false`
/// or integers with floats.
fn json_exact_eq(actual: &Value, expected: &Value) -> bool {
    match (actual, expected) {
        (Value::Null, Value::Null) => true,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Number(a), Value::Number(b)) => {
            if let (Some(ai), Some(bi)) = (a.as_i64(), b.as_i64()) {
                ai == bi
            } else if let (Some(au), Some(bu)) = (a.as_u64(), b.as_u64()) {
                au == bu
            } else if let (Some(af), Some(bf)) = (a.as_f64(), b.as_f64()) {
                a.is_f64() && b.is_f64() && af == bf
            } else {
                false
            }
        }
        (Value::String(a), Value::String(b)) => a == b,
        (Value::Array(a), Value::Array(b)) => {
            a.len() == b.len() && a.iter().zip(b).all(|(l, r)| json_exact_eq(l, r))
        }
        (Value::Object(a), Value::Object(b)) => {
            a.len() == b.len()
                && b.iter()
                    .all(|(k, v)| a.get(k).is_some_and(|av| json_exact_eq(av, v)))
        }
        _ => false,
    }
}

/// Recursively flatten nested `{"all": [...]}` conjuncts into a flat list of
/// leaf clauses, failing closed on empty `all`, non-array `all`, extra sibling
/// keys, or excessive nesting depth.
pub(crate) fn flatten_all_conjuncts<'a>(condition: &'a Value) -> LoweringResult<Vec<&'a Value>> {
    let mut out = Vec::new();
    flatten_all_inner(condition, 0, &mut out)?;
    Ok(out)
}

fn flatten_all_inner<'a>(
    node: &'a Value,
    depth: usize,
    out: &mut Vec<&'a Value>,
) -> LoweringResult<()> {
    if depth > MAX_ALL_FLATTEN_DEPTH {
        return Err(err("damage.dealt condition exceeds max nested `all` depth"));
    }
    if let Some(map) = node.as_object() {
        if map.contains_key("all") {
            if map.len() != 1 {
                return Err(err(
                    "damage.dealt `all` node must not carry extra sibling keys",
                ));
            }
            let items = map["all"]
                .as_array()
                .ok_or_else(|| err("damage.dealt `all` node must be a JSON array"))?;
            if items.is_empty() {
                return Err(err("damage.dealt `all` node must not be empty"));
            }
            for item in items {
                flatten_all_inner(item, depth + 1, out)?;
            }
            return Ok(());
        }
    }
    out.push(node);
    Ok(())
}

/// Parsed view of a `{"field": ..., "op": ..., "value": ...}` atom.
struct Atom<'a> {
    field: &'a str,
    op: &'a str,
    value: Option<&'a Value>,
}

fn as_atom(node: &Value) -> Option<Atom<'_>> {
    let map = node.as_object()?;
    let field = map.get("field")?.as_str()?;
    let op = map.get("op")?.as_str()?;
    let has_value = map.contains_key("value");
    let expected_len = if has_value { 3 } else { 2 };
    if map.len() != expected_len {
        return None;
    }
    Some(Atom {
        field,
        op,
        value: map.get("value"),
    })
}

fn parse_bool_clause(atom: &Atom<'_>) -> LoweringResult<bool> {
    match atom.op {
        "truthy" => match atom.value {
            None => Ok(true),
            Some(Value::Bool(true)) => Ok(true),
            Some(Value::Bool(false)) => Ok(false),
            Some(_) => Err(err(format!(
                "damage.dealt `{}` truthy clause requires boolean value",
                atom.field
            ))),
        },
        "falsy" => match atom.value {
            None => Ok(false),
            Some(Value::Bool(true)) => Ok(false),
            Some(Value::Bool(false)) => Ok(true),
            Some(_) => Err(err(format!(
                "damage.dealt `{}` falsy clause requires boolean value",
                atom.field
            ))),
        },
        "eq" => match atom.value {
            Some(Value::Bool(flag)) => Ok(*flag),
            _ => Err(err(format!(
                "damage.dealt `{}` eq clause requires strict boolean value",
                atom.field
            ))),
        },
        other => Err(err(format!(
            "damage.dealt `{}` does not support op `{other}`",
            atom.field
        ))),
    }
}

fn parse_nonempty_str_array(atom: &Atom<'_>) -> LoweringResult<Vec<String>> {
    let items = atom.value.and_then(Value::as_array).ok_or_else(|| {
        err(format!(
            "damage.dealt `{}` requires string array value",
            atom.field
        ))
    })?;
    if items.is_empty() {
        return Err(err(format!(
            "damage.dealt `{}` array must not be empty",
            atom.field
        )));
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = item
            .as_str()
            .ok_or_else(|| {
                err(format!(
                    "damage.dealt `{}` array entries must be strings",
                    atom.field
                ))
            })?
            .trim()
            .to_ascii_lowercase();
        if s.is_empty() {
            return Err(err(format!(
                "damage.dealt `{}` array entries must be non-empty",
                atom.field
            )));
        }
        if !out.contains(&s) {
            out.push(s);
        }
    }
    out.sort();
    Ok(out)
}

fn push_unique_sorted<T: Ord + Eq>(dst: &mut Vec<T>, item: T) {
    if !dst.contains(&item) {
        dst.push(item);
        dst.sort();
    }
}

fn is_self_ref_atom(node: &Value) -> bool {
    let Some(atom) = as_atom(node) else {
        return false;
    };
    atom.op == "eq"
        && matches!(
            (atom.field, atom.value.and_then(Value::as_str)),
            ("source", Some("$source.ref"))
                | (
                    "source_logical_object_id",
                    Some("$source.logical_object_id")
                )
        )
}

fn is_attached_to_source_atom(node: &Value) -> bool {
    let Some(atom) = as_atom(node) else {
        return false;
    };
    atom.field == "source_attachment_target_ref"
        && atom.op == "eq"
        && atom.value.and_then(Value::as_str) == Some("$context.source")
}

fn is_self_branch(node: &Value) -> bool {
    if is_self_ref_atom(node) {
        return true;
    }
    if let Ok(leaves) = flatten_all_conjuncts(node) {
        return !leaves.is_empty() && leaves.iter().all(|leaf| is_self_ref_atom(leaf));
    }
    false
}

fn is_opponent_zone_branch(
    node: &Value,
    expected_zones: &[&str],
    actor_field: &str,
) -> bool {
    let Ok(leaves) = flatten_all_conjuncts(node) else {
        return false;
    };
    if leaves.len() != 3 {
        return false;
    }
    let mut saw_zones = false;
    let mut saw_truthy = false;
    let mut saw_ne_ctrl = false;
    for leaf in leaves {
        let Some(atom) = as_atom(leaf) else {
            return false;
        };
        if atom.field == "source_zone" && atom.op == "in" {
            let Ok(mut zones) = parse_nonempty_str_array(&atom) else {
                return false;
            };
            zones.sort();
            let mut expected: Vec<String> = expected_zones.iter().map(|s| (*s).to_owned()).collect();
            expected.sort();
            if zones != expected || saw_zones {
                return false;
            }
            saw_zones = true;
        } else if atom.field == actor_field && atom.op == "truthy" {
            if parse_bool_clause(&atom).ok() != Some(true) || saw_truthy {
                return false;
            }
            saw_truthy = true;
        } else if atom.field == actor_field
            && atom.op == "ne"
            && atom.value.and_then(Value::as_str) == Some("$source.controller")
        {
            if saw_ne_ctrl {
                return false;
            }
            saw_ne_ctrl = true;
        } else {
            return false;
        }
    }
    saw_zones && saw_truthy && saw_ne_ctrl
}

fn is_opponent_by_zone_disjunction(a: &Value, b: &Value) -> bool {
    is_opponent_zone_branch(a, &["battlefield", "stack"], "source_controller")
        && is_opponent_zone_branch(
            b,
            &["command", "exile", "graveyard", "hand", "library"],
            "source_owner",
        )
}

fn try_lower_self_or_other_controlled(self_node: &Value, other_node: &Value) -> Option<ObjectPredicate> {
    if !is_self_branch(self_node) {
        return None;
    }
    let leaves = flatten_all_conjuncts(other_node).ok()?;
    if leaves.is_empty() {
        return None;
    }
    let mut sub = FilterBuilder::default();
    for leaf in leaves {
        let map = leaf.as_object()?;
        if map.contains_key("any") || map.contains_key("not") {
            return None;
        }
        let atom = as_atom(leaf)?;
        if !matches!(
            atom.field,
            "source"
                | "card"
                | "source_logical_object_id"
                | "source_controller"
                | "source_zone"
                | "source_types"
                | "source_subtypes"
                | "source_supertypes"
                | "source_colors"
                | "source_keywords"
                | "source_is_creature_token"
                | "source_is_commander"
        ) {
            return None;
        }
        sub.apply_atom(map, &atom).ok()?;
    }
    if !(sub.exclude_source || sub.saw_source_logical_id_ne) {
        return None;
    }
    if sub.source_relation != Some(DamageSourceRelation::ControlledBySourceController) {
        return None;
    }
    if !sub.source_predicate_used {
        return None;
    }
    if sub.source_predicate.zones.is_empty() {
        sub.source_predicate.zones.push(Zone::Battlefield);
    }
    sub.source_predicate.validate().ok()?;
    Some(sub.source_predicate)
}

fn is_target_player_atom(node: &Value) -> bool {
    let Some(atom) = as_atom(node) else {
        return false;
    };
    atom.field == "target_kind"
        && atom.op == "eq"
        && atom.value.and_then(Value::as_str) == Some("player")
}

fn is_target_creature_branch(node: &Value) -> bool {
    let Ok(leaves) = flatten_all_conjuncts(node) else {
        return false;
    };
    if leaves.len() != 2 {
        return false;
    }
    let mut saw_perm = false;
    let mut saw_creature = false;
    for leaf in leaves {
        let Some(atom) = as_atom(leaf) else {
            return false;
        };
        if atom.field == "target_kind"
            && atom.op == "eq"
            && atom.value.and_then(Value::as_str) == Some("permanent")
        {
            saw_perm = true;
        } else if atom.field == "target_types"
            && atom.op == "contains_any"
            && atom.value.is_some_and(|v| {
                json_exact_eq(v, &Value::Array(vec![Value::String("creature".to_owned())]))
            })
        {
            saw_creature = true;
        } else {
            return false;
        }
    }
    saw_perm && saw_creature
}

/// Merge a `types` `contains_any` clause into an `ObjectPredicate`.
///
/// A singleton `contains_any: ["x"]` is semantically identical to `types_all: ["x"]`,
/// so multiple singleton conjuncts (e.g., *Thopter Spy Network*'s `["creature"]` and
/// `["artifact"]`) merge faithfully without losing either constraint.
fn merge_types_contains_any(
    predicate: &mut ObjectPredicate,
    names: &[String],
) -> LoweringResult<()> {
    let parsed: Vec<CardType> = names
        .iter()
        .map(|name| parse_card_type(name))
        .collect::<LoweringResult<Vec<_>>>()?;
    if parsed.len() == 1 {
        push_unique_sorted(&mut predicate.types_all, parsed[0]);
    } else if predicate.types_any.is_empty() {
        predicate.types_any = parsed;
        predicate.types_any.sort();
    } else {
        return Err(err(
            "damage.dealt cannot combine multiple multi-element `types` `contains_any` clauses",
        ));
    }
    Ok(())
}

/// Merge a `subtypes` `contains_any` clause into an `ObjectPredicate`.
fn merge_subtypes_contains_any(
    predicate: &mut ObjectPredicate,
    names: &[String],
) -> LoweringResult<()> {
    if names.len() == 1 {
        push_unique_sorted(&mut predicate.subtypes_all, names[0].clone());
    } else if predicate.subtypes_any.is_empty() {
        predicate.subtypes_any = names.to_vec();
        predicate.subtypes_any.sort();
    } else {
        return Err(err(
            "damage.dealt cannot combine multiple multi-element `subtypes` `contains_any` clauses",
        ));
    }
    Ok(())
}

/// Merge a `supertypes` `contains_any` clause into `ObjectPredicate::supertypes_all`.
/// Multi-element supertype disjunctions fail closed because `ObjectPredicate` only has
/// `supertypes_all` and `supertypes_none`.
fn merge_supertypes_contains_any(
    predicate: &mut ObjectPredicate,
    names: &[String],
) -> LoweringResult<()> {
    if names.len() != 1 {
        return Err(err(
            "damage.dealt `supertypes` `contains_any` with multiple supertypes has no flat ObjectPredicate representation",
        ));
    }
    push_unique_sorted(&mut predicate.supertypes_all, names[0].clone());
    Ok(())
}

/// Lower a single source-characteristic branch of an `any` disjunction into a flat
/// `ObjectPredicate` suitable for `ObjectPredicate::any_of` (e.g. *Aya of Alexandria*).
///
/// Returns `Ok(None)` when the node is not a supported single source-characteristic atom.
fn try_lower_source_any_of_branch(node: &Value) -> LoweringResult<Option<ObjectPredicate>> {
    let Some(atom) = as_atom(node) else {
        return Ok(None);
    };
    let mut branch = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    match (atom.field, atom.op) {
        ("source_types", "contains_any") => {
            let names = parse_nonempty_str_array(&atom)?;
            merge_types_contains_any(&mut branch, &names)?;
            Ok(Some(branch))
        }
        ("source_subtypes", "contains_any") => {
            let names = parse_nonempty_str_array(&atom)?;
            merge_subtypes_contains_any(&mut branch, &names)?;
            Ok(Some(branch))
        }
        ("source_supertypes", "contains_any") => {
            let names = parse_nonempty_str_array(&atom)?;
            merge_supertypes_contains_any(&mut branch, &names)?;
            Ok(Some(branch))
        }
        ("source_keywords", "contains_any") => {
            let names = parse_nonempty_str_array(&atom)?;
            merge_keywords_contains_any(&mut branch, &names)?;
            Ok(Some(branch))
        }
        ("source_colors", "eq") => {
            if atom
                .value
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty)
            {
                branch.colorless = Some(true);
                Ok(Some(branch))
            } else {
                Ok(None)
            }
        }
        _ => Ok(None),
    }
}

/// Return true if `field` is a recipient-side atom supported when lowering
/// `DamageRecipientFilter::AnyOf` branches.
fn is_recipient_atom_field(field: &str) -> bool {
    matches!(
        field,
        "target_kind"
            | "target"
            | "player"
            | "target_controller"
            | "target_types"
            | "target_subtypes"
            | "target_supertypes"
    )
}

/// Lower a single recipient branch of an `any` disjunction into a closed
/// [`DamageRecipientFilter`] suitable for `DamageRecipientFilter::AnyOf`
/// (e.g. *Archpriest of Shadows*, *Beamtown Beatstick*, *Bilbo, Unexpected Adventurer*,
/// *Deeproot Wayfinder*, *Psychic Frog*).
///
/// Returns `Ok(None)` when the node is not a pure recipient-side constraint.
fn try_lower_recipient_any_of_branch(
    node: &Value,
) -> LoweringResult<Option<DamageRecipientFilter>> {
    let Ok(leaves) = flatten_all_conjuncts(node) else {
        return Ok(None);
    };
    if leaves.is_empty() {
        return Ok(None);
    }
    let mut branch_builder = FilterBuilder::default();
    for leaf in leaves {
        let Some(map) = leaf.as_object() else {
            return Ok(None);
        };
        if map.len() == 1 {
            if let Some(inner) = map.get("not") {
                let Some(atom) = as_atom(inner) else {
                    return Ok(None);
                };
                if !is_recipient_atom_field(atom.field) {
                    return Ok(None);
                }
                branch_builder.apply_not(inner)?;
                continue;
            }
            return Ok(None);
        }
        let Some(atom) = as_atom(leaf) else {
            return Ok(None);
        };
        if !is_recipient_atom_field(atom.field) {
            return Ok(None);
        }
        branch_builder.apply_atom(map, &atom)?;
    }
    if branch_builder.target_kind.is_none() {
        return Ok(None);
    }
    let filter = branch_builder.finish()?;
    Ok(Some(filter.recipient))
}

/// Return true if a JSON object looks like the flat `damage.dealt` descriptor
/// emitted for cards like *The Master, Mesmerist* (`combat_only`, `recipient`,
/// `source_has_keyword`, `source_is_creature`).
fn is_flat_damage_descriptor(map: &Map<String, Value>) -> bool {
    !map.is_empty()
        && !map.contains_key("all")
        && !map.contains_key("any")
        && !map.contains_key("not")
        && !map.contains_key("field")
        && (map.contains_key("combat_only")
            || map.contains_key("recipient")
            || map.contains_key("source_has_keyword")
            || map.contains_key("source_is_creature"))
}

/// Lower a flat `damage.dealt` descriptor into a closed [`DamageDealtFilter`].
/// Fails closed on any unknown key or non-strict value type.
fn lower_flat_damage_descriptor(map: &Map<String, Value>) -> LoweringResult<DamageDealtFilter> {
    let mut builder = FilterBuilder::default();
    for (key, value) in map {
        match key.as_str() {
            "combat_only" => {
                let flag = value.as_bool().ok_or_else(|| {
                    err("flat damage.dealt `combat_only` requires strict boolean value")
                })?;
                builder.set_combat(flag)?;
            }
            "recipient" => {
                let rel = value
                    .as_str()
                    .ok_or_else(|| err("flat damage.dealt `recipient` requires string value"))?;
                match rel {
                    "player" => builder.set_target_kind(TargetKind::Player)?,
                    "opponent" => {
                        builder.set_target_kind(TargetKind::Player)?;
                        builder.set_player_relation(
                            PlayerTargetRelation::OpponentOfSourceController,
                        )?;
                    }
                    "source_controller" => {
                        builder.set_target_kind(TargetKind::Player)?;
                        builder.set_player_relation(PlayerTargetRelation::SourceController)?;
                    }
                    other => {
                        return Err(err(format!(
                            "flat damage.dealt does not support recipient `{other}`"
                        )));
                    }
                }
            }
            "source_has_keyword" => {
                let raw = value.as_str().ok_or_else(|| {
                    err("flat damage.dealt `source_has_keyword` requires string value")
                })?;
                let normalized = raw.trim().to_ascii_lowercase();
                if normalized.is_empty() {
                    return Err(err(
                        "flat damage.dealt `source_has_keyword` must not be empty",
                    ));
                }
                let kw = parse_keyword(&normalized)?;
                builder.source_predicate_used = true;
                push_unique_sorted(&mut builder.source_predicate.keywords_all, kw);
            }
            "source_is_creature" => {
                let flag = value.as_bool().ok_or_else(|| {
                    err("flat damage.dealt `source_is_creature` requires strict boolean value")
                })?;
                builder.source_predicate_used = true;
                if flag {
                    push_unique_sorted(&mut builder.source_predicate.types_all, CardType::Creature);
                } else {
                    push_unique_sorted(
                        &mut builder.source_predicate.types_none,
                        CardType::Creature,
                    );
                }
            }
            other => {
                return Err(err(format!(
                    "unsupported flat damage.dealt descriptor key `{other}`"
                )));
            }
        }
    }
    builder.finish()
}

/// Merge a `source_keywords` `contains_any` clause into `ObjectPredicate::keywords_all`.
/// Multi-element keyword disjunctions fail closed because `ObjectPredicate` only has
/// `keywords_all` and `keywords_none`.
fn merge_keywords_contains_any(
    predicate: &mut ObjectPredicate,
    names: &[String],
) -> LoweringResult<()> {
    if names.len() != 1 {
        return Err(err(
            "damage.dealt `source_keywords` `contains_any` with multiple keywords has no flat ObjectPredicate representation",
        ));
    }
    let kw: Keyword = parse_keyword(&names[0])?;
    push_unique_sorted(&mut predicate.keywords_all, kw);
    Ok(())
}

fn ensure_state_predicate(predicate: &mut ObjectPredicate) -> &mut ObjectStatePredicate {
    predicate
        .state_predicate
        .get_or_insert_with(ObjectStatePredicate::default)
}

/// Return the non-null condition JSON from an `AbilityIR::event_condition`.
fn condition_opt(ability: &AbilityIR) -> Option<&Value> {
    ability.event_condition.as_ref().filter(|v| !v.is_null())
}

/// Accumulator for merging flattened `damage.dealt` conjuncts into a single
/// closed [`DamageDealtFilter`].
#[derive(Default)]
struct FilterBuilder {
    combat_only: Option<bool>,
    source_relation: Option<DamageSourceRelation>,
    amount_min: Option<u32>,
    amount_exact: Option<u32>,
    saw_source_ref: bool,
    saw_source_logical_id: bool,
    exclude_source: bool,
    saw_source_logical_id_ne: bool,
    saw_source_attachment_logical_id: bool,
    saw_source_zone_battlefield: bool,
    saw_state_version_1: bool,
    saw_combat_damage_dealer_entered_this_turn: bool,
    source_power_above_base: Option<bool>,
    has_state_field: bool,
    source_predicate: ObjectPredicate,
    source_predicate_used: bool,
    // Recipient tracking
    target_kind: Option<TargetKind>,
    target_player_relation: Option<PlayerTargetRelation>,
    target_predicate: ObjectPredicate,
    target_predicate_used: bool,
    exclude_target_source: bool,
    recipient_any_of: Option<Vec<DamageRecipientFilter>>,
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum TargetKind {
    Player,
    Permanent,
    PlayerOrCreature,
    AnyTarget,
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum PlayerTargetRelation {
    OpponentOfSourceController,
    SourceController,
}

impl FilterBuilder {
    fn set_combat(&mut self, flag: bool) -> LoweringResult<()> {
        if self.combat_only.is_some() {
            return Err(err(
                "damage.dealt condition specifies duplicate `combat` clause",
            ));
        }
        self.combat_only = Some(flag);
        Ok(())
    }

    fn set_source_relation(&mut self, relation: DamageSourceRelation) -> LoweringResult<()> {
        match self.source_relation {
            None => {
                self.source_relation = Some(relation);
                Ok(())
            }
            Some(existing) if existing == relation => Ok(()),
            Some(_) => Err(err(
                "damage.dealt condition specifies conflicting source relation clauses",
            )),
        }
    }

    fn set_target_kind(&mut self, kind: TargetKind) -> LoweringResult<()> {
        match self.target_kind {
            None => {
                self.target_kind = Some(kind);
                Ok(())
            }
            Some(existing) if existing == kind => Ok(()),
            Some(_) => Err(err(
                "damage.dealt condition specifies conflicting `target_kind` clauses",
            )),
        }
    }

    fn set_source_owner(&mut self, rel: SeatRelation) -> LoweringResult<()> {
        match self.source_predicate.owner {
            None => {
                self.source_predicate_used = true;
                self.source_predicate.owner = Some(rel);
                Ok(())
            }
            Some(existing) if existing == rel => Ok(()),
            Some(_) => Err(err(
                "damage.dealt condition specifies conflicting `source_owner` clauses",
            )),
        }
    }

    fn set_target_controller(&mut self, rel: ControllerRelation) -> LoweringResult<()> {
        match self.target_predicate.controller {
            ControllerRelation::Any => {
                self.target_predicate_used = true;
                self.target_predicate.controller = rel;
                Ok(())
            }
            existing if existing == rel => Ok(()),
            _ => Err(err(
                "damage.dealt condition specifies conflicting `target_controller` clauses",
            )),
        }
    }

    fn set_player_relation(&mut self, rel: PlayerTargetRelation) -> LoweringResult<()> {
        match self.target_player_relation {
            None => {
                self.target_player_relation = Some(rel);
                Ok(())
            }
            Some(existing) if existing == rel => Ok(()),
            Some(_) => Err(err(
                "damage.dealt condition specifies conflicting `target` player relation clauses",
            )),
        }
    }

    fn apply_not(&mut self, inner: &Value) -> LoweringResult<()> {
        let atom = as_atom(inner)
            .ok_or_else(|| err("damage.dealt `not` clause must wrap a single field atom"))?;
        if atom.op != "contains_any" {
            return Err(err(format!(
                "damage.dealt `not` only supports `contains_any`, got `{}`",
                atom.op
            )));
        }
        let names = parse_nonempty_str_array(&atom)?;
        match atom.field {
            "source_subtypes" => {
                self.source_predicate_used = true;
                for name in names {
                    push_unique_sorted(&mut self.source_predicate.subtypes_none, name);
                }
                Ok(())
            }
            "source_types" => {
                self.source_predicate_used = true;
                for name in names {
                    let ty = parse_card_type(&name)?;
                    push_unique_sorted(&mut self.source_predicate.types_none, ty);
                }
                Ok(())
            }
            "source_supertypes" => {
                self.source_predicate_used = true;
                for name in names {
                    push_unique_sorted(&mut self.source_predicate.supertypes_none, name);
                }
                Ok(())
            }
            "target_subtypes" => {
                self.target_predicate_used = true;
                for name in names {
                    push_unique_sorted(&mut self.target_predicate.subtypes_none, name);
                }
                Ok(())
            }
            "target_types" => {
                self.target_predicate_used = true;
                for name in names {
                    let ty = parse_card_type(&name)?;
                    push_unique_sorted(&mut self.target_predicate.types_none, ty);
                }
                Ok(())
            }
            "target_supertypes" => {
                self.target_predicate_used = true;
                for name in names {
                    push_unique_sorted(&mut self.target_predicate.supertypes_none, name);
                }
                Ok(())
            }
            other => Err(err(format!(
                "damage.dealt `not` does not support field `{other}`"
            ))),
        }
    }

    fn apply_any(&mut self, items: &[Value]) -> LoweringResult<()> {
        if items.len() == 2 {
            let (a, b) = (&items[0], &items[1]);
            // D2: SourceOrAttached (e.g. Acquisition Octopus)
            if (is_self_branch(a) && is_attached_to_source_atom(b))
                || (is_attached_to_source_atom(a) && is_self_branch(b))
            {
                return self.set_source_relation(DamageSourceRelation::SourceOrAttached);
            }
            // CR 109.2 zone-dependent opponent source (Retaliator Griffin, Michiko Konda, Farsight Mask)
            if is_opponent_by_zone_disjunction(a, b) || is_opponent_by_zone_disjunction(b, a) {
                return self.set_source_relation(DamageSourceRelation::OpponentByZone);
            }
            // Self or another controlled matching source (Tyranid Harridan, Millicent)
            if let Some(other_pred) =
                try_lower_self_or_other_controlled(a, b).or_else(|| try_lower_self_or_other_controlled(b, a))
            {
                if self.source_predicate_used {
                    return Err(err(
                        "damage.dealt `SourceOrControlledOther` cannot combine with top-level source predicates",
                    ));
                }
                self.set_source_relation(DamageSourceRelation::SourceOrControlledOther)?;
                self.source_predicate = other_pred;
                self.source_predicate_used = true;
                return Ok(());
            }
            // D3: PlayerOrCreature
            if (is_target_player_atom(a) && is_target_creature_branch(b))
                || (is_target_creature_branch(a) && is_target_player_atom(b))
            {
                return self.set_target_kind(TargetKind::PlayerOrCreature);
            }
        }
        // Source-characteristic disjunction -> ObjectPredicate::any_of (e.g. Aya of Alexandria)
        if (2..=MAX_ANY_OF_BRANCHES).contains(&items.len()) {
            let mut branches = Vec::with_capacity(items.len());
            let mut all_source_char = true;
            for item in items {
                match try_lower_source_any_of_branch(item)? {
                    Some(branch) => branches.push(branch),
                    None => {
                        all_source_char = false;
                        break;
                    }
                }
            }
            if all_source_char {
                if !self.source_predicate.any_of.is_empty() {
                    return Err(err(
                        "damage.dealt cannot combine multiple source `any` disjunctions",
                    ));
                }
                self.source_predicate_used = true;
                self.source_predicate.any_of = branches;
                return Ok(());
            }
        }
        // Recipient disjunction -> DamageRecipientFilter::AnyOf
        // (e.g. player OR battle on Archpriest of Shadows / Beamtown Beatstick /
        // Bilbo, Unexpected Adventurer / Deeproot Wayfinder; player OR planeswalker
        // on Psychic Frog).
        if (2..=MAX_ANY_OF_BRANCHES).contains(&items.len()) {
            let mut branches = Vec::with_capacity(items.len());
            let mut all_recipient = true;
            for item in items {
                match try_lower_recipient_any_of_branch(item)? {
                    Some(branch) => branches.push(branch),
                    None => {
                        all_recipient = false;
                        break;
                    }
                }
            }
            if all_recipient {
                if self.recipient_any_of.is_some() {
                    return Err(err(
                        "damage.dealt cannot combine multiple recipient `any` disjunctions",
                    ));
                }
                self.recipient_any_of = Some(branches);
                return Ok(());
            }
        }
        Err(err(
            "damage.dealt `any` disjunction does not match SourceOrAttached, PlayerOrCreature, flat source characteristics, or DamageRecipientFilter::AnyOf",
        ))
    }

    fn apply_leaf(&mut self, leaf: &Value) -> LoweringResult<()> {
        let map = leaf
            .as_object()
            .ok_or_else(|| err("damage.dealt condition leaf must be a JSON object"))?;
        if map.len() == 1 {
            if let Some(inner) = map.get("not") {
                return self.apply_not(inner);
            }
            if let Some(any_val) = map.get("any") {
                let items = any_val
                    .as_array()
                    .ok_or_else(|| err("damage.dealt `any` node must be a JSON array"))?;
                return self.apply_any(items);
            }
        }
        let atom = as_atom(leaf)
            .ok_or_else(|| err("damage.dealt condition leaf is not a supported field atom"))?;
        self.apply_atom(map, &atom)
    }

    fn apply_atom(&mut self, _map: &Map<String, Value>, atom: &Atom<'_>) -> LoweringResult<()> {
        match atom.field {
            "combat" | "is_combat" => self.set_combat(parse_bool_clause(atom)?),
            "amount" => {
                // CR 120.8: zero damage never triggers; `amount > 0` / `amount >= 1` is
                // guaranteed by `DamageDealtFilter::matches`.
                let Some(val) = atom.value.filter(|v| !v.is_boolean()).and_then(Value::as_i64) else {
                    return Err(err(
                        "damage.dealt `amount` clause requires a strict integer value",
                    ));
                };
                match (atom.op, val) {
                    ("gt", 0) | ("gte", 1) => Ok(()),
                    ("gte", n) if n >= 2 => {
                        let min = u32::try_from(n).map_err(|_| {
                            err("damage.dealt `amount >= N` value exceeds u32")
                        })?;
                        if self.amount_min.is_some() || self.amount_exact.is_some() {
                            return Err(err(
                                "damage.dealt specifies duplicate or conflicting `amount` clauses",
                            ));
                        }
                        self.amount_min = Some(min);
                        Ok(())
                    }
                    ("eq", n) if n >= 1 => {
                        let exact = u32::try_from(n).map_err(|_| {
                            err("damage.dealt `amount == N` value exceeds u32")
                        })?;
                        if self.amount_min.is_some() || self.amount_exact.is_some() {
                            return Err(err(
                                "damage.dealt specifies duplicate or conflicting `amount` clauses",
                            ));
                        }
                        self.amount_exact = Some(exact);
                        Ok(())
                    }
                    _ => Err(err(
                        "damage.dealt only supports `amount > 0`, `amount >= N`, or `amount == N` (N >= 1)",
                    )),
                }
            }
            "source_controller" => {
                if atom.op == "eq"
                    && atom.value.and_then(Value::as_str) == Some("$source.controller")
                {
                    self.set_source_relation(DamageSourceRelation::ControlledBySourceController)
                } else {
                    Err(err(
                        "unsupported `source_controller` clause in damage.dealt",
                    ))
                }
            }
            "source_attachment_target_ref" => {
                if atom.op == "eq" && atom.value.and_then(Value::as_str) == Some("$context.source")
                {
                    self.set_source_relation(DamageSourceRelation::AttachedToSource)
                } else {
                    Err(err(
                        "unsupported `source_attachment_target_ref` clause in damage.dealt",
                    ))
                }
            }
            "source_attachment_target_logical_id" => {
                if atom.op == "eq"
                    && atom.value.and_then(Value::as_str)
                        == Some("$context.source_logical_object_id")
                {
                    if self.saw_source_attachment_logical_id {
                        return Err(err(
                            "duplicate `source_attachment_target_logical_id` clause in damage.dealt",
                        ));
                    }
                    self.saw_source_attachment_logical_id = true;
                    self.set_source_relation(DamageSourceRelation::AttachedToSource)
                } else {
                    Err(err(
                        "unsupported `source_attachment_target_logical_id` clause in damage.dealt",
                    ))
                }
            }
            "source" | "card" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("$source.ref")) => {
                    if self.saw_source_ref || self.exclude_source {
                        return Err(err(
                            "duplicate or conflicting `source` ref clause in damage.dealt",
                        ));
                    }
                    self.saw_source_ref = true;
                    self.set_source_relation(DamageSourceRelation::Source)
                }
                ("ne", Some("$source.ref")) => {
                    if self.saw_source_ref || self.exclude_source {
                        return Err(err(
                            "duplicate or conflicting `source != $source.ref` clause in damage.dealt",
                        ));
                    }
                    self.exclude_source = true;
                    Ok(())
                }
                _ => Err(err("unsupported `source` clause in damage.dealt")),
            },
            "source_owner" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("$controller") | Some("$source.controller")) => {
                    self.set_source_owner(SeatRelation::ContextController)
                }
                ("ne", Some("$controller") | Some("$source.controller")) => {
                    self.set_source_owner(SeatRelation::Opponent)
                }
                _ => Err(err("unsupported `source_owner` clause in damage.dealt")),
            },
            "source_logical_object_id" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("$source.logical_object_id")) => {
                    if self.saw_source_logical_id || self.saw_source_logical_id_ne {
                        return Err(err(
                            "duplicate or conflicting `source_logical_object_id` clause in damage.dealt",
                        ));
                    }
                    self.saw_source_logical_id = true;
                    self.set_source_relation(DamageSourceRelation::Source)
                }
                ("ne", Some("$source.logical_object_id")) => {
                    if self.saw_source_logical_id || self.saw_source_logical_id_ne {
                        return Err(err(
                            "duplicate or conflicting `source_logical_object_id` clause in damage.dealt",
                        ));
                    }
                    self.saw_source_logical_id_ne = true;
                    Ok(())
                }
                _ => Err(err(
                    "unsupported `source_logical_object_id` clause in damage.dealt",
                )),
            },
            "source_zone" => {
                if atom.op == "eq" && atom.value.and_then(Value::as_str) == Some("battlefield") {
                    self.saw_source_zone_battlefield = true;
                    Ok(())
                } else {
                    Err(err(
                        "damage.dealt `source_zone` only supports `eq \"battlefield\"`",
                    ))
                }
            }
            "source_types" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.source_predicate_used = true;
                merge_types_contains_any(&mut self.source_predicate, &names)
            }
            "source_subtypes" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.source_predicate_used = true;
                merge_subtypes_contains_any(&mut self.source_predicate, &names)
            }
            "source_supertypes" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.source_predicate_used = true;
                merge_supertypes_contains_any(&mut self.source_predicate, &names)
            }
            "source_colors" => {
                if atom.op == "eq"
                    && atom
                        .value
                        .and_then(Value::as_array)
                        .is_some_and(Vec::is_empty)
                {
                    self.source_predicate_used = true;
                    self.source_predicate.colorless = Some(true);
                    Ok(())
                } else {
                    Err(err(
                        "damage.dealt `source_colors` only supports `eq []` (colorless)",
                    ))
                }
            }
            "source_keywords" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.source_predicate_used = true;
                merge_keywords_contains_any(&mut self.source_predicate, &names)
            }
            "source_is_creature_token" => {
                let flag = parse_bool_clause(atom)?;
                if !flag {
                    return Err(err(
                        "damage.dealt `source_is_creature_token: false` is not representable in flat ObjectPredicate",
                    ));
                }
                self.source_predicate_used = true;
                self.source_predicate.token = Some(true);
                push_unique_sorted(&mut self.source_predicate.types_all, CardType::Creature);
                Ok(())
            }
            "source_is_commander" => {
                let flag = parse_bool_clause(atom)?;
                self.source_predicate_used = true;
                self.source_predicate.commander = Some(flag);
                Ok(())
            }
            "source_had_any_counter" => {
                let flag = parse_bool_clause(atom)?;
                self.source_predicate_used = true;
                self.has_state_field = true;
                ensure_state_predicate(&mut self.source_predicate).has_any_counter = Some(flag);
                Ok(())
            }
            "source_had_plus_one_counter" => {
                let flag = parse_bool_clause(atom)?;
                if !flag {
                    return Err(err(
                        "damage.dealt `source_had_plus_one_counter: false` should use counter_absence explicitly",
                    ));
                }
                self.source_predicate_used = true;
                self.has_state_field = true;
                ensure_state_predicate(&mut self.source_predicate).counter_minimum =
                    Some(CounterMinimumFilter {
                        counter_name: "+1/+1".to_owned(),
                        minimum: 1,
                    });
                Ok(())
            }
            "source_permanent_state_version" => {
                if atom.op == "eq" && atom.value.and_then(Value::as_i64) == Some(1) {
                    self.saw_state_version_1 = true;
                    Ok(())
                } else {
                    Err(err(
                        "damage.dealt `source_permanent_state_version` only supports `eq 1`",
                    ))
                }
            }
            "source_permanent_state_modified" => {
                let flag = parse_bool_clause(atom)?;
                self.source_predicate_used = true;
                self.has_state_field = true;
                ensure_state_predicate(&mut self.source_predicate).modified = Some(flag);
                Ok(())
            }
            "source_permanent_state_enchanted" => {
                let flag = parse_bool_clause(atom)?;
                self.source_predicate_used = true;
                self.has_state_field = true;
                ensure_state_predicate(&mut self.source_predicate).enchanted = Some(flag);
                Ok(())
            }
            "source_power_above_base" => {
                let flag = parse_bool_clause(atom)?;
                if self.source_power_above_base.is_some() {
                    return Err(err(
                        "duplicate `source_power_above_base` clause in damage.dealt",
                    ));
                }
                self.source_power_above_base = Some(flag);
                Ok(())
            }
            "combat_damage_dealer_entered_this_turn" => {
                let flag = parse_bool_clause(atom)?;
                if self.saw_combat_damage_dealer_entered_this_turn {
                    return Err(err(
                        "duplicate `combat_damage_dealer_entered_this_turn` clause in damage.dealt",
                    ));
                }
                self.saw_combat_damage_dealer_entered_this_turn = true;
                self.source_predicate_used = true;
                self.has_state_field = true;
                ensure_state_predicate(&mut self.source_predicate).entered_this_turn = Some(flag);
                Ok(())
            }
            "target_kind" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("player")) => self.set_target_kind(TargetKind::Player),
                ("eq", Some("permanent")) => self.set_target_kind(TargetKind::Permanent),
                ("in", _) => {
                    let kinds = parse_nonempty_str_array(atom)?;
                    if kinds == ["permanent", "player"] {
                        self.set_target_kind(TargetKind::AnyTarget)
                    } else {
                        Err(err("unsupported `target_kind` `in` set in damage.dealt"))
                    }
                }
                _ => Err(err("unsupported `target_kind` clause in damage.dealt")),
            },
            "target_is_opponent" => {
                if parse_bool_clause(atom)? {
                    self.set_player_relation(PlayerTargetRelation::OpponentOfSourceController)
                } else {
                    Err(err(
                        "damage.dealt `target_is_opponent: false` is not supported",
                    ))
                }
            }
            "target" | "player" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("ne", Some("$source.controller")) => {
                    self.set_player_relation(PlayerTargetRelation::OpponentOfSourceController)
                }
                ("eq", Some("$source.controller")) => {
                    self.set_player_relation(PlayerTargetRelation::SourceController)
                }
                ("ne", Some("$context.source") | Some("$source.ref")) => {
                    self.exclude_target_source = true;
                    Ok(())
                }
                _ => Err(err("unsupported `target` clause in damage.dealt")),
            },
            "target_controller" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("$source.controller")) => {
                    self.set_target_controller(ControllerRelation::ContextController)
                }
                ("ne", Some("$source.controller")) => {
                    self.set_target_controller(ControllerRelation::Opponent)
                }
                _ => Err(err(
                    "unsupported `target_controller` clause in damage.dealt",
                )),
            },
            "target_types" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.target_predicate_used = true;
                merge_types_contains_any(&mut self.target_predicate, &names)
            }
            "target_subtypes" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.target_predicate_used = true;
                merge_subtypes_contains_any(&mut self.target_predicate, &names)
            }
            "target_supertypes" if atom.op == "contains_any" => {
                let names = parse_nonempty_str_array(atom)?;
                self.target_predicate_used = true;
                merge_supertypes_contains_any(&mut self.target_predicate, &names)
            }
            other => Err(err(format!(
                "unsupported condition field `{other}` in damage.dealt"
            ))),
        }
    }

    fn finish(mut self) -> LoweringResult<DamageDealtFilter> {
        if self.saw_state_version_1 && !self.has_state_field {
            return Err(err(
                "damage.dealt `source_permanent_state_version` requires a state predicate field",
            ));
        }
        if self.saw_combat_damage_dealer_entered_this_turn && self.combat_only != Some(true) {
            return Err(err(
                "damage.dealt `combat_damage_dealer_entered_this_turn` requires `combat == true`",
            ));
        }

        let source_predicate = if self.source_predicate_used || self.saw_source_zone_battlefield {
            if self.source_predicate.zones.is_empty() {
                self.source_predicate.zones.push(Zone::Battlefield);
            }
            Some(self.source_predicate)
        } else {
            None
        };

        let recipient = if let Some(filters) = self.recipient_any_of {
            if self.target_kind.is_some()
                || self.target_player_relation.is_some()
                || self.target_predicate_used
                || self.exclude_target_source
            {
                return Err(err(
                    "damage.dealt recipient `any` disjunction cannot combine with top-level target clauses",
                ));
            }
            DamageRecipientFilter::AnyOf { filters }
        } else {
            if self.exclude_target_source {
                if self.target_kind != Some(TargetKind::Permanent) {
                    return Err(err(
                        "damage.dealt `target != $context.source` requires `target_kind == \"permanent\"`",
                    ));
                }
                self.target_predicate.exclude_source = true;
                self.target_predicate_used = true;
            }
            match (
                self.target_kind,
                self.target_player_relation,
                self.target_predicate_used,
            ) {
                (None, None, false) => DamageRecipientFilter::Any,
                (Some(TargetKind::Player), None, false) => DamageRecipientFilter::Player,
                (
                    Some(TargetKind::Player),
                    Some(PlayerTargetRelation::OpponentOfSourceController),
                    false,
                ) => DamageRecipientFilter::OpponentOfSourceController,
                (Some(TargetKind::Player), Some(PlayerTargetRelation::SourceController), false) => {
                    DamageRecipientFilter::SourceController
                }
                (Some(TargetKind::AnyTarget), None, false) => DamageRecipientFilter::Any,
                (Some(TargetKind::PlayerOrCreature), None, false) => {
                    DamageRecipientFilter::PlayerOrCreature
                }
                (Some(TargetKind::Permanent), None, true) => {
                    if self.target_predicate.zones.is_empty() {
                        self.target_predicate.zones.push(Zone::Battlefield);
                    }
                    DamageRecipientFilter::Permanent {
                        predicate: self.target_predicate,
                    }
                }
                (Some(TargetKind::Permanent), None, false) => {
                    self.target_predicate.zones.push(Zone::Battlefield);
                    DamageRecipientFilter::Permanent {
                        predicate: self.target_predicate,
                    }
                }
                (None, Some(_), _) => {
                    return Err(err(
                        "damage.dealt `target` player relation requires `target_kind == \"player\"`",
                    ));
                }
                (_, _, true) => {
                    return Err(err(
                        "damage.dealt `target_types`/`target_subtypes` requires `target_kind == \"permanent\"`",
                    ));
                }
                _ => {
                    return Err(err(
                        "damage.dealt combines incompatible `target_kind` and `target` relation clauses",
                    ));
                }
            }
        };

        let mut source_relation = self.source_relation.unwrap_or(DamageSourceRelation::Any);
        if self.exclude_source || self.saw_source_logical_id_ne {
            if source_relation == DamageSourceRelation::ControlledBySourceController {
                source_relation = DamageSourceRelation::OtherControlledBySourceController;
            } else {
                return Err(err(
                    "damage.dealt `source != $source.ref` requires `source_controller == $source.controller`",
                ));
            }
        }
        let filter = DamageDealtFilter {
            combat_only: self.combat_only,
            source_relation,
            source_predicate,
            recipient,
            amount_min: self.amount_min,
            amount_exact: self.amount_exact,
            source_power_above_base: self.source_power_above_base,
        };
        filter
            .validate()
            .map_err(|e| err(format!("invalid DamageDealtFilter: {}", e.detail)))?;
        Ok(filter)
    }
}

/// Lower a `damage.dealt` `event_condition` JSON value directly into a validated
/// [`DamageDealtFilter`], recursively flattening nested `{"all": [...]}` conjuncts.
pub(crate) fn lower_damage_dealt_condition(condition: &Value) -> LoweringResult<DamageDealtFilter> {
    if let Some(map) = condition.as_object() {
        if is_flat_damage_descriptor(map) {
            return lower_flat_damage_descriptor(map);
        }
    }
    let leaves = flatten_all_conjuncts(condition)?;
    if leaves.is_empty() {
        return Err(err("damage.dealt condition must not be empty"));
    }
    let mut builder = FilterBuilder::default();
    for leaf in leaves {
        builder.apply_leaf(leaf)?;
    }
    builder.finish()
}

/// Lower a schema-v6 `damage.received` triggered ability on `battlefield` whose
/// condition maps faithfully to the closed [`DamageDealtFilter`] recipient/source
/// descriptors (e.g. *Angelheart Vial*, *Death Pits of Rath*, *Rite of Passage*,
/// *Kazarov, Sengir Pureblood*, *Wrathful Raptors*, *Wrathful Red Dragon*).
///
/// Returns `Ok(None)` when the ability is not a v6 `damage.received` trigger on
/// `battlefield`. An attachment relation to `$context.card` binds the damaged
/// creature, with a committed attachment receipt distinct from the dealer.
pub(crate) fn lower_damage_received_filter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<DamageDealtFilter>> {
    if ctx.schema_version < 6
        || ability.event != "damage.received"
        || ability.active_zone != "battlefield"
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if is_soulbond_damage_observer(ability) {
        return Ok(Some(DamageDealtFilter { recipient: DamageRecipientFilter::SourceOrSoulbondPartner,
            ..DamageDealtFilter::default() }));
    }
    if let Some(filter) = lower_attached_creature_damage_received(ability, condition)? {
        return Ok(Some(filter));
    }
    lower_damage_dealt_condition(condition).map(Some)
}

pub(crate) fn is_soulbond_damage_observer(ability: &AbilityIR) -> bool {
    use serde_json::json;
    ability.event == "damage.received" && ability.active_zone == "battlefield"
        && ability.trigger_limit.is_none() && ability.modes.is_empty() && ability.handlers.is_empty()
        && ["pairing.soulbond","trigger.event.normalized_received_damage","quantity_expression.scalar_effect_amount",
            "damage.source.stack_current_or_lki","target.revalidate_resolution"].into_iter().all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref() == Some(&json!({"all":[
            {"field":"target_kind","op":"eq","value":"permanent"},{"any":[
                {"field":"target_logical_object_id","op":"eq","value":"$source.logical_object_id"},
                {"field":"target_logical_object_id","op":"eq","value":"$source.soulbond_partner_logical_object_id"}
            ]}
        ]}))
        && ability.effects == [json!({"op":"damage","source":"$source","target":"$target.0",
            "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1}
        })]
        && ability.target_schema.as_ref() == Some(&json!({"categories":["player"],
            "count":1,"player_relation":"opponent","zones":["player"]}))
}

pub(crate) fn is_exact_attached_creature_damage_received(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<bool> {
    Ok(lower_damage_received_filter(ctx, ability)? == Some(DamageDealtFilter {
        recipient: DamageRecipientFilter::SourceAttachedCreature,
        ..DamageDealtFilter::default()
    }))
}

fn lower_attached_creature_damage_received(
    ability: &AbilityIR,
    condition: &Value,
) -> LoweringResult<Option<DamageDealtFilter>> {
    use serde_json::json;
    let terms = flatten_all_conjuncts(condition)?;
    let relation = json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"});
    if !terms.iter().any(|term| json_exact_eq(term, &relation)) {
        return Ok(None);
    }
    let expected = [
        relation,
        json!({"field":"target_kind","op":"eq","value":"permanent"}),
        json!({"field":"target_types","op":"contains_any","value":["creature"]}),
    ];
    if terms.len() != expected.len()
        || !expected.iter().all(|item| terms.iter().any(|term| json_exact_eq(term, item)))
        || !ability.has_capability("attachment.reference.current_or_lki")
        || !ability.has_capability("trigger.event.normalized_received_damage")
    {
        return Err(err("unsupported attached creature recipient condition in damage.received"));
    }
    Ok(Some(DamageDealtFilter {
        recipient: DamageRecipientFilter::SourceAttachedCreature,
        ..DamageDealtFilter::default()
    }))
}

/// Lower a schema-v6, non-batch `damage.dealt` or `damage.dealt.self` triggered
/// ability on `battlefield` into a closed [`DamageDealtFilter`].
///
/// Returns `Ok(None)` when the ability is not a v6 `damage.dealt` /
/// `damage.dealt.self` trigger on `battlefield` or carries
/// `one_or_more_event_batch` coverage.
pub(crate) fn lower_damage_dealt_filter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<DamageDealtFilter>> {
    if ctx.schema_version < 6
        || !matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self")
        || ability.active_zone != "battlefield"
        || is_one_or_more_batch(ability)
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    lower_damage_dealt_condition(condition).map(Some)
}

/// Same as [`lower_damage_dealt_filter`], except it also accepts abilities tagged
/// with `one_or_more_event_batch` or `cr-603-2c-one-or-more-batch` and returns
/// `(filter, is_batch)`.
pub(crate) fn lower_damage_dealt_filter_allowing_batch(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(DamageDealtFilter, bool)>> {
    if ctx.schema_version < 6
        || !matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self")
        || ability.active_zone != "battlefield"
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let is_batch = is_one_or_more_batch(ability);
    lower_damage_dealt_condition(condition).map(|filter| Some((filter, is_batch)))
}

/// Core pure helper for lowering specialized `damage.dealt.*` event aliases whose
/// semantics are faithfully representable by the closed [`DamageDealtFilter`] +
/// batch flag without card-name dispatch.
///
/// Returns `Ok(None)` when `schema_version < 6`, `active_zone != "battlefield"`,
/// or `event` is not a supported closed alias (including events whose semantics
/// require state not present in `DamageDealtFilter`, such as `was_monarch`,
/// blocking-creature status, base power 0, or graveyard active zone).
pub(crate) fn lower_self_combat_return(
    version: u16, ability: &crate::lowering::input::AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
    if ability.event != "combat_damage_dealt" { return Ok(None); }
    if !is_self_combat_return(version, ability) {
        return Err(err("self combat return requires its exact source damage event and return effect"));
    }
    let event = TriggerEvent::DamageDealtFiltered {
        filter: DamageDealtFilter { combat_only: Some(true), source_relation: DamageSourceRelation::Source,
            ..DamageDealtFilter::default() },
        batch: true, limit: None, intervening: None,
    };
    if !event.is_closed() { return Err(err("self combat return could not seal its damage event")); }
    Ok(Some(AbilityKind::Triggered { event }))
}

pub(crate) fn is_self_combat_return(version: u16, ability: &crate::lowering::input::AbilityIR) -> bool {
    version >= 6 && ability.event == "combat_damage_dealt" && ability.active_zone == "battlefield"
        && ability.trust_level == "trusted" && !ability.requires_arbiter
        && ability.has_capability("trigger.combat_damage.return_self_to_owners_hand")
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.destination.is_none() && ability.modes.is_empty()
        && ability.event_condition.is_none() && ability.trigger_limit.is_none() && ability.handlers.is_empty()
        && ability.effects == [serde_json::json!({
            "op":"leyline_phantom_combat_damage_return_to_hand", "player":"$controller", "version":1,
        })]
}

pub(crate) fn lower_specialized_damage_event_parts(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    condition: Option<&Value>,
) -> LoweringResult<Option<(DamageDealtFilter, bool)>> {
    if schema_version < 6 || active_zone != "battlefield" {
        return Ok(None);
    }
    let Some(condition) = condition.filter(|v| !v.is_null()) else {
        return Ok(None);
    };

    let ensure_combat_true = |filter: &mut DamageDealtFilter, ev: &str| -> LoweringResult<()> {
        match filter.combat_only {
            None | Some(true) => {
                filter.combat_only = Some(true);
                Ok(())
            }
            Some(false) => Err(err(format!(
                "specialized combat event `{ev}` conflicts with noncombat condition"
            ))),
        }
    };

    let ensure_opponent_recipient =
        |filter: &mut DamageDealtFilter, ev: &str| -> LoweringResult<()> {
            match filter.recipient {
                DamageRecipientFilter::Any
                | DamageRecipientFilter::Player
                | DamageRecipientFilter::OpponentOfSourceController => {
                    filter.recipient = DamageRecipientFilter::OpponentOfSourceController;
                    Ok(())
                }
                _ => Err(err(format!(
                    "specialized opponent event `{ev}` conflicts with recipient condition"
                ))),
            }
        };

    fn ensure_source_predicate(filter: &mut DamageDealtFilter) -> &mut ObjectPredicate {
        let pred = filter
            .source_predicate
            .get_or_insert_with(ObjectPredicate::default);
        if pred.zones.is_empty() {
            pred.zones.push(Zone::Battlefield);
        }
        pred
    }

    let mut filter = match event {
        "damage.dealt.controlled_subtype_combat_player" => {
            let mut filter = lower_damage_dealt_condition(condition)?;
            ensure_combat_true(&mut filter, event)?;
            filter
        }
        "damage.dealt.controlled_subtype_combat_opponents" => {
            let mut filter = lower_damage_dealt_condition(condition)?;
            ensure_combat_true(&mut filter, event)?;
            ensure_opponent_recipient(&mut filter, event)?;
            filter
        }
        "damage.dealt.controlled_subtype_opponents" => {
            let mut filter = lower_damage_dealt_condition(condition)?;
            ensure_opponent_recipient(&mut filter, event)?;
            filter
        }
        "damage.dealt.controlled_trample_combat_player" => {
            let mut filter = lower_damage_dealt_condition(condition)?;
            ensure_combat_true(&mut filter, event)?;
            let pred = ensure_source_predicate(&mut filter);
            push_unique_sorted(&mut pred.types_all, CardType::Creature);
            push_unique_sorted(&mut pred.keywords_all, Keyword::Trample);
            filter
        }
        "damage.dealt.controlled_power_seven_combat_player" => {
            let mut filter = lower_damage_dealt_condition(condition)?;
            ensure_combat_true(&mut filter, event)?;
            let pred = ensure_source_predicate(&mut filter);
            push_unique_sorted(&mut pred.types_all, CardType::Creature);
            match pred.power {
                None => pred.power = Some(PowerBound::AtLeast(7)),
                Some(PowerBound::AtLeast(7)) => {}
                Some(_) => {
                    return Err(err(
                        "damage.dealt.controlled_power_seven_combat_player conflicts with existing source power bound",
                    ));
                }
            }
            filter
        }
        _ => return Ok(None),
    };

    if filter.source_relation == DamageSourceRelation::Any {
        filter.source_relation = DamageSourceRelation::ControlledBySourceController;
    } else if filter.source_relation != DamageSourceRelation::ControlledBySourceController {
        return Err(err(format!(
            "specialized controlled event `{event}` conflicts with source relation condition"
        )));
    }
    filter
        .validate()
        .map_err(|e| err(format!("invalid DamageDealtFilter: {}", e.detail)))?;
    Ok(Some((filter, true)))
}

/// Lower a schema-v6 specialized `damage.dealt.*` triggered ability on
/// `battlefield` into `(DamageDealtFilter, batch = true)`.
pub(crate) fn lower_specialized_damage_event(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(DamageDealtFilter, bool)>> {
    lower_specialized_damage_event_parts(
        ctx.schema_version,
        &ability.event,
        &ability.active_zone,
        condition_opt(ability),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn d1_reconnaissance_mission_and_face_breaker() {
        let recon = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&recon).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: None,
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );

        let face_breaker = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&face_breaker).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn d1_nested_all_rakish_heir_and_black_widow() {
        let rakish_heir = json!({
            "all": [
                {"all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_subtypes", "op": "contains_any", "value": ["vampire"]}
                ]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&rakish_heir).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["vampire".to_owned()],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );

        let black_widow = json!({
            "all": [
                {"all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "source_keywords", "op": "contains_any", "value": ["deathtouch"]}
                ]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&black_widow).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Deathtouch],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn d1_thopter_spy_network_merges_two_source_types() {
        let spy = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        let filter = lower_damage_dealt_condition(&spy).unwrap();
        let pred = filter.source_predicate.expect("source_predicate");
        assert_eq!(pred.zones, vec![Zone::Battlefield]);
        assert!(pred.types_all.contains(&CardType::Artifact));
        assert!(pred.types_all.contains(&CardType::Creature));
        assert_eq!(pred.types_all.len(), 2);
    }

    #[test]
    fn d1_state_predicate_variants() {
        let ray_fillet = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_had_any_counter", "op": "eq", "value": true}
            ]
        });
        let filter = lower_damage_dealt_condition(&ray_fillet).unwrap();
        assert_eq!(
            filter
                .source_predicate
                .unwrap()
                .state_predicate
                .unwrap()
                .has_any_counter,
            Some(true)
        );

        let spdr = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "source_permanent_state_version", "op": "eq", "value": 1},
                {"field": "source_permanent_state_modified", "op": "eq", "value": true},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]}
            ]
        });
        let filter = lower_damage_dealt_condition(&spdr).unwrap();
        assert_eq!(
            filter
                .source_predicate
                .unwrap()
                .state_predicate
                .unwrap()
                .modified,
            Some(true)
        );

        let blackguard = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_had_plus_one_counter", "op": "eq", "value": true}
            ]
        });
        let filter = lower_damage_dealt_condition(&blackguard).unwrap();
        assert_eq!(
            filter
                .source_predicate
                .unwrap()
                .state_predicate
                .unwrap()
                .counter_minimum,
            Some(CounterMinimumFilter {
                counter_name: "+1/+1".to_owned(),
                minimum: 1,
            })
        );
    }

    #[test]
    fn d2_attached_and_source_or_attached() {
        let cloak = json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.source"
        });
        assert_eq!(
            lower_damage_dealt_condition(&cloak).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::AttachedToSource,
                source_predicate: None,
                recipient: DamageRecipientFilter::Any,
                            ..DamageDealtFilter::default()
            }
        );

        let jitte = json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&jitte).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::AttachedToSource,
                source_predicate: None,
                recipient: DamageRecipientFilter::Any,
                            ..DamageDealtFilter::default()
            }
        );

        let curiosity = json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "ne", "value": "$source.controller"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&curiosity).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::AttachedToSource,
                source_predicate: None,
                recipient: DamageRecipientFilter::OpponentOfSourceController,
                            ..DamageDealtFilter::default()
            }
        );

        let octopus = json!({
            "all": [
                {"any": [
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"}
                ]},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&octopus).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::SourceOrAttached,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn d3_d4_self_permanent_and_source_controller() {
        let amarant = json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "ne", "value": "$source.controller"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&amarant).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::Source,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::OpponentOfSourceController,
                            ..DamageDealtFilter::default()
            }
        );

        let daredevil = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "eq", "value": "$source.controller"},
                {"field": "amount", "op": "gt", "value": 0}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&daredevil).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::Any,
                source_predicate: None,
                recipient: DamageRecipientFilter::SourceController,
                            ..DamageDealtFilter::default()
            }
        );

        let player_or_creature = json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "permanent"},
                        {"field": "target_types", "op": "contains_any", "value": ["creature"]}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&player_or_creature).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::Source,
                source_predicate: None,
                recipient: DamageRecipientFilter::PlayerOrCreature,
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn fail_closed_on_unsupported_shapes_and_strict_types() {
        // Non-boolean combat value rejected
        let bad_combat = json!({"field": "combat", "op": "eq", "value": 1});
        assert!(lower_damage_dealt_condition(&bad_combat).is_err());

        // Conflicting source relations rejected
        let conflict = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"}
            ]
        });
        assert!(lower_damage_dealt_condition(&conflict).is_err());

        // Non-zero amount threshold rejected
        let bad_amount = json!({"field": "amount", "op": "gt", "value": 3});
        assert!(lower_damage_dealt_condition(&bad_amount).is_err());

        // Unknown field rejected
        let unknown = json!({"field": "goaded_creature_hit_opponent", "op": "eq", "value": true});
        assert!(lower_damage_dealt_condition(&unknown).is_err());

        // player_or_battle lowers faithfully via DamageRecipientFilter::AnyOf
        let battle = json!({
            "any": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"all": [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["battle"]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&battle).unwrap().recipient,
            DamageRecipientFilter::AnyOf {
                filters: vec![
                    DamageRecipientFilter::Player,
                    DamageRecipientFilter::Permanent {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Battle],
                            ..ObjectPredicate::default()
                        },
                    },
                ],
            }
        );

        // Bare state version without a state predicate field rejected
        let bare_ver = json!({"field": "source_permanent_state_version", "op": "eq", "value": 1});
        assert!(lower_damage_dealt_condition(&bare_ver).is_err());

        // Bare target relation without target_kind == player rejected
        let bare_target = json!({"field": "target", "op": "ne", "value": "$source.controller"});
        assert!(lower_damage_dealt_condition(&bare_target).is_err());

        // Psychic Frog: PlayerOrPlaneswalker lowers faithfully via DamageRecipientFilter::AnyOf
        let psychic_frog = json!({
            "all": [
                {"field": "source", "op": "eq", "value": "$source.ref"},
                {"field": "combat", "op": "truthy", "value": true},
                {"any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "permanent"},
                        {"field": "target_types", "op": "contains_any", "value": ["planeswalker"]}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&psychic_frog).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::Source,
                source_predicate: None,
                recipient: DamageRecipientFilter::AnyOf {
                    filters: vec![
                        DamageRecipientFilter::Player,
                        DamageRecipientFilter::Permanent {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Planeswalker],
                                ..ObjectPredicate::default()
                            },
                        },
                    ],
                },
                            ..DamageDealtFilter::default()
            }
        );

        // Binding Agony / Blazing Sunsteel: $context.card on damage.received is NOT AttachedToSource
        let binding_agony = json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]}
            ]
        });
        assert!(lower_damage_dealt_condition(&binding_agony).is_err());
        let mut receiver = AbilityIR {
            event: "damage.received".into(),
            active_zone: "battlefield".into(),
            event_condition: Some(binding_agony.clone()),
            capability_dependencies: vec![
                "attachment.reference.current_or_lki".into(),
                "trigger.event.normalized_received_damage".into(),
            ],
            ..AbilityIR::default()
        };
        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        assert_eq!(lower_damage_received_filter(&ctx, &receiver).unwrap(),
            Some(DamageDealtFilter {
                recipient: DamageRecipientFilter::SourceAttachedCreature,
                ..DamageDealtFilter::default()
            }));
        receiver.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(["artifact"]);
        assert!(lower_damage_received_filter(&ctx, &receiver).is_err());
        receiver.event_condition = Some(binding_agony);
        receiver.capability_dependencies.clear();
        assert!(lower_damage_received_filter(&ctx, &receiver).is_err());

        // Multi-element supertypes contains_any has no supertypes_any field
        let multi_super = json!({
            "field": "source_supertypes",
            "op": "contains_any",
            "value": ["legendary", "snow"]
        });
        assert!(lower_damage_dealt_condition(&multi_super).is_err());

        // Tyranid Harridan: (self) OR (other controlled Tyranid) lowered in Wave 7;
        // combining SourceOrControlledOther with a top-level source predicate still fails closed.
        let harridan = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"all": [
                    {"field": "amount", "op": "gt", "value": 0},
                    {"any": [
                        {"all": [
                            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "eq", "value": "$source.ref"}
                        ]},
                        {"all": [
                            {"field": "source_logical_object_id", "op": "ne", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "ne", "value": "$source.ref"},
                            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                            {"field": "source_subtypes", "op": "contains_any", "value": ["tyranid"]}
                        ]}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&harridan).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::SourceOrControlledOther,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["tyranid".to_owned()],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                ..DamageDealtFilter::default()
            }
        );
        let harridan_with_top_level_source = json!({
            "all": [
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"all": [
                    {"field": "amount", "op": "gt", "value": 0},
                    {"any": [
                        {"all": [
                            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "eq", "value": "$source.ref"}
                        ]},
                        {"all": [
                            {"field": "source_logical_object_id", "op": "ne", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "ne", "value": "$source.ref"},
                            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                            {"field": "source_subtypes", "op": "contains_any", "value": ["tyranid"]}
                        ]}
                    ]}
                ]}
            ]
        });
        assert!(lower_damage_dealt_condition(&harridan_with_top_level_source).is_err());

        // Conflicting target_controller rejected
        let conflict_ctrl = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_controller", "op": "ne", "value": "$source.controller"}
            ]
        });
        assert!(lower_damage_dealt_condition(&conflict_ctrl).is_err());

        // Flat descriptor rejects unknown keys and non-strict types
        let bad_flat = json!({"combat_only": true, "unknown_key": true});
        assert!(lower_damage_dealt_condition(&bad_flat).is_err());
        let bad_flat_type = json!({"combat_only": 1});
        assert!(lower_damage_dealt_condition(&bad_flat_type).is_err());

        // Conflicting recipient AnyOf + top-level target_kind rejected
        let conflict_any = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "permanent"},
                        {"field": "target_types", "op": "contains_any", "value": ["battle"]}
                    ]}
                ]}
            ]
        });
        assert!(lower_damage_dealt_condition(&conflict_any).is_err());
    }

    #[test]
    fn wave7l_recipient_any_of_and_venomous_fangs() {
        // Archpriest of Shadows / Beamtown Beatstick / Bilbo / Deeproot Wayfinder
        let beamtown = json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                {"field": "combat", "op": "truthy", "value": true},
                {"any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "permanent"},
                        {"field": "target_types", "op": "contains_any", "value": ["battle"]}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&beamtown).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::AttachedToSource,
                source_predicate: None,
                recipient: DamageRecipientFilter::AnyOf {
                    filters: vec![
                        DamageRecipientFilter::Player,
                        DamageRecipientFilter::Permanent {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Battle],
                                ..ObjectPredicate::default()
                            },
                        },
                    ],
                },
                            ..DamageDealtFilter::default()
            }
        );

        // Venomous Fangs: attached creature deals damage to another creature
        let fangs = json!({
            "all": [
                {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                {"field": "source_attachment_target_logical_id", "op": "eq", "value": "$context.source_logical_object_id"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                {"field": "amount", "op": "gt", "value": 0},
                {"field": "target", "op": "ne", "value": "$context.source"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&fangs).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::AttachedToSource,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Permanent {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                },
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn wave7_supertypes_colorless_aliases_and_any_of() {
        // Vraska Joins Up: source_supertypes ["legendary"]
        let vraska = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "source_supertypes", "op": "contains_any", "value": ["legendary"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&vraska).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    supertypes_all: vec!["legendary".to_owned()],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );

        // Glitch Interpreter: source_colors eq []
        let glitch = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "source_colors", "op": "eq", "value": []}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&glitch)
                .unwrap()
                .source_predicate
                .unwrap()
                .colorless,
            Some(true)
        );

        // Descendants' Fury: amount gte 1
        let fury = json!({
            "all": [
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "amount", "op": "gte", "value": 1}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&fury).unwrap().combat_only,
            Some(true)
        );

        // Sierra, Nuka's Biggest Fan: is_combat alias
        let sierra = json!({
            "all": [
                {"field": "is_combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "source_controller", "op": "eq", "value": "$source.controller"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&sierra).unwrap().combat_only,
            Some(true)
        );

        // Wistful Puppeteer: player ne $source.controller alias
        let puppeteer = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "player", "op": "ne", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&puppeteer).unwrap().recipient,
            DamageRecipientFilter::OpponentOfSourceController
        );

        // Park Heights Maverick: card eq $source.ref alias
        let maverick = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&maverick)
                .unwrap()
                .source_relation,
            DamageSourceRelation::Source
        );

        // Archivist of Gondor: source_is_commander + source_owner eq $controller
        let archivist = json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "source_is_commander", "op": "eq", "value": true},
                {"field": "source_owner", "op": "eq", "value": "$controller"}
            ]
        });
        let arch_pred = lower_damage_dealt_condition(&archivist)
            .unwrap()
            .source_predicate
            .unwrap();
        assert_eq!(arch_pred.commander, Some(true));
        assert_eq!(arch_pred.owner, Some(SeatRelation::ContextController));

        // Aya of Alexandria: historic (legendary OR artifact OR saga) -> ObjectPredicate::any_of
        let aya = json!({
            "all": [
                {"all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"any": [
                        {"field": "source_supertypes", "op": "contains_any", "value": ["legendary"]},
                        {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                        {"field": "source_subtypes", "op": "contains_any", "value": ["saga"]}
                    ]}
                ]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        let aya_filter = lower_damage_dealt_condition(&aya).unwrap();
        let aya_pred = aya_filter.source_predicate.unwrap();
        assert_eq!(aya_pred.types_all, vec![CardType::Creature]);
        assert_eq!(aya_pred.any_of.len(), 3);
        assert_eq!(
            aya_pred.any_of[0].supertypes_all,
            vec!["legendary".to_owned()]
        );
        assert_eq!(aya_pred.any_of[1].types_all, vec![CardType::Artifact]);
        assert_eq!(aya_pred.any_of[2].subtypes_all, vec!["saga".to_owned()]);

        // The Master, Mesmerist: flat descriptor
        let mesmerist = json!({
            "combat_only": true,
            "recipient": "opponent",
            "source_has_keyword": "Skulk",
            "source_is_creature": true
        });
        assert_eq!(
            lower_damage_dealt_condition(&mesmerist).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::Any,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Skulk],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::OpponentOfSourceController,
                            ..DamageDealtFilter::default()
            }
        );
    }

    #[test]
    fn wave7_damage_received_recipient_filters() {
        // Rite of Passage: creature you control is dealt damage
        let rite = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_controller", "op": "eq", "value": "$source.controller"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&rite).unwrap(),
            DamageDealtFilter {
                combat_only: None,
                source_relation: DamageSourceRelation::Any,
                source_predicate: None,
                recipient: DamageRecipientFilter::Permanent {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
                            ..DamageDealtFilter::default()
            }
        );

        // Kazarov, Sengir Pureblood: creature an opponent controls is dealt damage
        let kazarov = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_controller", "op": "ne", "value": "$source.controller"}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&kazarov).unwrap().recipient,
            DamageRecipientFilter::Permanent {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }
        );

        // Wrathful Raptors: Dinosaur you control is dealt damage
        let raptors = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_subtypes", "op": "contains_any", "value": ["dinosaur"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&raptors).unwrap().recipient,
            DamageRecipientFilter::Permanent {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_all: vec!["dinosaur".to_owned()],
                    ..ObjectPredicate::default()
                },
            }
        );

        // Death Pits of Rath / Repercussion: any creature is dealt damage
        let repercussion = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["creature"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&repercussion)
                .unwrap()
                .recipient,
            DamageRecipientFilter::Permanent {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }
        );
    }

    #[test]
    fn wave7r_samut_entered_this_turn_and_fail_closed_neighbors() {
        // Samut, Vizier of Naktamun: controlled creature combat damage to player,
        // if that creature entered this turn.
        let samut = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&samut).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    state_predicate: Some(ObjectStatePredicate {
                        entered_this_turn: Some(true),
                        ..ObjectStatePredicate::default()
                    }),
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                            ..DamageDealtFilter::default()
            }
        );

        // Adjacent reject: missing combat == true
        let samut_no_combat = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": true}
            ]
        });
        assert!(lower_damage_dealt_condition(&samut_no_combat).is_err());

        // Adjacent reject: combat == false
        let samut_noncombat = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "eq", "value": false},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": true}
            ]
        });
        assert!(lower_damage_dealt_condition(&samut_noncombat).is_err());

        // Adjacent reject: non-boolean value
        let samut_bad_type = json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": 1}
            ]
        });
        assert!(lower_damage_dealt_condition(&samut_bad_type).is_err());

        // Adjacent reject: duplicate clause
        let samut_dup = json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": true},
                {"field": "combat_damage_dealer_entered_this_turn", "op": "eq", "value": true}
            ]
        });
        assert!(lower_damage_dealt_condition(&samut_dup).is_err());

        // Ghyrson Starn (exact amount == 1 + source != $source.ref + target_kind in [...])
        // and Dragonborn Champion (amount >= 5) were promoted in Wave 7:
        let ghyrson = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source", "op": "ne", "value": "$source.ref"},
                {"field": "amount", "op": "eq", "value": 1},
                {"field": "target_kind", "op": "in", "value": ["permanent", "player"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&ghyrson).unwrap(),
            DamageDealtFilter {
                source_relation: DamageSourceRelation::OtherControlledBySourceController,
                recipient: DamageRecipientFilter::Any,
                amount_exact: Some(1),
                ..DamageDealtFilter::default()
            }
        );

        // Dragonborn Champion (amount >= 5)
        let dragonborn = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "amount", "op": "gte", "value": 5}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&dragonborn).unwrap(),
            DamageDealtFilter {
                source_relation: DamageSourceRelation::ControlledBySourceController,
                recipient: DamageRecipientFilter::Player,
                amount_min: Some(5),
                ..DamageDealtFilter::default()
            }
        );

        // Audited shapes with no closed DamageDealtFilter representation stay Err:

        // Phyrexian Obliterator / Screaming Nemesis (target == $source.ref)
        let obliterator = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target", "op": "eq", "value": "$source.ref"},
                {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"}
            ]
        });
        assert!(lower_damage_dealt_condition(&obliterator).is_err());

        // Donna Noble (soulbond partner disjunction)
        let donna = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"any": [
                    {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "target_logical_object_id", "op": "eq", "value": "$source.soulbond_partner_logical_object_id"}
                ]}
            ]
        });
        assert!(lower_damage_dealt_condition(&donna).is_err());

        // The Beast, Deathless Prince (target == $context.source_owner)
        let beast = json!({
            "all": [
                {"field": "combat", "op": "eq", "value": true},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target", "op": "eq", "value": "$context.source_owner"}
            ]
        });
        assert!(lower_damage_dealt_condition(&beast).is_err());

        // Verify CR 603.2c batch coverage constant matches corpus tag
        assert_eq!(COVERAGE_CR_603_2C_BATCH, "cr-603-2c-one-or-more-batch");
    }

    #[test]
    fn slot16_target_is_opponent_and_specialized_damage_events() {
        // Parapet Thrasher condition shape: target_is_opponent eq true
        let dragon_opp = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_subtypes", "op": "contains_any", "value": ["dragon"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "target_is_opponent", "op": "eq", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&dragon_opp).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["dragon".to_owned()],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::OpponentOfSourceController,
                            ..DamageDealtFilter::default()
            }
        );

        // target_is_opponent false / non-bool fail closed
        assert!(
            lower_damage_dealt_condition(&json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "target_is_opponent", "op": "eq", "value": false}
                ]
            }))
            .is_err()
        );
        assert!(
            lower_damage_dealt_condition(&json!({
                "field": "target_is_opponent",
                "op": "eq",
                "value": 1
            }))
            .is_err()
        );

        // Feline Sovereign / Broodcaller Scourge: controlled_subtype_combat_player
        let cat_cond = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_subtypes", "op": "contains_any", "value": ["cat"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        let (cat_filter, cat_batch) = lower_specialized_damage_event_parts(
            6,
            "damage.dealt.controlled_subtype_combat_player",
            "battlefield",
            Some(&cat_cond),
        )
        .unwrap()
        .expect("cat event should lower");
        assert!(cat_batch);
        assert_eq!(cat_filter.combat_only, Some(true));
        assert_eq!(
            cat_filter.source_relation,
            DamageSourceRelation::ControlledBySourceController
        );
        assert_eq!(cat_filter.recipient, DamageRecipientFilter::Player);
        assert_eq!(
            cat_filter.source_predicate.unwrap().subtypes_all,
            vec!["cat".to_owned()]
        );

        // Hordewing Skaab: controlled_subtype_combat_opponents
        let zombie_cond = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_subtypes", "op": "contains_any", "value": ["zombie"]},
                {"field": "combat", "op": "eq", "value": true}
            ]
        });
        let (zombie_filter, zombie_batch) = lower_specialized_damage_event_parts(
            6,
            "damage.dealt.controlled_subtype_combat_opponents",
            "battlefield",
            Some(&zombie_cond),
        )
        .unwrap()
        .expect("zombie event should lower");
        assert!(zombie_batch);
        assert_eq!(zombie_filter.combat_only, Some(true));
        assert_eq!(
            zombie_filter.recipient,
            DamageRecipientFilter::OpponentOfSourceController
        );

        // Malcolm, Keen-Eyed Navigator: controlled_subtype_opponents (non-combat allowed)
        let pirate_cond = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_subtypes", "op": "contains_any", "value": ["pirate"]}
            ]
        });
        let (pirate_filter, pirate_batch) = lower_specialized_damage_event_parts(
            6,
            "damage.dealt.controlled_subtype_opponents",
            "battlefield",
            Some(&pirate_cond),
        )
        .unwrap()
        .expect("pirate event should lower");
        assert!(pirate_batch);
        assert_eq!(pirate_filter.combat_only, None);
        assert_eq!(
            pirate_filter.recipient,
            DamageRecipientFilter::OpponentOfSourceController
        );

        // Quartzwood Crasher: controlled_trample_combat_player
        let ctrl_combat_player = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true}
            ]
        });
        let (trample_filter, trample_batch) = lower_specialized_damage_event_parts(
            6,
            "damage.dealt.controlled_trample_combat_player",
            "battlefield",
            Some(&ctrl_combat_player),
        )
        .unwrap()
        .expect("trample event should lower");
        assert!(trample_batch);
        let trample_pred = trample_filter.source_predicate.unwrap();
        assert_eq!(trample_pred.types_all, vec![CardType::Creature]);
        assert_eq!(trample_pred.keywords_all, vec![Keyword::Trample]);

        // Tifa, Martial Artist: controlled_power_seven_combat_player
        let (power7_filter, power7_batch) = lower_specialized_damage_event_parts(
            6,
            "damage.dealt.controlled_power_seven_combat_player",
            "battlefield",
            Some(&ctrl_combat_player),
        )
        .unwrap()
        .expect("power 7 event should lower");
        assert!(power7_batch);
        let power7_pred = power7_filter.source_predicate.unwrap();
        assert_eq!(power7_pred.types_all, vec![CardType::Creature]);
        assert_eq!(power7_pred.power, Some(PowerBound::AtLeast(7)));

        // Fail closed on conflicting noncombat condition, schema < 6, non-battlefield, missing condition
        assert!(
            lower_specialized_damage_event_parts(
                6,
                "damage.dealt.controlled_subtype_combat_player",
                "battlefield",
                Some(&json!({"field": "combat", "op": "eq", "value": false}))
            )
            .is_err()
        );
        assert!(
            lower_specialized_damage_event_parts(
                5,
                "damage.dealt.controlled_subtype_combat_player",
                "battlefield",
                Some(&cat_cond)
            )
            .unwrap()
            .is_none()
        );
        assert!(
            lower_specialized_damage_event_parts(
                6,
                "damage.dealt.controlled_subtype_combat_player",
                "graveyard",
                Some(&cat_cond)
            )
            .unwrap()
            .is_none()
        );
        assert!(
            lower_specialized_damage_event_parts(
                6,
                "damage.dealt.controlled_subtype_combat_player",
                "battlefield",
                None
            )
            .unwrap()
            .is_none()
        );

        // Unrepresentable slot 16 events stay None (fail closed)
        for ev in [
            "damage.dealt.controlled_base_power_zero_combat_player",
            "damage.dealt.monarch_creature_batch",
            "damage.combat.dealt",
            "combat_damage.player",
            "combat.damage.player",
            "combat_damage_dealt",
        ] {
            assert!(
                lower_specialized_damage_event_parts(6, ev, "battlefield", Some(&ctrl_combat_player))
                    .unwrap()
                    .is_none(),
                "expected {ev} to stay None"
            );
        }
    }

    #[test]
    fn wave7_dragonborn_ghyrson_harridan_griffin_kutzil() {
        // Dragonborn Champion: amount >= 5
        let dragonborn = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "amount", "op": "gte", "value": 5}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&dragonborn).unwrap(),
            DamageDealtFilter {
                source_relation: DamageSourceRelation::ControlledBySourceController,
                recipient: DamageRecipientFilter::Player,
                amount_min: Some(5),
                ..DamageDealtFilter::default()
            }
        );

        // Ghyrson Starn, Kelermorph: other controlled source, amount == 1, permanent or player
        let ghyrson = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source", "op": "ne", "value": "$source.ref"},
                {"field": "amount", "op": "eq", "value": 1},
                {"field": "target_kind", "op": "in", "value": ["permanent", "player"]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&ghyrson).unwrap(),
            DamageDealtFilter {
                source_relation: DamageSourceRelation::OtherControlledBySourceController,
                recipient: DamageRecipientFilter::Any,
                amount_exact: Some(1),
                ..DamageDealtFilter::default()
            }
        );

        // Tyranid Harridan: self or another Tyranid you control deals combat damage to a player
        let harridan = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"all": [
                    {"field": "amount", "op": "gt", "value": 0},
                    {"any": [
                        {"all": [
                            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "eq", "value": "$source.ref"}
                        ]},
                        {"all": [
                            {"field": "source_logical_object_id", "op": "ne", "value": "$source.logical_object_id"},
                            {"field": "source", "op": "ne", "value": "$source.ref"},
                            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                            {"field": "source_subtypes", "op": "contains_any", "value": ["tyranid"]}
                        ]}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&harridan).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::SourceOrControlledOther,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["tyranid".to_owned()],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                ..DamageDealtFilter::default()
            }
        );

        // Retaliator Griffin / Michiko Konda: zone-dependent opponent source
        let griffin = json!({
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "target", "op": "eq", "value": "$source.controller"},
                {"any": [
                    {"all": [
                        {"field": "source_zone", "op": "in", "value": ["battlefield", "stack"]},
                        {"field": "source_controller", "op": "truthy", "value": true},
                        {"field": "source_controller", "op": "ne", "value": "$source.controller"}
                    ]},
                    {"all": [
                        {"field": "source_zone", "op": "in", "value": ["graveyard", "exile", "command", "hand", "library"]},
                        {"field": "source_owner", "op": "truthy", "value": true},
                        {"field": "source_owner", "op": "ne", "value": "$source.controller"}
                    ]}
                ]}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&griffin).unwrap(),
            DamageDealtFilter {
                source_relation: DamageSourceRelation::OpponentByZone,
                recipient: DamageRecipientFilter::SourceController,
                ..DamageDealtFilter::default()
            }
        );

        // Kutzil / Ms. Marvel: source_power_above_base
        let kutzil = json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "source_zone", "op": "eq", "value": "battlefield"},
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": true},
                {"field": "source_power_above_base", "op": "eq", "value": true}
            ]
        });
        assert_eq!(
            lower_damage_dealt_condition(&kutzil).unwrap(),
            DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                source_power_above_base: Some(true),
                ..DamageDealtFilter::default()
            }
        );

        // Fail closed on invalid amount / conflicting amount
        assert!(lower_damage_dealt_condition(&json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "amount", "op": "eq", "value": 0}
            ]
        })).is_err());
        assert!(lower_damage_dealt_condition(&json!({
            "all": [
                {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                {"field": "amount", "op": "gte", "value": 5},
                {"field": "amount", "op": "eq", "value": 5}
            ]
        })).is_err());
        assert!(lower_damage_dealt_condition(&json!({
            "all": [
                {"field": "source", "op": "ne", "value": "$source.ref"},
                {"field": "target_kind", "op": "eq", "value": "player"}
            ]
        })).is_err());
    }
}


#[cfg(test)]
#[test]
fn soulbond_damage_filter_requires_the_exact_bound_pair_disjunction() {
    let mut ability = AbilityIR {
        event: "damage.received".into(), active_zone: "battlefield".into(),
        event_condition: Some(serde_json::json!({"all":[{"field":"target_kind","op":"eq","value":"permanent"},{"any":[{"field":"target_logical_object_id","op":"eq","value":"$source.logical_object_id"},{"field":"target_logical_object_id","op":"eq","value":"$source.soulbond_partner_logical_object_id"}]}]})),
        target_schema: Some(serde_json::json!({"categories":["player"],"count":1,"player_relation":"opponent","zones":["player"]})),
        effects: vec![serde_json::json!({"amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,"kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},"op":"damage","source":"$source","target":"$target.0"})],
        capability_dependencies: ["damage.amount.positive","damage.result.player_life","damage.source.stack_current_or_lki","pairing.soulbond","quantity_expression.scalar_effect_amount","target.revalidate_resolution","trigger.effect.fixed_event","trigger.event.normalized_damage","trigger.event.normalized_received_damage","trigger.placement.apnap"].map(str::to_owned).to_vec(),
        ..Default::default()
    };
    assert!(is_soulbond_damage_observer(&ability));
    ability.event_condition.as_mut().unwrap()["all"][1]["any"][1]["value"] = serde_json::json!("$source.attached_object");
    assert!(!is_soulbond_damage_observer(&ability));
}
