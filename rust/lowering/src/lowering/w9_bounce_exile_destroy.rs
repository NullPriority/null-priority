//! Wave 9 closed lowering helpers for removal, bounce, exile, sacrifice, edict,
//! tuck, and filtered public-zone set moves.
//!
//! Audited against `np_project_v6_wave6/results.jsonl` and `corpus_enriched_jsonl/`
//! in Wave 7B, alongside the repository's existing Rust runtime
//! (`artifacts::instruction::Operation`, `artifacts::recipient::RecipientRef`,
//! `effects::batch`, `effects::zone_results`, `lowering::instructions`,
//! `lowering::move_ops`).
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

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    DestroyAllFollowup, Operation, PublicZoneRelationAxis, PublicZoneSeatScope,
    PublicZoneSelection, RecipientRef,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::{LibraryPosition, Zone};

use super::context::{LoweringContext, LoweringResult, err, str_field, is_spell_source};
use super::predicates::{
    lower_mana_value_filter, lower_object_predicate, lower_object_predicate_ext,
};
use super::targets::is_permanent_target_list;
use super::w8_inst_destroy_regen;
use super::w8_power_damage_ext::{self, PublicZoneDestination};

const CAP_COUNTER_ABSENCE: &str = "state_query.permanent.counter_absence";
const CAP_MANA_VALUE_FILTER: &str = "state_query.permanent.mana_value_filter";
const CAP_DESTROY_FIXED_SET: &str = "permanent.destroy.fixed_set";
const CAP_EXILE_EFFECT: &str = "permanent.exile.effect";
const CAP_ACTIVATED_SACRIFICE_SOURCE: &str = "activation.source_zone_change.fixed";

use super::context::require_allowed_keys_in_op as require_allowed_keys;

use super::context::require_exact_keys_for_op as require_exact_keys;

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn req_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == event && a.active_zone == zone)
}

fn is_battlefield_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    matches!(
        ctx.current_ability
            .map(|a| (a.event.as_str(), a.active_zone.as_str())),
        Some((
            "permanent.enter.self" | "step.begin" | "damage.dealt" | "damage.dealt.self",
            "battlefield"
        ))
    )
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
        "actor" | "controller" | "self" => Ok(ControllerRelation::ContextController),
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
        "command" => Ok(Zone::Command),
        "battlefield" => Ok(Zone::Battlefield),
        other => Err(err(format!(
            "`{op}` destination `{other}` is not supported by PublicZoneSelection::Filtered (only hand, exile, command for commanders, or battlefield from graveyard)"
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

fn parse_target_slot(raw: &str) -> Option<u8> {
    let rest = raw.strip_prefix("$target.")?;
    if rest.is_empty() || (rest.len() > 1 && rest.starts_with('0')) {
        return None;
    }
    if !rest.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    rest.parse::<u8>().ok()
}

fn require_target_slot<'a>(
    raw: &str,
    targets: &'a [TargetRequirement],
    op: &str,
) -> LoweringResult<(u8, &'a TargetRequirement)> {
    let slot = parse_target_slot(raw).ok_or_else(|| {
        err(format!(
            "`{op}` does not support target binding `{raw}` (expected `$target.<slot>`)"
        ))
    })?;
    let target = targets.get(usize::from(slot)).ok_or_else(|| {
        err(format!(
            "`{op}` target slot {slot} is out of bounds for {} target requirement(s)",
            targets.len()
        ))
    })?;
    Ok((slot, target))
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
            let (slot, target) = require_target_slot(binding, targets, op)?;
            if !is_player_target(target) {
                return Err(err(format!(
                    "`{op}` seat_relation `target_player` requires a player target in slot {slot}"
                )));
            }
            Ok(PublicZoneSeatScope::TargetPlayer { slot })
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
    ) || matches!(
        target,
        TargetRequirement::Object { predicate }
            if predicate.zones.as_slice() == [Zone::Graveyard]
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
        return Err(err(format!("`{op}` target slot count exceeds u8::MAX")));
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

fn fail_closed_destroy_w8(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let spec = w8_inst_destroy_regen::parse_destroy_spec(map, schema_version)?;
    match w8_inst_destroy_regen::lower_admitted_destroy(&spec) {
        Err(e) => Err(e),
        Ok(_) => Err(err(
            "`destroy` Wave 8 spec validated under schema_version >= 6 but cannot lower: extended Wave 8 destroy spec has no matching native Operation variant",
        )),
    }
}

fn lower_filtered_set_spec(
    ctx: &LoweringContext<'_>,
    set: &Map<String, Value>,
    targets: &[TargetRequirement],
    forced_destination: Option<Zone>,
    op: &str,
) -> LoweringResult<PublicZoneSelection> {
    if ctx.schema_version >= 6
        && matches!(
            set.get("schema_version").and_then(Value::as_u64),
            Some(7 | 14 | 17 | 78)
        )
    {
        let spec =
            w8_power_damage_ext::parse_public_zone_battlefield_set_v6(ctx.schema_version, set)?;
        let reason = match (spec.schema_version, spec.destination) {
            (78, _) => {
                "cast_spell_names binding (`$context.cast_name_graveyard_return`) has no PublicZoneSelection variant"
            }
            (14, PublicZoneDestination::Battlefield) => {
                "sv=14 graveyard-to-battlefield artifact haste return has no PublicZoneSelection variant"
            }
            (7, _) => {
                "sv=7 same-turn graveyard return carries a turn-history clause not representable in PublicZoneSelection::Filtered"
            }
            (17, _) => {
                "sv=17 arrival-batch / from-battlefield-this-turn move carries a history/placement clause not representable in PublicZoneSelection::Filtered"
            }
            (_, PublicZoneDestination::Battlefield) => {
                "battlefield reanimation with battlefield_controller/battlefield_tapped has no PublicZoneSelection variant"
            }
            _ => {
                "extended public-zone set schema_version carries unrepresented clauses not supported by PublicZoneSelection::Filtered"
            }
        };
        return Err(err(format!(
            "`{op}` set.schema_version={} validated under schema_version >= 6 but cannot lower: {reason}",
            spec.schema_version
        )));
    }

    const ALLOWED: &[&str] = &[
        "schema_version",
        "origin",
        "destination",
        "relation_axis",
        "seat_relation",
        "target_seat",
        "exclude_source",
        "battlefield_controller",
        "battlefield_tapped",
        "query",
    ];
    require_allowed_keys(set, ALLOWED, op)?;

    let version = set
        .get("schema_version")
        .and_then(Value::as_u64)
        .unwrap_or(1);
    if !matches!(version, 1 | 2 | 3 | 12 | 15 | 20) {
        return Err(err(format!(
            "`{op}` schema_version `{version}` uses an unrepresented public-zone move contract (only 1, 2, 3, 12, 15, or 20)"
        )));
    }

    let origin = match set.get("origin").and_then(Value::as_str) {
        Some(raw) => parse_public_zone_origin(raw, op)?,
        None => Zone::Battlefield,
    };

    let destination = match (
        forced_destination,
        set.get("destination").and_then(Value::as_str),
    ) {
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
            return Err(err(format!(
                "`{op}` is missing required field `set.destination`"
            )));
        }
    };

    let (battlefield_controller, battlefield_tapped) = if destination == Zone::Battlefield {
        if origin != Zone::Graveyard {
            return Err(err(format!(
                "`{op}` destination `battlefield` requires origin `graveyard`"
            )));
        }
        let ctrl = match set.get("battlefield_controller").and_then(Value::as_str) {
            Some("actor") => Some(RecipientRef::Controller),
            Some("owner") => None,
            other => {
                return Err(err(format!(
                    "`{op}` destination `battlefield` requires `set.battlefield_controller` to be `\"actor\"` or `\"owner\"`, got {other:?}"
                )));
            }
        };
        let tapped = set
            .get("battlefield_tapped")
            .and_then(Value::as_bool)
            .ok_or_else(|| {
                err(format!(
                    "`{op}` destination `battlefield` requires boolean `set.battlefield_tapped`"
                ))
            })?;
        (ctrl, tapped)
    } else {
        if version == 3 {
            return Err(err(format!(
                "`{op}` schema_version `3` is only supported for graveyard-to-battlefield moves"
            )));
        }
        if set
            .get("battlefield_controller")
            .is_some_and(|v| !v.is_null())
        {
            return Err(err(format!(
                "`{op}` requires null `set.battlefield_controller` (battlefield reanimation requires destination `battlefield`)"
            )));
        }
        if set
            .get("battlefield_tapped")
            .is_some_and(|v| !v.is_null() && v.as_bool() != Some(false))
        {
            return Err(err(format!(
                "`{op}` requires null or `false` `set.battlefield_tapped` (battlefield reanimation requires destination `battlefield`)"
            )));
        }
        (None, false)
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
    let has_counter_absence = query
        .as_object()
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));
    if has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err(format!(
                "`{op}` counter_absence filter requires schema_version >= 6"
            )));
        }
        if origin != Zone::Battlefield {
            return Err(err(format!(
                "`{op}` counter_absence filter requires battlefield origin"
            )));
        }
        if !ctx.has_capability(CAP_COUNTER_ABSENCE) {
            return Err(err(format!(
                "`{op}` counter_absence requires capability `{CAP_COUNTER_ABSENCE}`"
            )));
        }
    }
    let predicate = lower_object_predicate_ext(
        query,
        Some(&[origin]),
        None,
        Some(exclude_source),
        ctx.schema_version,
        false,
        false,
        has_counter_absence,
    )?;

    if version == 20 && destination != Zone::Command {
        return Err(err(format!(
            "`{op}` schema_version `20` is only supported for battlefield-to-command moves"
        )));
    }

    if destination == Zone::Command
        && !(origin == Zone::Battlefield && predicate.commander == Some(true))
    {
        return Err(err(format!(
            "`{op}` destination `command` requires origin `battlefield` and `predicate.commander == true` (effects::zone_results)"
        )));
    }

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
        battlefield_controller,
        battlefield_tapped,
    })
}

// ============================================================================
// Public `OPCODE_TABLE` handlers (exact `lowering::instructions::Handler` sig)
// ============================================================================

/// Closed lowerer for `"destroy"`.
///
/// - `schema_version < 3`: requires creature target `$target.<slot>` -> `Operation::Destroy { target: slot }`.
/// - `schema_version >= 3`: permanent target `$target.<slot>` (including multi-target
///   shapes like `$target.1` from `target_player_sequences`) with optional
///   `regeneration_prohibited: true` -> `Operation::DestructionBatch`.
/// - Fails closed on non-permanent targets, `$source` self-destroy, unknown fields,
///   and `regeneration_prohibited: false`.
pub fn lower_destroy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        require_exact_keys(map, &["op", "card"], "destroy")?;
        let card = req_str(map, "card", "destroy")?;
        let (slot, target) = require_target_slot(card, targets, "destroy")?;
        if *target == TargetRequirement::Creature {
            return Ok(Operation::Destroy { target: slot });
        }
        return Err(err(
            "`destroy` with schema_version < 3 requires a creature target slot",
        ));
    }

    if ctx.schema_version >= 6 && super::w8_source_attachment::is_source_attachment_card(map) {
        return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }

    if ctx.schema_version >= 6
        && (map.contains_key("followup")
            || map.contains_key("revolt_mana_value_destruction_version")
            || map.contains_key("conditional_destroy_target_state")
            || map.contains_key("target_condition")
            || map.get("card").is_some_and(Value::is_object)
            || map.get("card").and_then(Value::as_str).is_some_and(|raw| {
                raw == "$source.zone_object"
                    || raw.starts_with("$event.")
                    || raw.starts_with("$target_group.")
            }))
    {
        return fail_closed_destroy_w8(ctx.schema_version, map);
    }

    require_allowed_keys(map, &["op", "card", "regeneration_prohibited"], "destroy")?;
    let regeneration = parse_regeneration(map, "destroy")?;
    let card = req_str(map, "card", "destroy")?;
    let (slot, target) = require_target_slot(card, targets, "destroy")?;
    let valid_target = if slot == 0 && targets.len() == 1 {
        is_permanent_target_list(targets) || is_battlefield_object_target(target)
    } else {
        is_battlefield_object_target(target)
    };
    if !valid_target {
        return Err(err(
            "`destroy` requires `card: \"$target.<slot>\"` targeting a battlefield permanent",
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
            recipients: RecipientRef::AnnouncedTarget { slot },
            regeneration,
        },
    })
}

fn lower_destroy_all_batch(
    ctx: &LoweringContext<'_>,
    selector: &Map<String, Value>,
    source_incarnation_exclusion: bool,
    regeneration: RegenerationPolicy,
) -> LoweringResult<DestructionBatch> {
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
        let triggered_sweep = is_battlefield_trigger_event(ctx)
            && (!has_counter_absence || ctx.has_capability(CAP_COUNTER_ABSENCE))
            && (!has_mv || ctx.has_capability(CAP_MANA_VALUE_FILTER));
        if !is_spell_source(ctx) && !activated_sweep && !triggered_sweep {
            return Err(err(
                "`destroy_all` filtered sweep requires a resolving spell, sacrifice-source activated sweep, or admitted battlefield trigger",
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
    if source_incarnation_exclusion && !exclude_source {
        return Err(err(
            "`destroy_all` `source_incarnation_exclusion_version: 1` requires `set.exclude_source: true`",
        ));
    }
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

    Ok(DestructionBatch {
        recipients: RecipientRef::Battlefield { predicate },
        regeneration,
    })
}

fn lower_destroy_all_with_followup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use w8_inst_destroy_regen::DestroyAllFollowupKind;

    let spec = w8_inst_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)?;
    let selector = spec
        .set
        .as_object()
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;
    let scope_obj = spec
        .followup
        .scope
        .as_object()
        .ok_or_else(|| err("`destroy_all.followup.scope` must be an object"))?;
    if scope_obj
        .get("target_controller")
        .is_some_and(|v| !v.is_null())
    {
        return Err(err(
            "`destroy_all.followup.scope` requires null `target_controller`",
        ));
    }
    let batch = lower_destroy_all_batch(ctx, selector, false, spec.regeneration)?;
    let followup = match spec.followup.effect {
        DestroyAllFollowupKind::LifeDelta { delta, player } => {
            if player != "$controller" || delta <= 0 {
                return Err(err(
                    "`destroy_all` life followup only supports positive `delta` for `\"$controller\"`",
                ));
            }
            DestroyAllFollowup::GainLifePerDestroyed {
                multiplier: delta as u32,
            }
        }
        DestroyAllFollowupKind::Draw {
            count,
            player,
            private,
        } => {
            if player != "$controller" || !private || count == 0 {
                return Err(err(
                    "`destroy_all` draw followup requires positive `count`, `player: \"$controller\"`, and `private: true`",
                ));
            }
            DestroyAllFollowup::DrawPerDestroyed { amount: count }
        }
        DestroyAllFollowupKind::PlaceCounters {
            amount,
            card,
            counter,
            source,
        } => {
            if amount == 0 || card != "$source.zone_object" || source != "$source" {
                return Err(err(
                    "`destroy_all` place_counters followup requires positive `amount`, `card: \"$source.zone_object\"`, and `source: \"$source\"`",
                ));
            }
            let counter_kind = super::quantities::lower_counter_kind(&counter, ctx.schema_version)?;
            DestroyAllFollowup::AddSourceCountersPerDestroyed {
                counter: counter_kind,
                amount,
            }
        }
        DestroyAllFollowupKind::CreateToken { token } => {
            let tok_map = token
                .as_object()
                .ok_or_else(|| err("`destroy_all` create_token followup must be an object"))?;
            if str_field(tok_map, "controller") != Some("$controller") {
                return Err(err(
                    "`destroy_all` create_token followup requires `controller: \"$controller\"`",
                ));
            }
            if tok_map.get("quantity").and_then(Value::as_u64) != Some(1) {
                return Err(err(
                    "`destroy_all` create_token followup requires `quantity: 1`",
                ));
            }
            let tapped = match tok_map.get("tapped") {
                None => false,
                Some(v) => v.as_bool().ok_or_else(|| {
                    err("`destroy_all` create_token followup `tapped` must be boolean")
                })?,
            };
            let token_def = super::tokens::lower_fixed_token(ctx, &token)?;
            let token_id = super::tokens::register_token(derivatives, token_def);
            DestroyAllFollowup::CreateTokenPerDestroyed {
                token: token_id,
                tapped,
            }
        }
        DestroyAllFollowupKind::DestroyedPermanentBlackGreenAllocation => {
            DestroyAllFollowup::CullingRitualMana
        }
        DestroyAllFollowupKind::AffectedArtifactControllerManaValueLife => {
            DestroyAllFollowup::SeedsOfInnocenceLife
        }
        DestroyAllFollowupKind::DestroyedCreaturesControllerLifeLoss => {
            DestroyAllFollowup::DeadlyTempestLifeLoss
        }
        DestroyAllFollowupKind::ReturnCommittedBlackZombieExileSpell => {
            DestroyAllFollowup::NecromanticSelectionReturn
        }
    };
    let op = Operation::DestroyAllWithFollowup { batch, followup };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Closed lowerer for `"destroy_all"`.
///
/// Lowers closed battlefield `set` selectors (including V6+ `mana_value_filter` and
/// `counter_absence` sweeps when capability-gated) into `Operation::DestructionBatch`,
/// and V6+ `followup` selectors into `Operation::DestroyAllWithFollowup`.
pub fn lower_destroy_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !targets.is_empty() {
        return Err(err(
            "`destroy_all` requires schema_version >= 3 and no targets",
        ));
    }
    if ctx.schema_version >= 6 && map.contains_key("followup") {
        return lower_destroy_all_with_followup(ctx, map, derivatives);
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "source",
            "set",
            "regeneration_prohibited",
            "source_incarnation_exclusion_version",
        ],
        "destroy_all",
    )?;
    if !is_source_binding(req_str(map, "source", "destroy_all")?) {
        return Err(err(
            "`destroy_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
    }
    let source_incarnation_exclusion = match map.get("source_incarnation_exclusion_version") {
        None => false,
        Some(v) if v.as_u64() == Some(1) => true,
        Some(_) => {
            return Err(err(
                "`destroy_all` requires `source_incarnation_exclusion_version` to be `1` when present",
            ));
        }
    };
    let regeneration = parse_regeneration(map, "destroy_all")?;
    let selector = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;
    let batch = lower_destroy_all_batch(ctx, selector, source_incarnation_exclusion, regeneration)?;
    Ok(Operation::DestructionBatch { batch })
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
    let (slot, target) = require_target_slot(card, targets, "exile")?;
    let valid_target = is_battlefield_object_target(target)
        || (ctx.schema_version >= 4 && is_graveyard_target(target));
    if !valid_target {
        return Err(err(
            "`exile` requires a battlefield permanent target (or V4+ graveyard target)",
        ));
    }
    if *target != TargetRequirement::Creature
        && is_spell_source(ctx)
        && ctx.current_ability.is_some_and(|a| a.effects.len() == 1)
        && !is_graveyard_target(target)
        && !ctx.has_capability(CAP_EXILE_EFFECT)
    {
        return Err(err(format!(
            "`exile` on non-creature permanent spell requires capability `{CAP_EXILE_EFFECT}`"
        )));
    }
    Ok(Operation::Exile { target: slot })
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
            return Err(err("`exile_all` with `cards` only supports `\"$targets\"`"));
        }
        let slots = parse_target_slots_binding(targets, "exile_all")?;
        return Ok(Operation::ExileTargets { targets: slots });
    }
    if ctx.schema_version < 6 {
        return Err(err("`exile_all` set moves require schema_version >= 6"));
    }
    if !map.contains_key("set") {
        return Err(err(
            "`exile_all` without `set` or `cards: \"$targets\"` has no native Operation variant (gap: generic TargetGroup exile filter)",
        ));
    }
    require_exact_keys(map, &["op", "source", "set"], "exile_all")?;
    if !is_source_binding(req_str(map, "source", "exile_all")?) {
        return Err(err(
            "`exile_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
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
/// - `card == "$target.<slot>"` on battlefield permanent or V3+ graveyard target ->
///   `Operation::ReturnToHand { target: slot }`.
/// - `target == "$target.<slot>"` with `from_zone: "graveyard" | "battlefield"` and
///   `to_zone: "hand"` (e.g. `p2_siege_designations`) -> `Operation::ReturnToHand { target: slot }`.
pub fn lower_return_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target") {
        require_exact_keys(
            map,
            &["op", "target", "from_zone", "to_zone"],
            "return_to_hand",
        )?;
        if req_str(map, "to_zone", "return_to_hand")? != "hand" {
            return Err(err("`return_to_hand` requires `to_zone: \"hand\"`"));
        }
        let from_zone = req_str(map, "from_zone", "return_to_hand")?;
        let binding = req_str(map, "target", "return_to_hand")?;
        let (slot, target) = require_target_slot(binding, targets, "return_to_hand")?;
        let ok = match from_zone {
            "battlefield" => is_battlefield_object_target(target),
            "graveyard" => ctx.schema_version >= 3 && is_graveyard_target(target),
            other => {
                return Err(err(format!(
                    "`return_to_hand` does not support `from_zone: \"{other}\"`"
                )));
            }
        };
        if !ok {
            return Err(err(format!(
                "`return_to_hand` target slot {slot} does not match `from_zone: \"{from_zone}\"`"
            )));
        }
        return Ok(Operation::ReturnToHand { target: slot });
    }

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
    let (slot, target) = require_target_slot(card, targets, "return_to_hand")?;
    let ok = is_battlefield_object_target(target)
        || (ctx.schema_version >= 3 && is_graveyard_target(target));
    if !ok {
        return Err(err(
            "`return_to_hand` requires a battlefield permanent target or V3+ graveyard target",
        ));
    }
    Ok(Operation::ReturnToHand { target: slot })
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
    if !is_source_binding(req_str(map, "source", "return_all")?) {
        return Err(err(
            "`return_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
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
    let (slot, target) = require_target_slot(card, targets, "bounce")?;
    if *target == TargetRequirement::Creature
        || (ctx.schema_version >= 4 && is_battlefield_object_target(target))
    {
        return Ok(Operation::ReturnToHand { target: slot });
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
        return Err(err("`move_public_zone_set` requires schema_version >= 6"));
    }
    require_exact_keys(map, &["op", "set", "source"], "move_public_zone_set")?;
    if !is_source_binding(req_str(map, "source", "move_public_zone_set")?) {
        return Err(err(
            "`move_public_zone_set` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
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
/// - `card == "$target.<slot>"` with `position: "top" | "bottom" | 2..=4` ->
///   `Operation::MoveToOwnerLibrary { target: slot, position }`.
/// - `card == "$target.<slot>"` with `position: "shuffle"` ->
///   `Operation::ShuffleTargetIntoOwnerLibrary { target: slot }`.
/// - Fails closed on `owner_choice`, out-of-bounds slots, and non-battlefield/graveyard targets.
pub fn lower_tuck(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card", "position"], "tuck")?;
    let card = req_str(map, "card", "tuck")?;
    let (slot, target) = require_target_slot(card, targets, "tuck")?;
    if !is_battlefield_object_target(target) && !is_graveyard_target(target) {
        return Err(err(
            "`tuck` requires a battlefield permanent or graveyard target slot",
        ));
    }
    match parse_tuck_position(&map["position"], "tuck")? {
        TuckDestination::Library(position) => Ok(Operation::MoveToOwnerLibrary {
            target: slot,
            position,
        }),
        TuckDestination::Shuffle => Ok(Operation::ShuffleTargetIntoOwnerLibrary { target: slot }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let d = json!({
            "op": "destroy",
            "card": "$target.0",
            "regeneration_prohibited": true,
        });
        assert_eq!(
            lower_destroy(
                &ctx,
                as_map(&d),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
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
        assert!(
            lower_destroy(
                &ctx,
                as_map(&d_bad),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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
            lower_exile_all(
                &ctx,
                as_map(&ex_all),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let bounce_src = json!({ "op": "bounce", "card": "$source" });
        assert_eq!(
            lower_bounce(&ctx, as_map(&bounce_src), &[], &mut derivs).unwrap(),
            Operation::ReturnSourceToHand
        );

        let rth_tgt = json!({ "op": "return_to_hand", "card": "$target.0" });
        assert_eq!(
            lower_return_to_hand(
                &ctx,
                as_map(&rth_tgt),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        let sac_src = json!({ "op": "sacrifice", "card": "$source" });
        assert_eq!(
            lower_sacrifice(&ctx, as_map(&sac_src), &[], &mut derivs).unwrap(),
            Operation::SacrificeSource
        );

        let sac_other = json!({ "op": "sacrifice", "card": "$target.0" });
        assert!(
            lower_sacrifice(
                &ctx,
                as_map(&sac_other),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        assert!(
            lower_sacrifice_all(
                &ctx,
                as_map(&json!({ "op": "sacrifice_all" })),
                &[],
                &mut derivs
            )
            .is_err()
        );
        assert!(lower_edict(&ctx, as_map(&json!({ "op": "edict" })), &[], &mut derivs).is_err());

        let tuck_bottom = json!({ "op": "tuck", "card": "$target.0", "position": "bottom" });
        assert_eq!(
            lower_tuck(
                &ctx,
                as_map(&tuck_bottom),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Bottom,
            }
        );

        let tuck_shuffle = json!({ "op": "tuck", "card": "$target.0", "position": "shuffle" });
        assert_eq!(
            lower_tuck(
                &ctx,
                as_map(&tuck_shuffle),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }
        );

        let tuck_choice = json!({ "op": "tuck", "card": "$target.0", "position": "owner_choice" });
        assert!(
            lower_tuck(
                &ctx,
                as_map(&tuck_choice),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
    }

    #[test]
    fn move_public_zone_set_lowers_filtered_and_rejects_gaps() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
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

    #[test]
    fn wave7_multi_slot_zone_source_and_explicit_zone_return_widenings() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![CAP_EXILE_EFFECT], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let multi_targets = [TargetRequirement::Player, TargetRequirement::Creature];

        // destroy `$target.1` (target_player_sequences shape)
        let d_slot1 = json!({ "op": "destroy", "card": "$target.1" });
        assert_eq!(
            lower_destroy(&ctx, as_map(&d_slot1), &multi_targets, &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 1 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        // destroy `$target.0` when slot 0 is a Player must fail closed
        let d_player = json!({ "op": "destroy", "card": "$target.0" });
        assert!(lower_destroy(&ctx, as_map(&d_player), &multi_targets, &mut derivs).is_err());

        // destroy_all with `$source.zone_object`
        let da_zone_obj = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": true,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da_zone_obj), &[], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { .. },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        ));

        // exile `$target.1`
        let ex_slot1 = json!({ "op": "exile", "card": "$target.1" });
        assert_eq!(
            lower_exile(&ctx, as_map(&ex_slot1), &multi_targets, &mut derivs).unwrap(),
            Operation::Exile { target: 1 }
        );

        // exile_all with `$source.zone_object` and `target_seat: "$target.1"`
        let ex_all_slot1 = json!({
            "op": "exile_all",
            "source": "$source.zone_object",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.1",
                "exclude_source": false,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(matches!(
            lower_exile_all(
                &ctx,
                as_map(&ex_all_slot1),
                &[TargetRequirement::Creature, TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 1 },
                    exclude_source: false,
                    ..
                },
            }
        ));

        // return_to_hand explicit graveyard -> hand shape (p2_siege_designations)
        let rth_gy = json!({
            "op": "return_to_hand",
            "target": "$target.0",
            "from_zone": "graveyard",
            "to_zone": "hand",
        });
        assert_eq!(
            lower_return_to_hand(
                &ctx,
                as_map(&rth_gy),
                &[TargetRequirement::OwnGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    maximum_mana_value: None,
                }],
                &mut derivs,
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // bounce `$target.1` and tuck `$target.1`
        let bounce_slot1 = json!({ "op": "bounce", "card": "$target.1" });
        assert_eq!(
            lower_bounce(&ctx, as_map(&bounce_slot1), &multi_targets, &mut derivs).unwrap(),
            Operation::ReturnToHand { target: 1 }
        );

        let tuck_slot1 = json!({ "op": "tuck", "card": "$target.1", "position": 3 });
        assert_eq!(
            lower_tuck(&ctx, as_map(&tuck_slot1), &multi_targets, &mut derivs).unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 1,
                position: LibraryPosition::FromTop(3),
            }
        );

        // Invalid slot syntax fails closed (leading zero, out of bounds)
        let bad_slot = json!({ "op": "tuck", "card": "$target.01", "position": "top" });
        assert!(lower_tuck(&ctx, as_map(&bad_slot), &multi_targets, &mut derivs).is_err());
        let oob_slot = json!({ "op": "bounce", "card": "$target.2" });
        assert!(lower_bounce(&ctx, as_map(&oob_slot), &multi_targets, &mut derivs).is_err());
    }

    #[test]
    fn wave7b_mpzs_sv2_sv12_sv15_and_destroy_all_source_incarnation_exclusion() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // sv=2 graveyard -> hand with null battlefield_controller and false battlefield_tapped
        let sv2 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": false,
                "query": { "zones": ["graveyard"], "types_all": ["enchantment"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv2), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    ..
                },
            }
        ));

        // Non-null battlefield_controller or battlefield_tapped: true must fail closed
        let sv2_tapped = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 2,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": true,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv2_tapped), &[], &mut derivs).is_err());

        // sv=17 ("from battlefield this turn" hidden clause) must fail closed
        let sv17 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 17,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": null,
                "battlefield_tapped": false,
                "query": { "zones": ["graveyard"], "types_any": ["creature"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv17), &[], &mut derivs).is_err());

        // sv=15 target player exiles all land cards from their graveyard (Mudhole shape)
        let sv15 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 15,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["graveyard"], "types_all": ["land"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&sv15),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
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

        // destroy_all with source_incarnation_exclusion_version: 1 and exclude_source: true
        let da_inc = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": true,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da_inc), &[], &mut derivs).unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { .. },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        ));

        let da_inc_bad = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_inc_bad), &[], &mut derivs).is_err());
    }

    #[test]
    fn wave7o_destroy_accepts_object_alternatives_and_keeps_dynamic_gaps_closed() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Single-slot ObjectAlternatives (Embrace Oblivion / Atraxa's Fall / Stream of Acid shape)
        let alt_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let d_alt = json!({ "op": "destroy", "card": "$target.0" });
        assert_eq!(
            lower_destroy(
                &ctx,
                as_map(&d_alt),
                std::slice::from_ref(&alt_target),
                &mut derivs
            )
            .unwrap(),
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        // Non-battlefield ObjectAlternatives must still fail closed
        let gy_alt = TargetRequirement::ObjectAlternatives {
            predicates: vec![ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }],
        };
        assert!(lower_destroy(&ctx, as_map(&d_alt), &[gy_alt], &mut derivs).is_err());

        // Dynamic scalar mana_value_filter (Ratchet Bomb / Wave of Terror shape) stays closed
        let dynamic_da = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "mana_value_filter": {
                    "comparison": "equal",
                    "schema_version": 1,
                    "value": {
                        "kind": "scalar_effect_amount",
                        "origin": "source_characteristic",
                        "counter_name": "charge",
                        "coefficient": 1,
                        "schema_version": 2,
                    },
                },
                "query": { "zones": ["battlefield"], "excluded_types": ["land"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&dynamic_da), &[], &mut derivs).is_err());

        // Bounce conditional draw / artifact counter & exile_all Mass Polymorph / airbend stay closed
        assert!(lower_bounce(
            &ctx,
            as_map(&json!({ "op": "bounce", "card": "$target.0", "return_draw_if_controlled_version": 1 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
        assert!(lower_bounce(
            &ctx,
            as_map(&json!({ "op": "bounce", "card": "$target.0", "return_artifact_counter_version": 1 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
        assert!(
            lower_exile_all(
                &ctx,
                as_map(&json!({ "op": "exile_all", "controlled_exile_creature_reveal": 1 })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        assert!(lower_exile_all(
            &ctx,
            as_map(&json!({ "op": "exile_all", "cards": "$targets", "airbend_selected_permanents": 4 })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .is_err());
    }

    #[test]
    fn wave7r_destroy_all_actor_relation_and_adjacent_rejects() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // ACCEPT: destroy_all with controller_relation: "actor" (Calming Verse shape)
        let da_actor = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "actor",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["enchantment"] },
            },
        });
        match lower_destroy_all(&ctx, as_map(&da_actor), &[], &mut derivs).unwrap() {
            Operation::DestructionBatch {
                batch:
                    DestructionBatch {
                        recipients: RecipientRef::Battlefield { predicate },
                        regeneration: RegenerationPolicy::Allowed,
                    },
            } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Enchantment]);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // REJECT: destroy_all with target_player / non-null target_controller (Primeval Light / Ajani Vengeant)
        let da_target_player = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "target_player",
                "target_controller": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["enchantment"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_target_player), &[], &mut derivs).is_err());

        // REJECT: destroy_all with kicked_entry_destruction (Desolation Angel / Desolation Giant)
        let da_kicked = json!({
            "op": "destroy_all",
            "source": "$source",
            "kicked_entry_destruction": 1,
            "set": {
                "controller_relation": "actor",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["land"] },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_kicked), &[], &mut derivs).is_err());

        // REJECT: exile_all airbend_other_creatures (Avatar's Wrath)
        assert!(
            lower_exile_all(
                &ctx,
                as_map(&json!({ "op": "exile_all", "airbend_other_creatures": 1 })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // REJECT: move_public_zone_set seat_relation: "target_players" (Stonespeaker Crystal)
        let mpzs_multi = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_players",
                "target_seat": null,
                "exclude_source": false,
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&mpzs_multi), &[], &mut derivs).is_err());

        // REJECT: move_public_zone_set with same_name_target (Echoing Return / Echoing Truth / Sever the Bloodline)
        let mpzs_same_name = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 6,
                "origin": "graveyard",
                "destination": "hand",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "same_name_target": "$target.0",
                "query": { "zones": ["graveyard"] },
            },
        });
        assert!(
            lower_move_public_zone_set(&ctx, as_map(&mpzs_same_name), &[], &mut derivs).is_err()
        );
    }

    #[test]
    fn wave8_move_public_zone_set_counter_absence_gate() {
        let wave_goodbye = json!({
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
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "state_predicate": {
                        "counter_absence": { "counter_name": "+1/+1" },
                    },
                },
            },
        });

        let (rec, prog) = make_ctx_data("resolve", "stack", vec![CAP_COUNTER_ABSENCE], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // ACCEPT: Wave Goodbye shape lowers to Filtered (not preset BattlefieldCreaturesToHand)
        match lower_move_public_zone_set(&ctx, as_map(&wave_goodbye), &[], &mut derivs).unwrap() {
            Operation::MovePublicZoneSet {
                selection:
                    PublicZoneSelection::Filtered {
                        origin: Zone::Battlefield,
                        destination: Zone::Hand,
                        axis: PublicZoneRelationAxis::Controller,
                        scope: PublicZoneSeatScope::Any,
                        exclude_source: false,
                        predicate,
                        ..
                    },
            } => {
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert_eq!(predicate.counter_absence.as_deref(), Some("+1/+1"));
                assert!(predicate.state_predicate.is_none());
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // REJECT: missing capability `state_query.permanent.counter_absence`
        let (rec_no_cap, prog_no_cap) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base_no_cap = LoweringContext::new(&rec_no_cap, &prog_no_cap, 6);
        let ctx_no_cap = base_no_cap
            .for_ability(&prog_no_cap.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_move_public_zone_set(&ctx_no_cap, as_map(&wave_goodbye), &[], &mut derivs)
                .is_err()
        );

        // REJECT: schema_version < 6
        let base_sv5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_sv5 = base_sv5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_move_public_zone_set(&ctx_sv5, as_map(&wave_goodbye), &[], &mut derivs).is_err()
        );

        // REJECT: counter_absence on graveyard origin
        let gy_counter_abs = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "query": {
                    "zones": ["graveyard"],
                    "state_predicate": {
                        "counter_absence": { "counter_name": "+1/+1" },
                    },
                },
            },
        });
        assert!(
            lower_move_public_zone_set(&ctx, as_map(&gy_counter_abs), &[], &mut derivs).is_err()
        );
    }

    #[test]
    fn wave8m_w8_hooks_validate_and_fail_closed_cleanly() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // w8_inst_destroy_regen::parse_destroy_spec: event-bound ref fails closed naming RecipientRef gap
        let event_destroy = json!({
            "op": "destroy",
            "card": "$event.damaged_permanent",
            "regeneration_prohibited": true,
        });
        let err_event = lower_destroy(&ctx, as_map(&event_destroy), &[], &mut derivs).unwrap_err();
        assert!(err_event.message.contains("RecipientRef"));

        // w8_inst_destroy_regen::parse_destroy_spec: source_attachment lowers to DestroySourceAttachment
        let attach_destroy = json!({
            "op": "destroy",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
            },
        });
        assert_eq!(
            lower_destroy(&ctx, as_map(&attach_destroy), &[], &mut derivs).unwrap(),
            Operation::DestroySourceAttachment {
                relation: _np_rules_native::game::artifacts::instruction::SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Creature),
            }
        );

        // w8_inst_destroy_regen::parse_destroy_spec: followup fails closed naming DestructionBatch gap
        let fu_destroy = json!({
            "op": "destroy",
            "card": "$target.0",
            "followup": {
                "kind": "destroy_subtype_exile",
                "schema_version": 1,
                "subtype": "demon",
            },
        });
        let err_fu = lower_destroy(
            &ctx,
            as_map(&fu_destroy),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_fu.message.contains("followup"));

        // w8_inst_destroy_regen::parse_destroy_all_spec: followup lowers into DestroyAllWithFollowup
        let da_fu = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_any": ["artifact", "enchantment"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": { "controller_relation": "any" },
                "effect": { "op": "life", "delta": 2, "player": "$controller" },
            },
        });
        assert_eq!(
            lower_destroy_all(&ctx, as_map(&da_fu), &[], &mut derivs).unwrap(),
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Artifact, CardType::Enchantment],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
                followup: DestroyAllFollowup::GainLifePerDestroyed { multiplier: 2 },
            }
        );

        let da_fu_draw = json!({
            "op": "destroy_all",
            "source": "$source",
            "regeneration_prohibited": true,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": { "controller_relation": "any" },
                "effect": { "op": "draw", "count": 1, "player": "$controller", "private": true },
            },
        });
        assert!(matches!(
            lower_destroy_all(&ctx, as_map(&da_fu_draw), &[], &mut derivs).unwrap(),
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch { regeneration: RegenerationPolicy::Prohibited, .. },
                followup: DestroyAllFollowup::DrawPerDestroyed { amount: 1 },
            }
        ));

        let da_fu_bad_life = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": { "zones": ["battlefield"] }
            },
            "followup": {
                "schema_version": 1,
                "scope": { "controller_relation": "any" },
                "effect": { "op": "life", "delta": -1, "player": "$controller" },
            },
        });
        assert!(lower_destroy_all(&ctx, as_map(&da_fu_bad_life), &[], &mut derivs).is_err());

        for (sv, kind, expected) in [
            (3, "destroyed_permanent_black_green_allocation", DestroyAllFollowup::CullingRitualMana),
            (6, "affected_artifact_controller_mana_value_life", DestroyAllFollowup::SeedsOfInnocenceLife),
            (8, "destroyed_creatures_controller_life_loss", DestroyAllFollowup::DeadlyTempestLifeLoss),
            (9, "return_committed_black_zombie_exile_spell", DestroyAllFollowup::NecromanticSelectionReturn),
        ] {
            let node = json!({
                "op": "destroy_all",
                "source": "$source",
                "set": {
                    "controller_relation": "any",
                    "target_controller": null,
                    "exclude_source": false,
                    "query": { "zones": ["battlefield"] }
                },
                "followup": {
                    "schema_version": sv,
                    "scope": { "controller_relation": "any" },
                    "effect": { "kind": kind },
                },
            });
            match lower_destroy_all(&ctx, as_map(&node), &[], &mut derivs).unwrap() {
                Operation::DestroyAllWithFollowup { followup, .. } => assert_eq!(followup, expected),
                other => panic!("expected DestroyAllWithFollowup, got {other:?}"),
            }
        }

        // w8_power_damage_ext::parse_public_zone_battlefield_set_v6: sv=78 and sv=3 fail closed cleanly
        let sv78 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 78,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "cast_spell_names": "$context.cast_name_graveyard_return",
                "query": {},
            },
        });
        let err_sv78 =
            lower_move_public_zone_set(&ctx, as_map(&sv78), &[], &mut derivs).unwrap_err();
        assert!(err_sv78.message.contains("cast_spell_names"));

        let sv3 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "query": {},
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv3), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Battlefield,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    battlefield_controller: None,
                    battlefield_tapped: false,
                    ..
                },
            }
        ));

        let sv3_actor_tapped = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "any",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "actor",
                "battlefield_tapped": true,
                "query": { "zones": ["graveyard"], "types_all": ["creature"] },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&sv3_actor_tapped), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Battlefield,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Any,
                    exclude_source: false,
                    battlefield_controller: Some(RecipientRef::Controller),
                    battlefield_tapped: true,
                    ..
                },
            }
        ));

        let sv3_bad_origin = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "battlefield",
                "destination": "battlefield",
                "relation_axis": "controller",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv3_bad_origin), &[], &mut derivs).is_err());

        let sv3_bad_ctrl = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 3,
                "origin": "graveyard",
                "destination": "battlefield",
                "relation_axis": "owner",
                "seat_relation": "actor",
                "target_seat": null,
                "exclude_source": false,
                "battlefield_controller": "opponents",
                "battlefield_tapped": false,
                "query": {},
            },
        });
        assert!(lower_move_public_zone_set(&ctx, as_map(&sv3_bad_ctrl), &[], &mut derivs).is_err());
    }

    #[test]
    fn wave9_move_public_zone_set_sv20_command_return() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // ACCEPT: sv=20 battlefield -> command for target player's commanders (Leadership Vacuum shape)
        let sv20 = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 20,
                "origin": "battlefield",
                "destination": "command",
                "relation_axis": "controller",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "commander": true },
            },
        });
        match lower_move_public_zone_set(
            &ctx,
            as_map(&sv20),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap()
        {
            Operation::MovePublicZoneSet {
                selection:
                    PublicZoneSelection::Filtered {
                        origin: Zone::Battlefield,
                        destination: Zone::Command,
                        axis: PublicZoneRelationAxis::Controller,
                        scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                        exclude_source: false,
                        predicate,
                        ..
                    },
            } => {
                assert_eq!(predicate.commander, Some(true));
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // REJECT: sv=20 with non-command destination
        let sv20_hand = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 20,
                "origin": "battlefield",
                "destination": "hand",
                "relation_axis": "controller",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "commander": true },
            },
        });
        assert!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&sv20_hand),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );

        // REJECT: sv=20 command destination without predicate.commander == true
        let sv20_no_cmd = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 20,
                "origin": "battlefield",
                "destination": "command",
                "relation_axis": "controller",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"] },
            },
        });
        assert!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&sv20_no_cmd),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .is_err()
        );
    }
}
