//! Wave 9 closed lowering helpers for removal, bounce, exile, sacrifice, edict,
//! tuck, and filtered public-zone set moves.
//!
//! NOTE: `np_project_v6_wave5/results.jsonl` and `corpus_enriched_jsonl` were not
//! present on disk in this worktree checkout (`gemini-runtime-1230`), so shapes
//! below are derived directly from the repository's existing Rust runtime
//! (`artifacts::instruction::Operation`, `effects::zone_results`,
//! `lowering::instructions`, `lowering::move_ops`) and Python IR definitions
//! (`quorune/public_zone_moves.py`, `quorune/effect_runtime/zones_and_attachments.py`).
//!
//! Covers all 12 requested opcodes with the exact `lowering::instructions::Handler`
//! signature so every helper drops directly into `OPCODE_TABLE`:
//! - `destroy` -> `Operation::Destroy` (sv < 3 creature) / `Operation::DestructionBatch`
//! - `destroy_all` -> `Operation::DestructionBatch` (battlefield predicate)
//! - `exile` -> `Operation::Exile` (`$target.0`) / `Operation::ExileTargets` (`$targets`)
//! - `exile_all` -> `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { destination: Zone::Exile, .. } }` / `Operation::ExileTargets`
//! - `return_to_hand` -> `Operation::ReturnSourceToHand` / `Operation::ReturnToHand`
//! - `return_all` -> `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { destination: Zone::Hand, .. } }`
//! - `bounce` -> `Operation::ReturnSourceToHand` / `Operation::ReturnToHand`
//! - `sacrifice` -> `Operation::SacrificeSource` (source-only); fails closed otherwise
//! - `sacrifice_all` -> fails closed (no native mass-sacrifice `Operation` variant)
//! - `edict` -> fails closed (no native player-choice-sacrifice `Operation` variant)
//! - `move_public_zone_set` -> `Operation::MovePublicZoneSet` (preset or `Filtered` for `Battlefield | Graveyard` -> `Hand | Exile`)
//! - `tuck` -> `Operation::MoveToOwnerLibrary` (`top`, `bottom`, `2..=4`) / `Operation::ShuffleTargetIntoOwnerLibrary` (`shuffle`)
//!
//! Every unrepresented field, flag, destination, or sub-shape fails closed with
//! an explicit gap message describing the missing native `Operation` or runtime
//! contract.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{
    Operation, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection, RecipientRef,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
use crate::game::artifacts::{CardType, TokenDefinition};
use crate::game::state::{LibraryPosition, Zone};

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::predicates::{lower_mana_value_filter, lower_object_predicate, lower_object_predicate_ext};
use super::targets::is_permanent_target_list;

const CAP_COUNTER_ABSENCE: &str = "state_query.permanent.counter_absence";
const CAP_MANA_VALUE_FILTER: &str = "state_query.permanent.mana_value_filter";
const CAP_DESTROY_FIXED_SET: &str = "permanent.destroy.fixed_set";
const CAP_EXILE_EFFECT: &str = "permanent.exile.effect";
const CAP_ACTIVATED_SACRIFICE_SOURCE: &str = "activation.source_zone_change.fixed";

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_allowed_keys(map: &Map<String, Value>, allowed: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("unsupported field `{key}` in `{op}`")));
        }
    }
    Ok(())
}

fn require_exact_keys(map: &Map<String, Value>, required: &[&str], op: &str) -> LoweringResult<()> {
    require_allowed_keys(map, required, op)?;
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn req_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

fn is_spell_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == "resolve" && a.active_zone == "stack")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == event && a.active_zone == zone)
}

fn has_sacrifice_source_cost(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .and_then(|a| a.cost_schema.as_ref())
        .and_then(Value::as_object)
        .and_then(|c| c.get("sacrifice_source"))
        .and_then(Value::as_bool)
        == Some(true)
}

fn parse_regeneration(map: &Map<String, Value>, op: &str) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err(format!(
            "`{op}` requires `regeneration_prohibited` to be `true` when present"
        ))),
    }
}

fn parse_controller_relation(raw: &str, op: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "controller" | "self" => Ok(ControllerRelation::ContextController),
        "opponent" | "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!(
            "`{op}` does not support controller_relation `{other}`"
        ))),
    }
}

fn parse_public_zone_origin(raw: &str, op: &str) -> LoweringResult<Zone> {
    match raw {
        "battlefield" => Ok(Zone::Battlefield),
        "graveyard" => Ok(Zone::Graveyard),
        other => Err(err(format!(
            "`{op}` origin `{other}` is not supported by PublicZoneSelection::Filtered (only battlefield, graveyard)"
        ))),
    }
}

fn parse_public_zone_destination(raw: &str, op: &str) -> LoweringResult<Zone> {
    match raw {
        "hand" => Ok(Zone::Hand),
        "exile" => Ok(Zone::Exile),
        "command" => Err(err(format!(
            "`{op}` destination `command` is validated in artifacts but rejected at runtime in effects::zone_results"
        ))),
        other => Err(err(format!(
            "`{op}` destination `{other}` is not supported by PublicZoneSelection::Filtered (only hand, exile)"
        ))),
    }
}

fn parse_relation_axis(raw: &str, op: &str) -> LoweringResult<PublicZoneRelationAxis> {
    match raw {
        "controller" => Ok(PublicZoneRelationAxis::Controller),
        "owner" => Ok(PublicZoneRelationAxis::Owner),
        other => Err(err(format!(
            "`{op}` does not support relation_axis `{other}`"
        ))),
    }
}

fn parse_seat_scope(
    raw: &str,
    target_seat: Option<&Value>,
    targets: &[TargetRequirement],
    op: &str,
) -> LoweringResult<PublicZoneSeatScope> {
    match raw {
        "any" => {
            if target_seat.is_some_and(|v| !v.is_null()) {
                return Err(err(format!(
                    "`{op}` seat_relation `any` requires null `target_seat`"
                )));
            }
            Ok(PublicZoneSeatScope::Any)
        }
        "actor" | "controller" | "self" => {
            if target_seat.is_some_and(|v| !v.is_null()) {
                return Err(err(format!(
                    "`{op}` seat_relation `{raw}` requires null `target_seat`"
                )));
            }
            Ok(PublicZoneSeatScope::Actor)
        }
        "opponents" | "opponent" => {
            if target_seat.is_some_and(|v| !v.is_null()) {
                return Err(err(format!(
                    "`{op}` seat_relation `{raw}` requires null `target_seat`"
                )));
            }
            Ok(PublicZoneSeatScope::Opponents)
        }
        "target_player" => {
            let binding = target_seat.and_then(Value::as_str).ok_or_else(|| {
                err(format!(
                    "`{op}` seat_relation `target_player` requires string `target_seat`"
                ))
            })?;
            if binding != "$target.0" {
                return Err(err(format!(
                    "`{op}` seat_relation `target_player` only supports `$target.0`, got `{binding}`"
                )));
            }
            if targets.len() != 1 || !is_player_target(&targets[0]) {
                return Err(err(format!(
                    "`{op}` seat_relation `target_player` requires a single player target in slot 0"
                )));
            }
            Ok(PublicZoneSeatScope::TargetPlayer { slot: 0 })
        }
        "target_players" => Err(err(format!(
            "`{op}` seat_relation `target_players` (multi-seat) has no PublicZoneSeatScope variant"
        ))),
        other => Err(err(format!(
            "`{op}` does not support seat_relation `{other}`"
        ))),
    }
}

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::TargetController
    )
}

fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    )
}

fn is_battlefield_object_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|p| p.zones.as_slice() == [Zone::Battlefield])
        }
        _ => false,
    }
}

fn is_source_binding(raw: &str) -> bool {
    matches!(raw, "$source" | "$source.zone_object")
}

fn parse_target_slots_binding(targets: &[TargetRequirement], op: &str) -> LoweringResult<Vec<u8>> {
    if targets.is_empty() {
        return Err(err(format!(
            "`{op}` with `cards: \"$targets\"` requires at least one target requirement"
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err(format!(
            "`{op}` target slot count exceeds u8::MAX"
        )));
    }
    for (idx, target) in targets.iter().enumerate() {
        if !is_battlefield_object_target(target) && !is_graveyard_target(target) {
            return Err(err(format!(
                "`{op}` target slot {idx} must be a battlefield or graveyard object target"
            )));
        }
    }
    Ok((0..targets.len() as u8).collect())
}

fn parse_tuck_position(value: &Value, op: &str) -> LoweringResult<TuckDestination> {
    match value {
        Value::String(s) if s == "top" => Ok(TuckDestination::Library(LibraryPosition::Top)),
        Value::String(s) if s == "bottom" => Ok(TuckDestination::Library(LibraryPosition::Bottom)),
        Value::String(s) if s == "shuffle" => Ok(TuckDestination::Shuffle),
        Value::String(s) if s == "owner_choice" => Err(err(format!(
            "`{op}` position `owner_choice` has no native Operation variant (gap: choice.target_owner.library_position)"
        ))),
        Value::Number(n) => {
            let ordinal = n
                .as_u64()
                .ok_or_else(|| err(format!("`{op}` library position must be an integer")))?;
            if (2..=4).contains(&ordinal) {
                Ok(TuckDestination::Library(LibraryPosition::FromTop(
                    ordinal as usize,
                )))
            } else {
                Err(err(format!(
                    "`{op}` library ordinal position `{ordinal}` is outside supported range 2..=4"
                )))
            }
        }
        _ => Err(err(format!(
            "`{op}` requires `position` to be `top`, `bottom`, `shuffle`, or integer 2..=4"
        ))),
    }
}

enum TuckDestination {
    Library(LibraryPosition),
    Shuffle,
}

fn lower_filtered_set_spec(
    ctx: &LoweringContext<'_>,
    set: &Map<String, Value>,
    targets: &[TargetRequirement],
    forced_destination: Option<Zone>,
    op: &str,
) -> LoweringResult<PublicZoneSelection> {
    const ALLOWED: &[&str] = &[
        "schema_version",
        "origin",
        "destination",
        "relation_axis",
        "seat_relation",
        "target_seat",
        "exclude_source",
        "query",
    ];
    require_allowed_keys(set, ALLOWED, op)?;

    let version = set
        .get("schema_version")
        .and_then(Value::as_u64)
        .unwrap_or(1);
    if !matches!(version, 1 | 2) {
        return Err(err(format!(
            "`{op}` schema_version `{version}` uses an unrepresented public-zone move contract (only 1 or 2)"
        )));
    }

    let origin = match set.get("origin").and_then(Value::as_str) {
        Some(raw) => parse_public_zone_origin(raw, op)?,
        None => Zone::Battlefield,
    };

    let destination = match (forced_destination, set.get("destination").and_then(Value::as_str)) {
        (Some(forced), None) => forced,
        (Some(forced), Some(raw)) => {
            let parsed = parse_public_zone_destination(raw, op)?;
            if parsed != forced {
                return Err(err(format!(
                    "`{op}` requires destination {:?}, got {:?}",
                    forced, parsed
                )));
            }
            forced
        }
        (None, Some(raw)) => parse_public_zone_destination(raw, op)?,
        (None, None) => {
            return Err(err(format!("`{op}` is missing required field `set.destination`")));
        }
    };

    let axis = match set.get("relation_axis").and_then(Value::as_str) {
        Some(raw) => parse_relation_axis(raw, op)?,
        None => match origin {
            Zone::Battlefield => PublicZoneRelationAxis::Controller,
            Zone::Graveyard => PublicZoneRelationAxis::Owner,
            _ => unreachable!(),
        },
    };

    let scope = match set.get("seat_relation").and_then(Value::as_str) {
        Some(raw) => parse_seat_scope(raw, set.get("target_seat"), targets, op)?,
        None => PublicZoneSeatScope::Any,
    };

    let exclude_source = match set.get("exclude_source") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err(format!("`{op}` requires boolean `set.exclude_source`")))?,
    };
    if exclude_source && origin != Zone::Battlefield {
        return Err(err(format!(
            "`{op}` `exclude_source: true` requires battlefield origin"
        )));
    }

    let query = set
        .get("query")
        .ok_or_else(|| err(format!("`{op}` is missing required field `set.query`")))?;
    let predicate = lower_object_predicate_ext(
        query,
        Some(&[origin]),
        None,
        Some(exclude_source),
        ctx.schema_version,
        false,
        false,
        false,
    )?;

    // Preserve exact preset variants when the descriptor matches them canonically.
    if is_spell_source(ctx)
        && origin == Zone::Battlefield
        && destination == Zone::Hand
        && axis == PublicZoneRelationAxis::Controller
        && scope == PublicZoneSeatScope::Any
        && !exclude_source
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })
    {
        return Ok(PublicZoneSelection::BattlefieldCreaturesToHand);
    }

    if is_event_zone(ctx, "activate", "battlefield")
        && origin == Zone::Graveyard
        && destination == Zone::Exile
        && axis == PublicZoneRelationAxis::Owner
        && scope == PublicZoneSeatScope::Opponents
        && !exclude_source
        && predicate
            == (ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            })
    {
        return Ok(PublicZoneSelection::OpponentsGraveyardsToExile);
    }

    Ok(PublicZoneSelection::Filtered {
        origin,
        destination,
        axis,
        scope,
        exclude_source,
        predicate,
    })
}

// ============================================================================
// Public `OPCODE_TABLE` handlers (exact `lowering::instructions::Handler` sig)
// ============================================================================

/// Closed lowerer for `"destroy"`.
///
/// - `schema_version < 3`: requires creature target `$target.0` -> `Operation::Destroy { target: 0 }`.
/// - `schema_version >= 3`: permanent target `$target.0` with optional
///   `regeneration_prohibited: true` -> `Operation::DestructionBatch`.
/// - Fails closed on non-permanent targets, unknown fields, and `regeneration_prohibited: false`.
pub fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"], "destroy")?;
        if str_field(map, "card") == Some("$target.0") && targets == [TargetRequirement::Creature] {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err(
            "`destroy` with schema_version < 3 requires `$target.0` creature target",
        ));
    }

    require_allowed_keys(map, &["op", "card", "regeneration_prohibited"], "destroy")?;
    let regeneration = parse_regeneration(map, "destroy")?;
    if str_field(map, "card") != Some("$target.0") || !is_permanent_target_list(targets) {
        return Err(err(
            "`destroy` requires `card: \"$target.0\"` and a single battlefield permanent target",
        ));
    }

    let selected_source_sacrifice = ctx.schema_version >= 5
        && is_event_zone(ctx, "activate", "battlefield")
        && has_sacrifice_source_cost(ctx)
        && ctx.has_capability(CAP_ACTIVATED_SACRIFICE_SOURCE);
    if !selected_source_sacrifice && !is_spell_source(ctx) && ctx.current_ability.is_none() {
        return Err(err("`destroy` requires an active ability context"));
    }

    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
            regeneration,
        },
    })
}

/// Closed lowerer for `"destroy_all"`.
///
/// Lowers closed battlefield `set` selectors (including V6+ `mana_value_filter` and
/// `counter_absence` sweeps when capability-gated) into `Operation::DestructionBatch`.
pub fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() {
        return Err(err("`destroy_all` requires schema_version >= 3 and no targets"));
    }
    require_allowed_keys(
        map,
        &["op", "source", "set", "regeneration_prohibited"],
        "destroy_all",
    )?;
    if req_str(map, "source", "destroy_all")? != "$source" {
        return Err(err("`destroy_all` requires `source: \"$source\"`"));
    }
    let regeneration = parse_regeneration(map, "destroy_all")?;
    let selector = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;

    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let expected_keys: &[&str] = if has_mv {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
            "mana_value_filter",
        ]
    } else {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ]
    };
    require_exact_keys(selector, expected_keys, "destroy_all.set")?;
    if !selector["target_controller"].is_null() {
        return Err(err(
            "`destroy_all.set` requires `target_controller: null` (non-null target controller unsupported)",
        ));
    }

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err(
                "`destroy_all` mana_value_filter and counter_absence sweeps require schema_version >= 6",
            ));
        }
        let activated_sweep = has_counter_absence
            && !has_mv
            && is_event_zone(ctx, "activate", "battlefield")
            && has_sacrifice_source_cost(ctx)
            && ctx.has_capability(CAP_DESTROY_FIXED_SET)
            && ctx.has_capability(CAP_COUNTER_ABSENCE);
        if !is_spell_source(ctx) && !activated_sweep {
            return Err(err(
                "`destroy_all` filtered sweep requires a resolving spell or sacrifice-source activated sweep",
            ));
        }
        if has_counter_absence && !ctx.has_capability(CAP_COUNTER_ABSENCE) {
            return Err(err(
                "`destroy_all` counter_absence requires capability `state_query.permanent.counter_absence`",
            ));
        }
        if has_mv && !ctx.has_capability(CAP_MANA_VALUE_FILTER) {
            return Err(err(
                "`destroy_all` mana_value_filter requires capability `state_query.permanent.mana_value_filter`",
            ));
        }
    }

    let relation = parse_controller_relation(
        req_str(selector, "controller_relation", "destroy_all.set")?,
        "destroy_all.set",
    )?;
    let exclude_source = req_bool(selector, "exclude_source", "destroy_all.set")?;
    let mut predicate = lower_object_predicate(
        &selector["query"],
        &[Zone::Battlefield],
        relation,
        exclude_source,
        ctx.schema_version,
        false,
        has_counter_absence,
    )?;
    if has_mv {
        predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
    }

    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate },
            regeneration,
        },
    })
}

/// Closed lowerer for `"exile"`.
///
/// - `card == "$target.0"` (battlefield permanent or graveyard target) -> `Operation::Exile { target: 0 }`.
/// - `cards == "$targets"` (1..=N battlefield/graveyard targets) -> `Operation::ExileTargets { targets }`.
/// - Fails closed on imprint, linked-exile-play, self-death reflexive, hit-counter, or `$source` exile.
pub fn lower_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("cards") {
        require_exact_keys(map, &["op", "cards"], "exile")?;
        if str_field(map, "cards") != Some("$targets") {
            return Err(err("`exile` with `cards` only supports `\"$targets\"`"));
        }
        let slots = parse_target_slots_binding(targets, "exile")?;
        return Ok(Operation::ExileTargets { targets: slots });
    }

    require_exact_keys(map, &["op", "card"], "exile")?;
    let card = req_str(map, "card", "exile")?;
    if card != "$target.0" {
        return Err(err(format!(
            "`exile` does not support card binding `{card}` (gap: only `$target.0` or `cards: \"$targets\"` are lowered)"
        )));
    }
    if targets.len() != 1 {
        return Err(err("`exile` with `$target.0` requires exactly one target"));
    }
    let valid_target = is_battlefield_object_target(&targets[0])
        || (ctx.schema_version >= 4 && is_graveyard_target(&targets[0]));
    if !valid_target {
        return Err(err(
            "`exile` requires a battlefield permanent target (or V4+ graveyard target)",
        ));
    }
    if targets[0] != TargetRequirement::Creature
        && is_spell_source(ctx)
        && ctx.current_ability.is_some_and(|a| a.effects.len() == 1)
        && !is_graveyard_target(&targets[0])
        && !ctx.has_capability(CAP_EXILE_EFFECT)
    {
        return Err(err(format!(
            "`exile` on non-creature permanent spell requires capability `{CAP_EXILE_EFFECT}`"
        )));
    }
    Ok(Operation::Exile { target: 0 })
}

/// Closed lowerer for `"exile_all"`.
///
/// Supports:
/// - `cards == "$targets"` -> `Operation::ExileTargets { targets }`.
/// - Closed `set` descriptor with `origin: battlefield | graveyard` and `destination: exile`
///   -> `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { .. } }`.
/// Fails closed on `paid_power_max`, `paid_mana_below`, airbend, owner-cast exile, and
/// arbitrary `filter` TargetGroup shapes lacking a closed `PublicZoneSelection` mapping.
pub fn lower_exile_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("paid_power_max") || map.contains_key("paid_mana_below") {
        return Err(err(
            "`exile_all` paid-revealed-creature threshold exile has no native Operation variant",
        ));
    }
    if map.contains_key("cards") {
        require_exact_keys(map, &["op", "cards"], "exile_all")?;
        if str_field(map, "cards") != Some("$targets") {
            return Err(err(
                "`exile_all` with `cards` only supports `\"$targets\"`",
            ));
        }
        let slots = parse_target_slots_binding(targets, "exile_all")?;
        return Ok(Operation::ExileTargets { targets: slots });
    }
    if ctx.schema_version < 6 {
        return Err(err(
            "`exile_all` set moves require schema_version >= 6",
        ));
    }
    if !map.contains_key("set") {
        return Err(err(
            "`exile_all` without `set` or `cards: \"$targets\"` has no native Operation variant (gap: generic TargetGroup exile filter)",
        ));
    }
    require_exact_keys(map, &["op", "source", "set"], "exile_all")?;
    if req_str(map, "source", "exile_all")? != "$source" {
        return Err(err("`exile_all` requires `source: \"$source\"`"));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`exile_all` requires object field `set`"))?;
    let selection = lower_filtered_set_spec(ctx, set, targets, Some(Zone::Exile), "exile_all")?;
    Ok(Operation::MovePublicZoneSet { selection })
}

/// Closed lowerer for `"return_to_hand"`.
///
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`.
/// - `card == "$target.0"` on battlefield permanent or V3+ graveyard target -> `Operation::ReturnToHand { target: 0 }`.
pub fn lower_return_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "return_to_hand")?;
    let card = req_str(map, "card", "return_to_hand")?;
    if is_source_binding(card) {
        if !targets.is_empty() {
            return Err(err(
                "`return_to_hand` of `$source` must not require targets",
            ));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    if card != "$target.0" {
        return Err(err(format!(
            "`return_to_hand` does not support card binding `{card}`"
        )));
    }
    if targets.len() != 1 {
        return Err(err(
            "`return_to_hand` with `$target.0` requires exactly one target",
        ));
    }
    let ok = is_battlefield_object_target(&targets[0])
        || (ctx.schema_version >= 3 && is_graveyard_target(&targets[0]));
    if !ok {
        return Err(err(
            "`return_to_hand` requires a battlefield permanent target or V3+ graveyard target",
        ));
    }
    Ok(Operation::ReturnToHand { target: 0 })
}

/// Closed lowerer for `"return_all"`.
///
/// Lowers closed `set` descriptors with `origin: battlefield | graveyard` and
/// `destination: hand` into `Operation::MovePublicZoneSet`.
/// Fails closed on non-hand destinations (e.g. `battlefield` mass reanimation,
/// `command` return) and unknown sub-fields.
pub fn lower_return_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`return_all` requires schema_version >= 6"));
    }
    if !map.contains_key("set") {
        return Err(err(
            "`return_all` without `set` has no native Operation variant (gap: generic mass-return selector)",
        ));
    }
    require_exact_keys(map, &["op", "source", "set"], "return_all")?;
    if req_str(map, "source", "return_all")? != "$source" {
        return Err(err("`return_all` requires `source: \"$source\"`"));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`return_all` requires object field `set`"))?;
    let selection = lower_filtered_set_spec(ctx, set, targets, Some(Zone::Hand), "return_all")?;
    Ok(Operation::MovePublicZoneSet { selection })
}

/// Closed lowerer for `"bounce"`.
///
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`.
/// - `card == "$target.0"` on creature target (any sv) or battlefield permanent target (sv >= 4)
///   -> `Operation::ReturnToHand { target: 0 }`.
/// - Fails closed on `return_artifact_counter_version` and unknown keys.
pub fn lower_bounce(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("return_artifact_counter_version") {
        return Err(err(
            "`bounce` with `return_artifact_counter_version` has no native Operation variant",
        ));
    }
    require_exact_keys(map, &["op", "card"], "bounce")?;
    let card = req_str(map, "card", "bounce")?;
    if is_source_binding(card) {
        if !targets.is_empty() {
            return Err(err("`bounce` of `$source` must not require targets"));
        }
        return Ok(Operation::ReturnSourceToHand);
    }
    if card != "$target.0" {
        return Err(err(format!(
            "`bounce` does not support card binding `{card}`"
        )));
    }
    if targets == [TargetRequirement::Creature]
        || (ctx.schema_version >= 4
            && targets.len() == 1
            && is_battlefield_object_target(&targets[0]))
    {
        return Ok(Operation::ReturnToHand { target: 0 });
    }
    Err(err(
        "`bounce` requires a creature target or V4+ battlefield permanent target",
    ))
}

/// Closed lowerer for `"sacrifice"`.
///
/// Only source self-sacrifice (`card == "$source" | "$source.zone_object"`) is
/// representable on `Operation::SacrificeSource`. All other targets, player-chosen
/// sacrifices, and reveal followups fail closed.
pub fn lower_sacrifice(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "sacrifice")?;
    let card = req_str(map, "card", "sacrifice")?;
    if is_source_binding(card) && targets.is_empty() {
        return Ok(Operation::SacrificeSource);
    }
    Err(err(format!(
        "`sacrifice` only supports source self-sacrifice (`Operation::SacrificeSource`); binding `{card}` has no native Operation variant"
    )))
}

/// Fail-closed lowerer for `"sacrifice_all"`.
///
/// No native mass-sacrifice `Operation` variant exists yet.
pub fn lower_sacrifice_all(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`sacrifice_all` is blocked: no native mass-sacrifice Operation variant exists",
    ))
}

/// Fail-closed lowerer for `"edict"`.
///
/// No native opponent/player-chooses-permanent-to-sacrifice `Operation` variant exists yet.
pub fn lower_edict(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`edict` is blocked: no native player-choice sacrifice Operation variant exists",
    ))
}

/// Closed lowerer for `"move_public_zone_set"`.
///
/// Supports `PublicZoneSelection::BattlefieldCreaturesToHand`,
/// `PublicZoneSelection::OpponentsGraveyardsToExile`, and the general
/// `PublicZoneSelection::Filtered { origin, destination, axis, scope, exclude_source, predicate }`
/// executed in `effects::zone_results` (`origin: Battlefield | Graveyard`,
/// `destination: Hand | Exile`).
///
/// Fails closed on `mixed_zone_exile`, `command`, `battlefield`, `target_players`,
/// `same_name_target`, `graveyard_power`, `announced_mana_value_max`, and unknown fields.
pub fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "`move_public_zone_set` requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "set", "source"], "move_public_zone_set")?;
    if req_str(map, "source", "move_public_zone_set")? != "$source" {
        return Err(err(
            "`move_public_zone_set` requires `source: \"$source\"`",
        ));
    }
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`move_public_zone_set` requires object field `set`"))?;
    if set.contains_key("mixed_zone_exile") {
        return Err(err(
            "`move_public_zone_set` `mixed_zone_exile` has no native PublicZoneSelection variant",
        ));
    }
    let selection = lower_filtered_set_spec(ctx, set, targets, None, "move_public_zone_set")?;
    Ok(Operation::MovePublicZoneSet { selection })
}

/// Closed lowerer for `"tuck"`.
///
/// - `card == "$target.0"` with `position: "top" | "bottom" | 2..=4` ->
///   `Operation::MoveToOwnerLibrary { target: 0, position }`.
/// - `card == "$target.0"` with `position: "shuffle"` ->
///   `Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }`.
/// - Fails closed on `owner_choice`, multi-target, and non-battlefield/graveyard targets.
pub fn lower_tuck(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "position"], "tuck")?;
    let card = req_str(map, "card", "tuck")?;
    if card != "$target.0" {
        return Err(err(format!(
            "`tuck` does not support card binding `{card}` (only `$target.0`)"
        )));
    }
    if targets.len() != 1
        || (!is_battlefield_object_target(&targets[0]) && !is_graveyard_target(&targets[0]))
    {
        return Err(err(
            "`tuck` requires a single battlefield permanent or graveyard target in slot 0",
        ));
    }
    match parse_tuck_position(&map["position"], "tuck")? {
        TuckDestination::Library(position) => Ok(Operation::MoveToOwnerLibrary {
            target: 0,
            position,
        }),
        TuckDestination::Shuffle => Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn destroy_and_destroy_all_lower_and_fail_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let d = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": true,
        });
        assert_eq!(
            lower_destroy(&ctx, as_map(&d), &[TargetRequirement::Creature], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            }
        );

        let d_bad = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": false,
        });
        assert!(lower_destroy(&ctx, as_map(&d_bad), &[TargetRequirement::Creature], &mut derivs).is_err());

        let da = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "opponent",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da), &[], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { .. },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        ));
    }

    #[test]
    fn exile_and_exile_all_lower_targets_and_filtered_sets() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![CAP_EXILE_EFFECT], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let ex_multi = json!({ "op": "exile", "cards": "$targets" });
        assert_eq!(
            lower_exile(
                &ctx,
                as_map(&ex_multi),
                &[TargetRequirement::Creature, TargetRequirement::Planeswalker],
                &mut derivs,
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );

        let ex_all = json!({
            "op": "exile_all",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(matches!(
            lower_exile_all(&ctx, as_map(&ex_all), &[TargetRequirement::Player], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: false,
                    ..
                },
            }
        ));

        let ex_paid = json!({ "op": "exile_all", "paid_power_max": 3 });
        assert!(lower_exile_all(&ctx, as_map(&ex_paid), &[], &mut derivs).is_err());
    }

    #[test]
    fn bounce_return_sacrifice_edict_and_tuck() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let bounce_src = json!({ "op": "bounce", "card": "$source" });
        assert_eq!(
            lower_bounce(&ctx, as_map(&bounce_src), &[], &mut derivs).unwrap(),
            Operation::ReturnSourceToHand
        );

        let rth_tgt = json!({ "op": "return_to_hand", "card": "$target.0" });
        assert_eq!(
            lower_return_to_hand(&ctx, as_map(&rth_tgt), &[TargetRequirement::Creature], &mut derivs)
                .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        let sac_src = json!({ "op": "sacrifice", "card": "$source" });
        assert_eq!(
            lower_sacrifice(&ctx, as_map(&sac_src), &[], &mut derivs).unwrap(),
            Operation::SacrificeSource
        );

        let sac_other = json!({ "op": "sacrifice", "card": "$target.0" });
        assert!(lower_sacrifice(&ctx, as_map(&sac_other), &[TargetRequirement::Creature], &mut derivs).is_err());
        assert!(lower_sacrifice_all(&ctx, as_map(&json!({ "op": "sacrifice_all" })), &[], &mut derivs).is_err());
        assert!(lower_edict(&ctx, as_map(&json!({ "op": "edict" })), &[], &mut derivs).is_err());

        let tuck_bottom = json!({ "op": "tuck", "card": "$target.0", "position": "bottom" });
        assert_eq!(
            lower_tuck(&ctx, as_map(&tuck_bottom), &[TargetRequirement::Creature], &mut derivs)
                .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );

        let tuck_shuffle = json!({ "op": "tuck", "card": "$target.0", "position": "shuffle" });
        assert_eq!(
            lower_tuck(&ctx, as_map(&tuck_shuffle), &[TargetRequirement::Creature], &mut derivs)
                .unwrap(),
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }
        );

        let tuck_choice = json!({ "op": "tuck", "card": "$target.0", "position": "owner_choice" });
        assert!(lower_tuck(&ctx, as_map(&tuck_choice), &[TargetRequirement::Creature], &mut derivs).is_err());
    }

    #[test]
    fn move_public_zone_set_lowers_filtered_and_rejects_gaps() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let evac = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "battlefield",
                "destination": "hand",
                "relation_axis": "controller",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
        });
        assert_eq!(
            lower_move_public_zone_set(&ctx, as_map(&evac), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::BattlefieldCreaturesToHand,
            }
        );

        let cmd = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "battlefield",
                "destination": "command",
                "relation_axis": "controller",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&cmd), &[], &mut derivs).is_err());

        let mixed = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "mixed_zone_exile": "hands_and_graveyards",
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&mixed), &[], &mut derivs).is_err());
    }
}
