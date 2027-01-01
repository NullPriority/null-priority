//! Closed lowering helpers for `exile`, `exile_all`, and `move_public_zone_set`
//! (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneRelationAxis,
    PublicZoneSeatScope, PublicZoneSelection, RecipientRef,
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

pub(crate) fn uses_airbend_target_group(effects: &[Value]) -> bool {
    matches!(effects, [effect] if effect.get("op").and_then(Value::as_str) == Some("exile_all")
        && matches!(effect.get("airbend_selected_permanents").and_then(Value::as_u64), Some(1 | 2)))
}

pub(crate) fn lower_airbend_groups(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    super::airbend::lower(ctx, effect, targets, groups)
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
            if let Some(binding) = target_seat.and_then(Value::as_str) {
                let (slot, target) = require_target_slot(binding, targets, op)?;
                if !is_player_target(target) {
                    return Err(err(format!(
                        "`{op}` seat_relation `target_player` requires a player target in slot {slot}"
                    )));
                }
                Ok(PublicZoneSeatScope::TargetPlayer { slot })
            } else if let Some(obj) = target_seat.and_then(Value::as_object) {
                require_exact_keys(
                    obj,
                    &["index", "kind", "schema_version"],
                    "move_public_zone_set.set.target_seat",
                )?;
                if obj.get("kind").and_then(Value::as_str) != Some("target_owner_information")
                    || obj.get("schema_version").and_then(Value::as_u64) != Some(1)
                {
                    return Err(err(format!(
                        "`{op}` object `target_seat` only supports `target_owner_information` v1"
                    )));
                }
                let index = obj
                    .get("index")
                    .and_then(Value::as_u64)
                    .and_then(|v| u8::try_from(v).ok())
                    .ok_or_else(|| {
                        err(format!(
                            "`{op}` `target_owner_information` requires integer `index`"
                        ))
                    })?;
                let target = targets.get(usize::from(index)).ok_or_else(|| {
                    err(format!(
                        "`{op}` `target_owner_information` slot {index} out of bounds"
                    ))
                })?;
                if !is_graveyard_target(target) && !is_battlefield_object_target(target) {
                    return Err(err(format!(
                        "`{op}` `target_owner_information` requires an object target in slot {index}"
                    )));
                }
                Ok(PublicZoneSeatScope::TargetOwner { slot: index })
            } else {
                Err(err(format!(
                    "`{op}` seat_relation `target_player` requires string or `target_owner_information` `target_seat`"
                )))
            }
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
    if map.get("linked_exile_play").and_then(|mark| mark.get("mode")).and_then(Value::as_str)
        == Some("entry_own_graveyard_permanent_play")
    {
        return lower_exile_own_graveyard_permanent_for_play(ctx, map, targets);
    }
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

fn lower_exile_own_graveyard_permanent_for_play(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let invalid = || err("graveyard play permission requires its exact self-entry target and linked marker");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let marker = map.get("linked_exile_play").ok_or_else(invalid)?;
    let binding = marker.get("binding_id").and_then(Value::as_str).ok_or_else(invalid)?;
    let Some(hash) = binding.strip_prefix("ability-exile:") else { return Err(invalid()); };
    if ctx.schema_version < 6 || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || ability.event_condition.as_ref().is_some_and(|raw| !raw.is_null())
        || !ability.modes.is_empty() || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !matches!(ability.effects.as_slice(), [only] if only.as_object() == Some(map))
        || !matches!(targets, [target] if target.is_own_graveyard_permanent_card())
        || hash.len() != 24 || !hash.bytes().all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
        || !["target.revalidate_resolution", "trigger.placement.apnap", "zone.change.destination_replacement",
            "zone.exile.linked_ability_pair", "zone.exile.linked_landfall_play"].iter().all(|cap| ctx.has_capability(cap))
        || serde_json::json!({"op":"exile", "card":"$target.0", "linked_exile_play":{
            "schema_version":1, "binding_id":binding, "mode":"entry_own_graveyard_permanent_play"
        }}).as_object() != Some(map)
    {
        return Err(invalid());
    }
    Ok(Operation::ExileOwnGraveyardPermanentForPlay)
}

/// A fixed token depends on the exiled card's type, never the activation source.
/// Copy results and committed-only predicates need different receipt semantics.
/// Exile the live source and still-legal declared attacker in one zone-change batch.
pub(crate) fn lower_exile_source_with_attacker(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const CLAUSE: &str = "{1}{R}{G}, {T}: Exile this creature and target creature without flying that's attacking you.";
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(err("source and attacker exile requires a verified ability and face"));
    };
    let line = ability.source_line().ok_or_else(|| err("source and attacker exile is missing its source line"))?;
    let printed = line.checked_sub(1)
        .and_then(|index| ctx.record.oracle_text.lines().nth(index as usize));
    let expected = serde_json::json!({
        "op":"exile_self_and_nonflying_attacker",
        "exile_self_and_nonflying_attacker_version":1,
        "exile_self_and_nonflying_attacker":{"source":"$source.zone_object","target":"$target.0"}
    });
    let target_schema = serde_json::json!({
        "combat_state":"attacking_actor","count":1,"keywords_none":["flying"],
        "types_any":["creature"],"zone":"battlefield"
    });
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.face_id != "front"
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(ability)
        || ability.ability_id != format!("ability:ab{line}")
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || printed != Some(CLAUSE)
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || !ability.modes.is_empty()
        || ability.target_schema.as_ref() != Some(&target_schema)
        || crate::lowering::targets::lower_targets(ctx, &target_schema)?.as_slice() != targets
        || ctx.current_instruction_index != Some(0)
        || expected.as_object() != Some(map)
        || ability.effects.as_slice() != [expected]
        || ![CAP_EXILE_EFFECT, "target.revalidate_resolution", "zone.change.destination_replacement"]
            .into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("source and attacker exile requires its printed price, source and attacker roles"));
    }
    Ok(Operation::ExileSourceWithAttacker)
}

pub(crate) fn lower_exile_public_graveyard_card_for_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "exile_public_graveyard_card_for_token";
    require_exact_keys(map, &["op", "card", "result"], OP)?;
    if ctx.schema_version < 6
        || str_field(map, "op") != Some(OP)
        || str_field(map, "card") != Some("$target.0")
        || !matches!(targets, [target] if is_graveyard_target(target))
        || !is_event_zone(ctx, "activate", "battlefield")
        || ![
            "card.exile.public_graveyard",
            "card.exile.public_graveyard_fixed_creature_token",
            "target.revalidate_resolution",
            "token.creation.fixed_definition",
        ].iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("graveyard token requires a checked single-target battlefield activation"));
    }
    let result = map["result"].as_object().ok_or_else(|| err("expected graveyard token result"))?;
    require_exact_keys(result, &["schema_version", "predicate", "token_effect"], OP)?;
    let token_effect = &result["token_effect"];
    let committed_pest = str_field(result, "predicate") == Some("committed_creature_card")
        && ctx.has_capability("token.creation.typed_ability_definition")
        && token_effect.get("characteristics").is_some_and(|characteristics| {
            characteristics.get("type_line").and_then(Value::as_str) == Some("Token Creature — Pest")
                && characteristics.get("power").and_then(Value::as_str) == Some("1")
                && characteristics.get("toughness").and_then(Value::as_str) == Some("1")
                && characteristics["colors"] == serde_json::json!(["B","G"])
                && characteristics["ability_fragments"].as_array().is_some_and(|fragments| {
                    matches!(fragments.as_slice(), [fragment]
                        if fragment["kind"] == "granted_triggered"
                            && fragment["value"]["schema_version"].as_u64() == Some(1)
                            && fragment["value"]["event"] == "creature.dies.self"
                            && fragment["value"]["label"] == "When this token dies, you gain 1 life.")
                })
        });
    if result["schema_version"].as_u64() != Some(1)
        || (str_field(result, "predicate") != Some("creature_card") && !committed_pest)
        || token_effect.get("quantity").and_then(Value::as_u64) != Some(1)
        || token_effect.get("characteristics").and_then(|v| v.get("activated_ability_profile")).is_some()
    {
        return Err(err("expected a single fixed creature token for a creature card"));
    }
    exile_creature_token_sequence(ctx, token_effect, derivatives)
}

pub(super) fn exile_creature_token_sequence(
    ctx: &LoweringContext<'_>,
    token_effect: &Value,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::tokens::{lower_fixed_token, register_token};
    use _np_rules_native::game::artifacts::instruction_path::{EffectCondition, InstructionBranch};

    let child = ctx.with_instruction_child(InstructionBranch::Sequence, 1)
        .with_instruction_child(InstructionBranch::Then, 0);
    if child.instruction_child_depth != ctx.instruction_child_depth + 2 {
        return Err(err("graveyard token exceeds the supported derivative path depth"));
    }
    let definition = lower_fixed_token(&child, token_effect)?;
    let token = register_token(derivatives, definition);
    Ok(Operation::Sequence {
        body: vec![
            Operation::Exile { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZoneCardType {
                    slot: 0,
                    origin: Zone::Graveyard,
                    card_type: CardType::Creature,
                },
                then_body: vec![Operation::CreateToken {
                    token,
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
                else_body: Vec::new(),
            },
        ],
    })
}

/// Closed lowerer for `"exile_all"`.
///
/// Supports:
/// - `cards == "$targets"` -> `Operation::ExileTargets { targets }`.
/// - Closed `set` descriptor with `origin: battlefield | graveyard` and `destination: exile`
///   -> `Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered { .. } }`.
/// Fails closed on `paid_power_max`, `paid_mana_below`, airbend, owner-cast exile, and
/// arbitrary `filter` TargetGroup shapes lacking a closed `PublicZoneSelection` mapping.
fn lower_revealed_threshold_exile(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::CardType;
    let ability = ctx.current_ability.ok_or_else(|| err("revealed threshold exile lacks its spell"))?;
    if ctx.schema_version < 6 || !crate::lowering::context::is_spell_source(ctx)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || !ability.has_capability("casting.additional_cost.fixed_reveal")
        || !ability.has_capability("zone.exile.paid_colorless_reveal")
        || ability.cost_schema.as_ref() != Some(&serde_json::json!({"additional_costs":[
            {"kind":"reveal_from_hand","card_type":"creature","schema_version":3,"colorless":true}
        ]}))
    {
        return Err(err("threshold exile requires a single exact colorless creature reveal"));
    }
    let raw = |stat| serde_json::json!({"kind":"scalar_effect_amount","schema_version":17,
        "origin":"paid_revealed_creature_characteristic","characteristic":stat,
        "binding_id":null,"coefficient":1,"history_fact":null});
    if map.contains_key("paid_mana_below") {
        require_exact_keys(map, &["op", "paid_mana_below"], "reveal threshold exile")?;
        if targets.is_empty() && ability.target_schema.is_none() && map["paid_mana_below"] == raw("mana_value") {
            return Ok(Operation::ExileBelowRevealedManaValue);
        }
    } else {
        require_exact_keys(map, &["op", "card", "paid_power_max"], "reveal threshold exile")?;
        let creature = matches!(targets, [TargetRequirement::Creature])
            || matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield]
                    && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]));
        if creature && map["card"] == "$target.0" && map["paid_power_max"] == raw("power")
            && ability.has_capability("target.revalidate_resolution")
        {
            return Ok(Operation::ExileTargetUpToRevealedPower);
        }
    }
    Err(err("revealed exile amount or target does not match its authored threshold"))
}

pub(crate) fn lower_exile_all(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("airbend_selected_permanents") {
        return super::airbend::lower(ctx, &Value::Object(map.clone()), targets, &[]);
    }
    if map.contains_key("paid_power_max") || map.contains_key("paid_mana_below") {
        return lower_revealed_threshold_exile(ctx, map, targets);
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
/// Fails closed on unknown mixed exile scopes, `command`, `battlefield`, `target_players`,
/// `same_name_target`, `graveyard_power`, `announced_mana_value_max`, and unknown fields.
pub(crate) fn lower_move_public_zone_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`move_public_zone_set` requires schema_version >= 6"));
    }
    require_allowed_keys(
        map,
        &["op", "set", "source", "followup"],
        "move_public_zone_set",
    )?;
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
        return super::mixed_exile::lower(ctx, map, set, targets);
    }
    let selection = lower_filtered_set_spec(ctx, set, targets, None, "move_public_zone_set")?;
    if let Some(followup_value) = map.get("followup") {
        let followup =
            lower_public_zone_followup(ctx, &selection, followup_value, derivatives)?;
        return Ok(Operation::MovePublicZoneSetWithFollowup {
            selection,
            followup,
        });
    }
    Ok(Operation::MovePublicZoneSet { selection })
}

fn lower_public_zone_followup(
    ctx: &LoweringContext<'_>,
    selection: &PublicZoneSelection,
    followup_value: &Value,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<PublicZoneFollowup> {
    let fu = followup_value
        .as_object()
        .ok_or_else(|| err("`move_public_zone_set` `followup` must be an object"))?;
    require_exact_keys(
        fu,
        &["schema_version", "query", "effect"],
        "move_public_zone_set.followup",
    )?;
    let fu_sv = fu
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("`move_public_zone_set.followup` requires integer `schema_version`"))?;
    let effect_value = fu
        .get("effect")
        .ok_or_else(|| err("`move_public_zone_set.followup` requires field `effect`"))?;
    let effect = effect_value
        .as_object()
        .ok_or_else(|| err("`move_public_zone_set.followup` `effect` must be an object"))?;

    if fu_sv == 2 || fu_sv == 3 || fu_sv == 4 {
        let kind = effect
            .get("kind")
            .or_else(|| effect.get("op"))
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        return Err(err(format!(
            "`move_public_zone_set` followup schema_version={fu_sv} (`{kind}`) has no native PublicZoneFollowupAction variant"
        )));
    }
    if !matches!(
        selection,
        PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            exclude_source: false,
            ..
        }
    ) {
        return Err(err(
            "`move_public_zone_set` followup requires filtered graveyard-to-exile owner selection",
        ));
    }

    let action = match (fu_sv, effect.get("op").and_then(Value::as_str)) {
        (1, Some("life")) => {
            require_exact_keys(
                effect,
                &["op", "delta", "player"],
                "move_public_zone_set.followup.effect",
            )?;
            if str_field(effect, "player") != Some("$controller") {
                return Err(err(
                    "`move_public_zone_set` life followup requires `player: \"$controller\"`",
                ));
            }
            let amount_per_card = effect
                .get("delta")
                .and_then(Value::as_u64)
                .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
                .ok_or_else(|| {
                    err("`move_public_zone_set` life followup requires positive u32 `delta`")
                })?;
            PublicZoneFollowupAction::GainLifePerCard { amount_per_card }
        }
        (1, Some("place_counters")) => {
            require_exact_keys(
                effect,
                &["op", "amount", "card", "counter", "source"],
                "move_public_zone_set.followup.effect",
            )?;
            if str_field(effect, "card") != Some("$source.zone_object")
                || !str_field(effect, "source").is_some_and(is_source_binding)
            {
                return Err(err(
                    "`move_public_zone_set` place_counters followup requires `card: \"$source.zone_object\"` and source binding",
                ));
            }
            let amount_per_card = effect
                .get("amount")
                .and_then(Value::as_u64)
                .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
                .ok_or_else(|| {
                    err("`move_public_zone_set` place_counters followup requires positive u32 `amount`")
                })?;
            let counter_raw = req_str(effect, "counter", "move_public_zone_set.followup.effect")?;
            let counter =
                crate::lowering::quantities::lower_counter_kind(counter_raw, ctx.schema_version)?;
            PublicZoneFollowupAction::AddSourceCountersPerCard {
                counter,
                amount_per_card,
            }
        }
        (1, Some("create_token")) => {
            if str_field(effect, "controller") != Some("$controller") {
                return Err(err(
                    "`move_public_zone_set` create_token followup requires `controller: \"$controller\"`",
                ));
            }
            let quantity_per_card = effect
                .get("quantity")
                .and_then(Value::as_u64)
                .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
                .ok_or_else(|| {
                    err("`move_public_zone_set` create_token followup requires positive u32 `quantity`")
                })?;
            if quantity_per_card != 1 {
                return Err(err(
                    "`move_public_zone_set` create_token followup currently requires `quantity: 1`",
                ));
            }
            let token_def = crate::lowering::tokens::lower_fixed_token(ctx, effect_value)?;
            let token = crate::lowering::tokens::register_token(derivatives, token_def);
            PublicZoneFollowupAction::CreateTokenPerCard {
                token,
                quantity_per_card,
            }
        }
        (5, Some("lose_life_each_opponent")) => {
            require_exact_keys(
                effect,
                &["op", "amount"],
                "move_public_zone_set.followup.effect",
            )?;
            let amount_per_card = effect
                .get("amount")
                .and_then(Value::as_u64)
                .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
                .ok_or_else(|| {
                    err("`move_public_zone_set` lose_life_each_opponent followup requires positive u32 `amount`")
                })?;
            PublicZoneFollowupAction::LoseLifeEachOpponentPerCard { amount_per_card }
        }
        (other_sv, other_op) => {
            return Err(err(format!(
                "`move_public_zone_set` followup schema_version={other_sv} effect={other_op:?} is unsupported"
            )));
        }
    };

    let query = fu
        .get("query")
        .ok_or_else(|| err("`move_public_zone_set.followup` requires field `query`"))?;
    let predicate = lower_object_predicate_ext(
        query,
        Some(&[Zone::Graveyard]),
        None,
        Some(false),
        ctx.schema_version,
        false,
        false,
        false,
    )?;

    Ok(PublicZoneFollowup { predicate, action })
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
    fn graveyard_token_checks_departure_type_before_creating_one_derivative() {
        use _np_rules_native::game::artifacts::instruction_path::{EffectCondition, InstructionBranch};
        let effect = json!({
            "op":"exile_public_graveyard_card_for_token", "card":"$target.0",
            "result":{"predicate":"creature_card","schema_version":1,"token_effect":{
                "op":"create_token","controller":"$controller","quantity":1,"name":"Human Soldier Token",
                "characteristics":{"colors":["W"],"literal_token_name_version":1,
                    "power":"1","toughness":"1","type_line":"Token Creature — Human Soldier"}
            }}
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![
            "card.exile.public_graveyard", "card.exile.public_graveyard_fixed_creature_token",
            "target.revalidate_resolution", "token.creation.fixed_definition",
        ], vec![effect.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let targets = [TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..ObjectPredicate::default() },
            maximum_mana_value: None,
        }];
        let mut derivatives = Vec::new();
        let op = crate::lowering::instructions::lower_instruction_with_derivatives(
            &ctx, &effect, &targets, &mut derivatives,
        ).unwrap();
        assert_eq!(derivatives.len(), 1);
        let expected_path = ctx.instruction_path().unwrap()
            .child(InstructionBranch::Sequence, 1).unwrap()
            .child(InstructionBranch::Then, 0).unwrap();
        assert_eq!(derivatives[0].instruction_path.as_ref(), Some(&expected_path));
        assert_eq!(op, Operation::Sequence { body: vec![
            Operation::Exile { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZoneCardType {
                    slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
                },
                then_body: vec![Operation::CreateToken {
                    token: derivatives[0].id.clone(), count: 1, recipient: None,
                    tapped: false, attacking: false, cleanup: None,
                }],
                else_body: vec![],
            },
        ]});
        let mut rejected = Vec::new();
        for (pointer, value) in [
            ("/card", json!("$target.1")),
            ("/result/predicate", json!("committed_creature_card")),
            ("/result/schema_version", json!(2)),
            ("/result/token_effect/quantity", json!(2)),
            ("/result/token_effect/controller", json!("$target.0")),
        ] {
            let mut bad = effect.clone();
            *bad.pointer_mut(pointer).unwrap() = value;
            assert!(lower_exile_public_graveyard_card_for_token(
                &ctx, as_map(&bad), &targets, &mut rejected,
            ).is_err());
        }
        assert!(lower_exile_public_graveyard_card_for_token(
            &ctx, as_map(&effect), &[TargetRequirement::Creature], &mut rejected,
        ).is_err());
        assert!(rejected.is_empty());
    }

    #[test]
    fn exile_source_and_attacker_binds_the_printed_target_role() {
        let effect = json!({
            "op":"exile_self_and_nonflying_attacker",
            "exile_self_and_nonflying_attacker_version":1,
            "exile_self_and_nonflying_attacker":{"source":"$source.zone_object","target":"$target.0"}
        });
        let (mut rec, mut prog) = make_ctx_data("activate", "battlefield", vec![
            CAP_EXILE_EFFECT, "target.revalidate_resolution", "zone.change.destination_replacement",
        ], vec![effect.clone()]);
        rec.oracle_text = "{1}{R}{G}, {T}: Exile this creature and target creature without flying that's attacking you.".into();
        prog.faces[0].oracle_text = rec.oracle_text.clone();
        let ability = &mut prog.abilities[0];
        ability.ability_id = "ability:ab1".into();
        ability.key = format!("{}:{}", rec.oracle_id, ability.ability_id);
        ability.provenance = json!({"source_span":{"line":1}});
        ability.target_schema = Some(json!({
            "combat_state":"attacking_actor","count":1,"keywords_none":["flying"],
            "types_any":["creature"],"zone":"battlefield"
        }));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let targets = crate::lowering::targets::lower_targets(
            &ctx, prog.abilities[0].target_schema.as_ref().unwrap(),
        ).unwrap();
        let lower = |op: &Value, requirements: &[TargetRequirement]| {
            crate::lowering::instructions::lower_instruction_with_derivatives(
                &ctx, op, requirements, &mut Vec::new(),
            )
        };
        let op = lower(&effect, &targets).unwrap();
        assert_eq!(op, Operation::ExileSourceWithAttacker);
        assert_eq!(op.target_slot(), Some(0));
        assert!(lower(&effect, &[TargetRequirement::Creature]).is_err());
        let mut bad_target = effect.clone();
        bad_target["exile_self_and_nonflying_attacker"]["target"] = json!("$target.1");
        assert!(lower(&bad_target, &targets).is_err());
        let mut bad_source = effect;
        bad_source["exile_self_and_nonflying_attacker"]["source"] = json!("$target.0");
        assert!(lower(&bad_source, &targets).is_err());
    }

    #[test]
    fn owner_permission_modes_never_become_plain_exile() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![CAP_EXILE_EFFECT], vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivatives = Vec::new();
        let mut effect = json!({"op":"exile_all", "cards":"$targets"});
        let targets = [TargetRequirement::Creature];
        assert_eq!(lower_exile_all(&ctx, as_map(&effect), &targets, &mut derivatives).unwrap(),
            Operation::ExileTargets { targets: vec![0] });
        for mode in [1, 2, 3, 4, 6, 7] {
            effect["airbend_selected_permanents"] = json!(mode);
            assert!(lower_exile_all(&ctx, as_map(&effect), &targets, &mut derivatives).is_err());
        }
        assert!(derivatives.is_empty());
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

    #[test]
    fn wave7_move_public_zone_set_followup_and_target_owner() {
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec!["token.creation.fixed_definition"],
            vec![],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Grey Host Reinforcements / Malanthrope: place_counters per exiled creature card.
        let grey_host = json!({
            "op": "move_public_zone_set",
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
            "followup": {
                "schema_version": 1,
                "query": { "zones": ["graveyard"], "token": false, "types_all": ["creature"] },
                "effect": {
                    "op": "place_counters",
                    "card": "$source.zone_object",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&grey_host),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSetWithFollowup {
                followup: PublicZoneFollowup {
                    action: PublicZoneFollowupAction::AddSourceCountersPerCard {
                        amount_per_card: 1,
                        ..
                    },
                    ..
                },
                ..
            }
        ));

        // Crypt Incursion: gain 3 life per exiled card.
        let crypt_incursion = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["graveyard"], "token": false, "types_all": ["creature"] },
            },
            "followup": {
                "schema_version": 1,
                "query": { "zones": ["graveyard"], "token": false },
                "effect": { "op": "life", "delta": 3, "player": "$controller" },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&crypt_incursion),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSetWithFollowup {
                followup: PublicZoneFollowup {
                    action: PublicZoneFollowupAction::GainLifePerCard { amount_per_card: 3 },
                    ..
                },
                ..
            }
        ));

        // Sins of the Father: sv=5 lose_life_each_opponent per exiled creature card.
        let sins = json!({
            "op": "move_public_zone_set",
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
            "followup": {
                "schema_version": 5,
                "query": { "zones": ["graveyard"], "token": false, "types_all": ["creature"] },
                "effect": { "op": "lose_life_each_opponent", "amount": 1 },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&sins),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSetWithFollowup {
                followup: PublicZoneFollowup {
                    action: PublicZoneFollowupAction::LoseLifeEachOpponentPerCard {
                        amount_per_card: 1,
                    },
                    ..
                },
                ..
            }
        ));

        // Canoptek Scarab Swarm: create_token per exiled artifact/land card.
        let scarab = json!({
            "op": "move_public_zone_set",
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
            "followup": {
                "schema_version": 1,
                "query": { "zones": ["graveyard"], "token": false, "types_any": ["artifact", "land"] },
                "effect": {
                    "op": "create_token",
                    "controller": "$controller",
                    "quantity": 1,
                    "name": "Insect Token",
                    "characteristics": {
                        "colors": [],
                        "keywords": ["Flying"],
                        "literal_token_name_version": 1,
                        "power": "1",
                        "toughness": "1",
                        "type_line": "Token Artifact Creature — Insect",
                    },
                },
            },
        });
        assert!(matches!(
            lower_move_public_zone_set(
                &ctx,
                as_map(&scarab),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap(),
            Operation::MovePublicZoneSetWithFollowup {
                followup: PublicZoneFollowup {
                    action: PublicZoneFollowupAction::CreateTokenPerCard {
                        quantity_per_card: 1,
                        ..
                    },
                    ..
                },
                ..
            }
        ));

        // Nurgle's Conscription: target_owner_information v1 descriptor.
        let nurgle = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "graveyard",
                "destination": "exile",
                "relation_axis": "owner",
                "seat_relation": "target_player",
                "target_seat": { "index": 0, "kind": "target_owner_information", "schema_version": 1 },
                "exclude_source": false,
                "query": { "zones": ["graveyard"] },
            },
        });
        let gy_target = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        assert!(matches!(
            lower_move_public_zone_set(&ctx, as_map(&nurgle), &[gy_target], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    scope: PublicZoneSeatScope::TargetOwner { slot: 0 },
                    ..
                },
            }
        ));

        // Honest fail-closed: Settle the Wreckage sv=2 basic land search followup.
        let settle = json!({
            "op": "move_public_zone_set",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "origin": "battlefield",
                "destination": "exile",
                "relation_axis": "controller",
                "seat_relation": "target_player",
                "target_seat": "$target.0",
                "exclude_source": false,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
            },
            "followup": {
                "schema_version": 2,
                "query": { "zones": ["battlefield"], "types_all": ["creature"] },
                "effect": { "kind": "affected_player_basic_land_search" },
            },
        });
        let settle_err = lower_move_public_zone_set(
            &ctx,
            as_map(&settle),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err();
        assert!(settle_err.message.contains("affected_player_basic_land_search"));
    }
}
