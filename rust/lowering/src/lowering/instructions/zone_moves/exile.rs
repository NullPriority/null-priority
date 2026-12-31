//! Closed lowering helpers for `exile`, `exile_all`, and `move_public_zone_set`
//! (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection, RecipientRef,
};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, is_spell_source,
    require_allowed_keys_in_op as require_allowed_keys,
    require_exact_keys_for_op as require_exact_keys, str_field,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::public_count::PublicZoneDestination;

use super::destruction::{
    CAP_COUNTER_ABSENCE, is_battlefield_object_target, is_event_zone, is_graveyard_target,
    is_source_binding, parse_target_slots_binding, req_str, require_target_slot,
};

const CAP_EXILE_EFFECT: &str = "permanent.exile.effect";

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

pub(crate) fn lower_filtered_set_spec(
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
            crate::lowering::quantities::public_count::parse_public_zone_battlefield_set_v6(ctx.schema_version, set)?;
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

/// Closed lowerer for `"exile"`.
///
/// - `card == "$target.0"` (battlefield permanent or graveyard target) -> `Operation::Exile { target: 0 }`.
/// - `cards == "$targets"` (1..=N battlefield/graveyard targets) -> `Operation::ExileTargets { targets }`.
/// - Fails closed on imprint, linked-exile-play, self-death reflexive, hit-counter, or `$source` exile.
pub(crate) fn lower_exile(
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
pub(crate) fn lower_exile_all(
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
pub(crate) fn lower_move_public_zone_set(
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


#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use _np_rules_native::game::state::LibraryPosition;
    use super::super::bounce::{lower_bounce, lower_return_to_hand};
    use super::super::destruction::{
        lower_destroy, lower_destroy_all,
        tests::{as_map, make_ctx_data},
    };
    use super::super::tuck::lower_tuck;
    use serde_json::json;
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
