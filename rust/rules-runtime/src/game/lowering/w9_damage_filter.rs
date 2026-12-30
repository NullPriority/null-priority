//! Wave 9 closed lowering helpers for `artifacts::damage_filter::DamageDealtFilter`
//! (`#14 damage.dealt` — D1–D4).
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
//!         super::w9_damage_filter::lower_damage_dealt_filter(ctx, ability)?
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

use crate::game::artifacts::damage_filter::{
    DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
};
use crate::game::artifacts::object_predicate::{
    CounterMinimumFilter, ObjectPredicate, ObjectStatePredicate,
};
use crate::game::artifacts::{CardType, Keyword};
use crate::game::state::Zone;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;
use super::predicates::{parse_card_type, parse_keyword};

/// Coverage tag emitted on `OneOrMore` batched combat damage triggers
/// (e.g., *Professional Face-Breaker*, *Thopter Spy Network*, *Loki, the Deceiver*).
pub const COVERAGE_ONE_OR_MORE_BATCH: &str = "one_or_more_event_batch";

/// Hard guard against pathological nesting in `{"all": [...]}` envelopes.
const MAX_ALL_FLATTEN_DEPTH: usize = 8;

/// Strict helper for constructing a native lowering failure.
fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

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
pub fn flatten_all_conjuncts<'a>(condition: &'a Value) -> LoweringResult<Vec<&'a Value>> {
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
    let items = atom
        .value
        .and_then(Value::as_array)
        .ok_or_else(|| err(format!("damage.dealt `{}` requires string array value", atom.field)))?;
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
            .ok_or_else(|| err(format!("damage.dealt `{}` array entries must be strings", atom.field)))?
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
                | ("source_logical_object_id", Some("$source.logical_object_id"))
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
            && atom
                .value
                .is_some_and(|v| json_exact_eq(v, &Value::Array(vec![Value::String("creature".to_owned())])))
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
    saw_source_ref: bool,
    saw_source_logical_id: bool,
    saw_source_zone_battlefield: bool,
    saw_state_version_1: bool,
    has_state_field: bool,
    source_predicate: ObjectPredicate,
    source_predicate_used: bool,
    // Recipient tracking
    target_kind: Option<TargetKind>,
    target_player_relation: Option<PlayerTargetRelation>,
    target_predicate: ObjectPredicate,
    target_predicate_used: bool,
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum TargetKind {
    Player,
    Permanent,
    PlayerOrCreature,
}

#[derive(Clone, Copy, Eq, PartialEq)]
enum PlayerTargetRelation {
    OpponentOfSourceController,
    SourceController,
}

impl FilterBuilder {
    fn set_combat(&mut self, flag: bool) -> LoweringResult<()> {
        if self.combat_only.is_some() {
            return Err(err("damage.dealt condition specifies duplicate `combat` clause"));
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
            other => Err(err(format!(
                "damage.dealt `not` does not support field `{other}`"
            ))),
        }
    }

    fn apply_any(&mut self, items: &[Value]) -> LoweringResult<()> {
        if items.len() != 2 {
            return Err(err(
                "damage.dealt `any` disjunction must have exactly 2 branches",
            ));
        }
        let (a, b) = (&items[0], &items[1]);
        // D2: SourceOrAttached (e.g. Acquisition Octopus)
        if (is_self_branch(a) && is_attached_to_source_atom(b))
            || (is_attached_to_source_atom(a) && is_self_branch(b))
        {
            return self.set_source_relation(DamageSourceRelation::SourceOrAttached);
        }
        // D3: PlayerOrCreature
        if (is_target_player_atom(a) && is_target_creature_branch(b))
            || (is_target_creature_branch(a) && is_target_player_atom(b))
        {
            return self.set_target_kind(TargetKind::PlayerOrCreature);
        }
        Err(err(
            "damage.dealt `any` disjunction does not match SourceOrAttached or PlayerOrCreature",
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
            "combat" => self.set_combat(parse_bool_clause(atom)?),
            "amount" => {
                // CR 120.8: zero damage never triggers; `amount > 0` is guaranteed by
                // `DamageDealtFilter::matches`. Any other threshold fails closed.
                if atom.op == "gt" && atom.value.is_some_and(|v| v.as_i64() == Some(0)) {
                    Ok(())
                } else {
                    Err(err("damage.dealt only supports redundant `amount > 0` clause"))
                }
            }
            "source_controller" => {
                if atom.op == "eq" && atom.value.and_then(Value::as_str) == Some("$source.controller")
                {
                    self.set_source_relation(DamageSourceRelation::ControlledBySourceController)
                } else {
                    Err(err("unsupported `source_controller` clause in damage.dealt"))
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
            "source" => {
                if atom.op == "eq" && atom.value.and_then(Value::as_str) == Some("$source.ref") {
                    if self.saw_source_ref {
                        return Err(err("duplicate `source == $source.ref` clause in damage.dealt"));
                    }
                    self.saw_source_ref = true;
                    self.set_source_relation(DamageSourceRelation::Source)
                } else {
                    Err(err("unsupported `source` clause in damage.dealt"))
                }
            }
            "source_logical_object_id" => {
                if atom.op == "eq"
                    && atom.value.and_then(Value::as_str) == Some("$source.logical_object_id")
                {
                    if self.saw_source_logical_id {
                        return Err(err(
                            "duplicate `source_logical_object_id` clause in damage.dealt",
                        ));
                    }
                    self.saw_source_logical_id = true;
                    self.set_source_relation(DamageSourceRelation::Source)
                } else {
                    Err(err(
                        "unsupported `source_logical_object_id` clause in damage.dealt",
                    ))
                }
            }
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
            "target_kind" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("eq", Some("player")) => self.set_target_kind(TargetKind::Player),
                ("eq", Some("permanent")) => self.set_target_kind(TargetKind::Permanent),
                _ => Err(err("unsupported `target_kind` clause in damage.dealt")),
            },
            "target" => match (atom.op, atom.value.and_then(Value::as_str)) {
                ("ne", Some("$source.controller")) => {
                    self.set_player_relation(PlayerTargetRelation::OpponentOfSourceController)
                }
                ("eq", Some("$source.controller")) => {
                    self.set_player_relation(PlayerTargetRelation::SourceController)
                }
                _ => Err(err("unsupported `target` clause in damage.dealt")),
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

        let source_predicate = if self.source_predicate_used || self.saw_source_zone_battlefield {
            if self.source_predicate.zones.is_empty() {
                self.source_predicate.zones.push(Zone::Battlefield);
            }
            Some(self.source_predicate)
        } else {
            None
        };

        let recipient = match (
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
        };

        let filter = DamageDealtFilter {
            combat_only: self.combat_only,
            source_relation: self.source_relation.unwrap_or(DamageSourceRelation::Any),
            source_predicate,
            recipient,
        };
        filter
            .validate()
            .map_err(|e| err(format!("invalid DamageDealtFilter: {}", e.detail)))?;
        Ok(filter)
    }
}

/// Lower a `damage.dealt` `event_condition` JSON value directly into a validated
/// [`DamageDealtFilter`], recursively flattening nested `{"all": [...]}` conjuncts.
pub fn lower_damage_dealt_condition(condition: &Value) -> LoweringResult<DamageDealtFilter> {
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

/// Lower a schema-v6, non-batch `damage.dealt` triggered ability on `battlefield`
/// into a closed [`DamageDealtFilter`].
///
/// Returns `Ok(None)` when the ability is not a v6 `damage.dealt` trigger on
/// `battlefield` or carries `one_or_more_event_batch` coverage.
pub fn lower_damage_dealt_filter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<DamageDealtFilter>> {
    if ctx.schema_version < 6
        || ability.event != "damage.dealt"
        || ability.active_zone != "battlefield"
        || ability.has_coverage(COVERAGE_ONE_OR_MORE_BATCH)
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    lower_damage_dealt_condition(condition).map(Some)
}

/// Same as [`lower_damage_dealt_filter`], except it also accepts abilities tagged
/// with `one_or_more_event_batch` and returns `(filter, is_batch)`.
pub fn lower_damage_dealt_filter_allowing_batch(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(DamageDealtFilter, bool)>> {
    if ctx.schema_version < 6
        || ability.event != "damage.dealt"
        || ability.active_zone != "battlefield"
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let is_batch = ability.has_coverage(COVERAGE_ONE_OR_MORE_BATCH);
    lower_damage_dealt_condition(condition).map(|filter| Some((filter, is_batch)))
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
            filter.source_predicate.unwrap().state_predicate.unwrap().has_any_counter,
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
            filter.source_predicate.unwrap().state_predicate.unwrap().modified,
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
            filter.source_predicate.unwrap().state_predicate.unwrap().counter_minimum,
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

        // player_or_battle has no DamageRecipientFilter variant
        let battle = json!({
            "any": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"all": [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["battle"]}
                ]}
            ]
        });
        assert!(lower_damage_dealt_condition(&battle).is_err());

        // Bare state version without a state predicate field rejected
        let bare_ver = json!({"field": "source_permanent_state_version", "op": "eq", "value": 1});
        assert!(lower_damage_dealt_condition(&bare_ver).is_err());

        // Bare target relation without target_kind == player rejected
        let bare_target = json!({"field": "target", "op": "ne", "value": "$source.controller"});
        assert!(lower_damage_dealt_condition(&bare_target).is_err());
    }
}
