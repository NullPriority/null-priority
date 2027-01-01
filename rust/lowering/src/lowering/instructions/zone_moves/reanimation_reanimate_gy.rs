//! Reanimation lowering handlers extracted verbatim from `w9_reanimate_gy.rs`.

#[path = "reanimated_forms.rs"]
mod reanimated_forms;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{EntryCounterOperand, Operation};
use _np_rules_native::game::artifacts::{
    AttachmentReturnGraveyardScope, AttachmentReturnTiming, CardType, ReanimateDelayedDeparture,
    ReanimateDeparture, ReanimateEndStep, ReanimateFollowup, ReanimateHasteDuration,
    ReanimateReturnController, ReanimateSubtypeBonusTokens, ReanimateTransformOverride,
    TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, card_type_from_name, err, is_spell_source, keyword_from_name,
};
use crate::lowering::quantities::lower_counter_kind;
// [refactor] split from w8_reanimate_ext

pub(crate) const CAP_REANIMATE_FIXED_TARGET: &str = "zone.reanimate.fixed_target";
const CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS: &str = "zone.reanimate.conditional_entry_counters";
const CAP_REANIMATE_ENTRY_COUNTERS: &str = "zone.reanimate.entry_counters";

pub(crate) fn require_exact_keys(map: &Map<String, Value>, required: &[&str], op: &str) -> LoweringResult<()> {
    for key in map.keys() {
        if !required.contains(&key.as_str()) {
            let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
            got.sort_unstable();
            return Err(err(format!(
                "`{op}` has unexpected instruction fields: got {got:?}, expected {required:?}"
            )));
        }
    }
    for &key in required {
        if !map.contains_key(key) {
            return Err(err(format!("`{op}` is missing required field `{key}`")));
        }
    }
    Ok(())
}

pub(crate) fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn require_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

pub(crate) fn require_positive_u32(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<u32> {
    let raw = map
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| err(format!("`{op}` requires positive integer field `{key}`")))?;
    if raw == 0 {
        return Err(err(format!("`{op}` field `{key}` must be positive")));
    }
    u32::try_from(raw).map_err(|_| err(format!("`{op}` field `{key}` exceeds u32 range")))
}

fn is_battlefield_admitted_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .is_some_and(|ab| ab.active_zone == "battlefield" && ab.event != "resolve")
}

fn is_owner_zone_activated_source(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ab| {
        matches!(ab.active_zone.as_str(), "hand" | "graveyard") && ab.event == "activate"
    })
}

pub(crate) fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(
        target,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]
    )
}

fn is_non_spell_graveyard_target(target: &TargetRequirement) -> bool {
    let predicate = match target {
        TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard] => {
            predicate
        }
        _ => return false,
    };
    predicate.zones == [Zone::Graveyard]
        && predicate
            .types_all
            .iter()
            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
        && predicate
            .types_any
            .iter()
            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
}

fn parse_card_type_name(name: &str) -> LoweringResult<CardType> {
    card_type_from_name(name).ok_or_else(|| err(format!("unsupported card type `{name}`")))
}

/// Returns the sole unambiguous `CardType` required by a single graveyard target,
/// or `None` if the target accepts multiple or unspecified card types.
fn infer_unambiguous_target_card_type(target: &TargetRequirement) -> Option<CardType> {
    let predicate = match target {
        TargetRequirement::OwnGraveyard { predicate, .. }
        | TargetRequirement::AnyGraveyard { predicate, .. } => predicate,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard] => {
            predicate
        }
        _ => return None,
    };
    if predicate.types_all.len() == 1 {
        return Some(predicate.types_all[0]);
    }
    if predicate.types_all.is_empty() && predicate.types_any.len() == 1 {
        return Some(predicate.types_any[0]);
    }
    None
}

fn convert_departure(d: crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateDeparture) -> ReanimateDeparture {
    match d {
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateDeparture::Exile => ReanimateDeparture::Exile,
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateDeparture::Bounce => ReanimateDeparture::Bounce,
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateDeparture::Sacrifice => ReanimateDeparture::Sacrifice,
    }
}

fn convert_end_step(e: crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateEndStep) -> ReanimateEndStep {
    match e {
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateEndStep::Next => ReanimateEndStep::Next,
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateEndStep::ControllersNext => ReanimateEndStep::ControllersNext,
    }
}

fn convert_haste_duration(
    h: crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateHasteDuration,
) -> ReanimateHasteDuration {
    match h {
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateHasteDuration::ZoneObject => ReanimateHasteDuration::ZoneObject,
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateHasteDuration::UntilEndOfTurn => {
            ReanimateHasteDuration::UntilEndOfTurn
        }
    }
}

fn convert_entry_counter_spec(
    spec: &crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateEntryCounterSpec,
    required_type: CardType,
) -> EntryCounterOperand {
    EntryCounterOperand {
        kind: spec.counter_kind,
        count: spec.amount,
        required_type,
    }
}

fn convert_context_controller(
    c: crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextCardController,
) -> ReanimateReturnController {
    match c {
        crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextCardController::ContextOwner => {
            ReanimateReturnController::ContextOwner
        }
        crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextCardController::Controller => {
            ReanimateReturnController::Controller
        }
    }
}

fn convert_context_entry_counter(
    ec: &crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextEntryCounter,
    required_type: CardType,
) -> Option<EntryCounterOperand> {
    match ec {
        crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextEntryCounter::None => None,
        crate::lowering::instructions::zone_moves::context_return_reanimate_ext::ContextEntryCounter::Named(kind) => Some(EntryCounterOperand {
            kind: *kind,
            count: 1,
            required_type,
        }),
    }
}

fn convert_attachment_scope(
    s: crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnGraveyardScope,
) -> AttachmentReturnGraveyardScope {
    match s {
        crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnGraveyardScope::Any => {
            AttachmentReturnGraveyardScope::Any
        }
        crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnGraveyardScope::Controller => {
            AttachmentReturnGraveyardScope::Controller
        }
    }
}

fn convert_attachment_timing(
    t: crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnTiming,
) -> AttachmentReturnTiming {
    match t {
        crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnTiming::Immediate => AttachmentReturnTiming::Immediate,
        crate::lowering::instructions::zone_moves::reattachment::AttachmentReturnTiming::NextEndStep => {
            AttachmentReturnTiming::NextEndStep
        }
    }
}

fn convert_followup_payload(
    ctx: &LoweringContext<'_>,
    derivatives: &mut Vec<TokenDefinition>,
    payload: &crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload,
    required_entry_type: Option<CardType>,
) -> LoweringResult<ReanimateFollowup> {
    match payload {
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::DelayedDepartureAndHaste {
            departure,
            end_step,
            haste_duration,
            power_boost,
        } => Ok(ReanimateFollowup {
            delayed_departure: Some(ReanimateDelayedDeparture {
                departure: convert_departure(*departure),
                end_step: convert_end_step(*end_step),
                exile_on_leave: false,
            }),
            haste_duration: Some(convert_haste_duration(*haste_duration)),
            power_boost: *power_boost,
            ..ReanimateFollowup::default()
        }),
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::DelayedDepartureWithLeaveExile {
            departure,
            end_step,
            exile_on_leave,
            haste_duration,
            power_boost,
        } => Ok(ReanimateFollowup {
            delayed_departure: Some(ReanimateDelayedDeparture {
                departure: convert_departure(*departure),
                end_step: convert_end_step(*end_step),
                exile_on_leave: *exile_on_leave,
            }),
            haste_duration: Some(convert_haste_duration(*haste_duration)),
            power_boost: *power_boost,
            ..ReanimateFollowup::default()
        }),
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::DelayedDepartureOnly {
            departure,
            end_step,
        } => Ok(ReanimateFollowup {
            delayed_departure: Some(ReanimateDelayedDeparture {
                departure: convert_departure(*departure),
                end_step: convert_end_step(*end_step),
                exile_on_leave: false,
            }),
            ..ReanimateFollowup::default()
        }),
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::EntryCounterAndHaste {
            entry_counter,
            haste_duration,
        } => {
            let required_type = required_entry_type.ok_or_else(|| {
                err(
                    "reanimate.followup entry_counter requires a target proving a single CardType for EntryCounterOperand.required_type",
                )
            })?;
            Ok(ReanimateFollowup {
                entry_counter: Some(convert_entry_counter_spec(entry_counter, required_type)),
                haste_duration: Some(convert_haste_duration(*haste_duration)),
                ..ReanimateFollowup::default()
            })
        }
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::Quality(
            crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupQuality::Haste,
        ) => Ok(ReanimateFollowup {
            haste_duration: Some(ReanimateHasteDuration::ZoneObject),
            ..ReanimateFollowup::default()
        }),
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::Quality(
            crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupQuality::IndestructibleOwnTurnScry,
        ) => Ok(ReanimateFollowup {
            indestructible_own_turn_scry: true,
            ..ReanimateFollowup::default()
        }),
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::SubtypeBonusTokens {
            count,
            subtype,
            tokens,
        } => {
            if (*count, subtype.as_str(), tokens.as_str()) != (2, "elf", "elf_warrior_1_1_green")
                || required_entry_type != Some(CardType::Creature)
            {
                return Err(err("reanimation token rider requires its exact Elf Warrior descriptor"));
            }
            let token = crate::lowering::tokens::reanimation_elf_warriors(ctx, derivatives)?;
            Ok(ReanimateFollowup {
                subtype_bonus_tokens: Some(ReanimateSubtypeBonusTokens {
                    count: *count,
                    subtype: subtype.clone(),
                    token,
                }),
                ..ReanimateFollowup::default()
            })
        }
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupPayload::SpiritTransformOverride {
            base_power,
            base_toughness,
            entry_counter,
            keyword,
            subtype,
        } => {
            let required_type = required_entry_type.ok_or_else(|| {
                err(
                    "reanimate.followup transform_override requires a target proving a single CardType for EntryCounterOperand.required_type",
                )
            })?;
            let kw = keyword_from_name(keyword).ok_or_else(|| {
                err(format!(
                    "reanimate.followup transform_override has unsupported keyword `{keyword}`"
                ))
            })?;
            Ok(ReanimateFollowup {
                transform_override: Some(ReanimateTransformOverride {
                    base_power: *base_power,
                    base_toughness: *base_toughness,
                    entry_counter: convert_entry_counter_spec(entry_counter, required_type),
                    keyword: kw,
                    subtype: subtype.clone(),
                }),
                ..ReanimateFollowup::default()
            })
        }
    }
}

fn lower_reanimate_followup_wave3(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reanimate.followup requires schema version 6+"));
    }
    let parsed = crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::parse_reanimate_followup(map, ctx.schema_version)?;
    let op = match parsed.target {
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupTarget::Target0 => {
            if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
                return Err(err(
                    "reanimate.followup with `$target.0` requires a single graveyard target",
                ));
            }
            if matches!(&targets[0], TargetRequirement::Object { .. })
                && !is_non_spell_graveyard_target(&targets[0])
            {
                return Err(err(
                    "reanimate with Object graveyard target requires a non-instant/non-sorcery predicate",
                ));
            }
            let required_type = infer_unambiguous_target_card_type(&targets[0]);
            let followup = convert_followup_payload(ctx, derivatives, &parsed.followup, required_type)?;
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: parsed.tapped,
                entry_counter: None,
                followup: Box::new(followup),
            }
        }
        crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::ReanimateFollowupTarget::ControllerGraveyardTopCreature => {
            if !targets.is_empty() {
                return Err(err(
                    "reanimate with `controller_graveyard_top_creature` must not declare targets",
                ));
            }
            let followup = convert_followup_payload(ctx, derivatives, &parsed.followup, Some(CardType::Creature))?;
            Operation::ReanimateControllerGraveyardTop {
                tapped: parsed.tapped,
                followup: Some(Box::new(followup)),
            }
        }
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

fn lower_reanimate_context_card_lki_wave3(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("reanimate.$context.card requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("reanimate.$context.card must not declare targets"));
    }
    let op = if map.contains_key("death_enchantment_return_version") {
        let parsed = crate::lowering::instructions::zone_moves::context_return_reanimate_ext::parse_death_enchantment_return(map, ctx.schema_version)?;
        Operation::ReanimateContextCardLki {
            controller: convert_context_controller(parsed.controller),
            tapped: parsed.tapped,
            entry_counter: convert_context_entry_counter(
                &parsed.entry_counter,
                CardType::Enchantment,
            ),
            return_as_enchantment: true,
            transformed_entry: false,
        }
    } else {
        let parsed = crate::lowering::instructions::zone_moves::context_return_reanimate_ext::parse_context_card_lki(map, ctx.schema_version)?;
        Operation::ReanimateContextCardLki {
            controller: convert_context_controller(parsed.controller),
            tapped: parsed.tapped,
            entry_counter: convert_context_entry_counter(
                &parsed.entry_counter,
                CardType::Creature,
            ),
            return_as_enchantment: false,
            transformed_entry: parsed.transformed_entry,
        }
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

fn lower_reanimate_attachment_departure_wave3(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "reanimate.attachment_return requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err("reanimate.attachment_return must not declare targets"));
    }
    let parsed = crate::lowering::instructions::zone_moves::reattachment::parse_attachment_return(map, ctx.schema_version)?;
    let op = Operation::ReanimateAttachmentDeparture {
        graveyard_scope: convert_attachment_scope(parsed.graveyard_scope),
        timing: convert_attachment_timing(parsed.timing),
        transformed: parsed.transformed,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

/// Returns an exact fail-closed gap message for known wave-5 `reanimate` fields that
/// lack an existing `Operation::*` representation.
fn reanimate_known_gap(map: &Map<String, Value>) -> Option<&'static str> {
    if map.contains_key("attached_death_reattachment_version") {
        return Some(
            "`reanimate` with attachment return requires missing attachment-departure return variant",
        );
    }
    if map.contains_key("combat_departure_v1") {
        return Some(
            "`reanimate` with `combat_departure_v1` requires missing combat-departure reanimate variant",
        );
    }
    if map.contains_key("reanimation_subtype_counters") {
        return Some(
            "`reanimate` with `reanimation_subtype_counters` requires missing subtype-conditional entry counter operand",
        );
    }
    if map.contains_key("reanimation_entry_color") || map.contains_key("reanimation_entry_subtype")
    {
        return Some(
            "`reanimate` with entry color/subtype grant requires missing characteristic grant field on Operation::Reanimate",
        );
    }
    if map.contains_key("reanimation_flying_angel_warrior") {
        return Some(
            "`reanimate` with `reanimation_flying_angel_warrior` requires missing entry flying/Angel/Warrior grant on Operation::Reanimate",
        );
    }
    if map.contains_key("keyword_counter_choice") {
        return Some(
            "`reanimate` with `keyword_counter_choice` requires missing keyword-counter choice operand on Operation::Reanimate",
        );
    }
    if map.contains_key("own_graveyard_experience_threshold") {
        return Some(
            "`reanimate` with `own_graveyard_experience_threshold` requires missing experience-counter threshold condition on Operation::Reanimate",
        );
    }
    if map.contains_key("death_source_return_target_version") {
        return Some(
            "`reanimate` with `death_source_return_target_version` requires missing source-death exile + target reanimate sequence",
        );
    }
    if map.contains_key("death_battlefield_arrivals")
        || map.contains_key("enchanted_departure_arrivals")
        || map.contains_key("granted_death_role_arrivals")
        || map.contains_key("granted_self_death_arrivals")
        || map.contains_key("sacrificed_public_arrivals")
        || map.contains_key("revival_death_arrivals")
        || map.contains_key("death_equipment_arrivals")
        || map.contains_key("death_equipment_return_version")
        || map.contains_key("opponent_committed_graveyard_arrivals")
        || map.contains_key("counterless_death_stun_return_version")
        || map.contains_key("sacrifice_return_version")
    {
        return Some(
            "`reanimate` with arrival-batch context requires missing batch arrival return variant",
        );
    }
    if map.contains_key("transformed_entry") {
        return Some(
            "`reanimate` with `transformed_entry` requires missing transformed-entry flag on Operation::Reanimate",
        );
    }
    if map.contains_key("returned_creature_toughness_life") {
        return Some(
            "`reanimate` with `returned_creature_toughness_life` requires missing toughness-life follow-up on Operation::Reanimate",
        );
    }
    if map
        .get("card")
        .and_then(Value::as_str)
        .is_some_and(|s| s.starts_with("$target_group."))
    {
        return Some(
            "`reanimate` with `$target_group.*` binding requires named target-group slot resolution",
        );
    }
    if map.get("controller").and_then(Value::as_str) == Some("$target.owner.0") {
        return Some(
            "`reanimate` with controller `$target.owner.0` requires missing target-owner controller field on Operation::Reanimate/ReanimateTargets",
        );
    }
    None
}

/// Closed lowering handler for `"reanimate"`.
///
/// Extends existing `instructions::lower_reanimate` coverage for:
/// - Schema-v6 admitted battlefield triggered/activated sources (basic 4-key form)
/// - `entry_counter` schema version 3 when the single graveyard target unambiguously
///   proves the single `required_type` needed by `EntryCounterOperand`
/// - `entry_counter` schema version 6 with explicit `required_entry_type`
///
/// Fails closed with exact gap messages for all unrepresented wave-5 shapes.
pub(crate) fn lower_reanimate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.get("schema_version").and_then(Value::as_u64) == Some(9)
        && map.contains_key("death_battlefield_arrivals")
    {
        let valid = ctx.current_ability.is_some_and(|ability| {
            ability.active_zone == "battlefield" && ability.event == "creature.dies"
                && ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
                && ability.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                    {"field":"types","op":"contains_any","value":["creature"]},
                    {"not":{"field":"keywords","op":"contains_any","value":["flying"]}},
                    {"field":"controller","op":"eq","value":"$source.controller"},
                ]}))
                && ["counter.characteristic.keyword","counter.producer.effect_entry","trigger.effect.fixed_event",
                    "trigger.event.normalized_zone_change","trigger.event.qualified_zone_change","trigger.placement.apnap",
                    "zone.change.destination_replacement","zone.return.fixed_controlled_death_battlefield"]
                    .iter().all(|cap| ability.has_capability(cap))
        });
        if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || !targets.is_empty() || !valid
            || Some(map) != serde_json::json!({
                "op":"reanimate","schema_version":9,"source":"$stack",
                "death_battlefield_arrivals":"$context.death_battlefield_arrivals",
            }).as_object()
        {
            return Err(err("death return with flying requires the exact controlled nonflying creature event"));
        }
        return Ok(Operation::ReturnControlledDeathWithFlyingCounter);
    }
    if map.contains_key("enchanted_departure_arrivals") {
        let Some(ability) = ctx.current_ability else {
            return Err(err("departure return requires its trigger"));
        };
        let coverage = match map.get("schema_version").and_then(Value::as_u64) {
            Some(22) => "enchanted-departure-linked-return",
            Some(39) => "coin-counter-departure-linked-return",
            _ => return Err(err("unsupported departure return version")),
        };
        require_exact_keys(map, &["op", "schema_version", "controller", "enchanted_departure_arrivals"], "reanimate")?;
        if ctx.schema_version < 6 || ability.event != "permanent.leave" || ability.active_zone != "battlefield"
            || !ability.has_coverage(coverage) || !targets.is_empty()
            || map["op"] != "reanimate" || map["controller"] != "$controller"
            || map["enchanted_departure_arrivals"] != "$context.enchanted_departure_arrivals"
        {
            return Err(err("departure return requires its exact event, controller and arrival receipt"));
        }
        return Ok(Operation::ReanimateDepartedPermanent);
    }
    if map.contains_key("reanimation_entry_subtype") || map.contains_key("reanimation_entry_color")
        || map.get("schema_version").and_then(Value::as_u64) == Some(109)
    {
        return reanimated_forms::lower(ctx, map);
    }
    if map.contains_key("followup") {
        return lower_reanimate_followup_wave3(ctx, map, targets, derivatives);
    }
    if map.contains_key("death_enchantment_return_version")
        || map.contains_key("expected_zone_change_counter")
        || map.get("card").and_then(Value::as_str) == Some(crate::lowering::instructions::zone_moves::context_return_reanimate_ext::REF_CONTEXT_CARD)
    {
        return lower_reanimate_context_card_lki_wave3(ctx, map, targets);
    }
    if map.contains_key("attachment_return") {
        return lower_reanimate_attachment_departure_wave3(ctx, map, targets);
    }

    if map.contains_key("counterless_death_stun_return_version") {
        if ctx.schema_version < 6 || !targets.is_empty()
            || !ctx.current_ability.is_some_and(|ability|
                ability.event == "creature.dies.self" && ability.active_zone == "battlefield"
                && ability.has_coverage("counterless-death-tapped-stun-return")
                && ability.has_coverage("intervening_condition"))
            || serde_json::json!({
                "op":"reanimate","source":"$stack","counterless_death_stun_return_version":1,
                "death_battlefield_arrivals":"$context.death_battlefield_arrivals"
            }).as_object() != Some(map)
        {
            return Err(err("counterless death requires its exact stun return"));
        }
        return Ok(Operation::ReturnCounterlessDeathTapped);
    }

    if map.contains_key("reanimation_subtype_counters")
        || map.contains_key("own_graveyard_experience_threshold")
    {
        return super::reanimation_riders::lower(ctx, map, targets);
    }
    if let Some(gap) = reanimate_known_gap(map) {
        return Err(err(gap));
    }

    if ctx.schema_version < 4 || targets.len() != 1 {
        return Err(err(
            "reanimate requires a V4+ resolving source and one graveyard target",
        ));
    }

    let spell = is_spell_source(ctx);
    let battlefield_admitted = ctx.schema_version >= 6 && is_battlefield_admitted_source(ctx);
    let owner_zone_activated_admitted =
        ctx.schema_version >= 6 && is_owner_zone_activated_source(ctx);
    if !spell && !battlefield_admitted && !owner_zone_activated_admitted {
        let zone = ctx
            .current_ability
            .map(|ab| ab.active_zone.as_str())
            .unwrap_or("<none>");
        return Err(err(format!(
            "reanimate from active_zone `{zone}` is not admitted (requires stack spell, V6 battlefield ability, or V6 hand/graveyard activated ability)"
        )));
    }

    if !is_graveyard_target(&targets[0]) {
        return Err(err("reanimate requires a single graveyard target"));
    }
    if matches!(&targets[0], TargetRequirement::Object { .. })
        && !is_non_spell_graveyard_target(&targets[0])
    {
        return Err(err(
            "reanimate with Object graveyard target requires a non-instant/non-sorcery predicate",
        ));
    }

    if map.contains_key("entry_counter") {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "controller",
                "entry_counter",
                "schema_version",
                "source",
                "tapped",
            ],
            "reanimate",
        )?;
        if require_str(map, "card", "reanimate")? != "$target.0"
            || require_str(map, "controller", "reanimate")? != "$controller"
            || require_str(map, "source", "reanimate")? != "$stack"
        {
            return Err(err(
                "reanimate entry_counter requires card `$target.0`, controller `$controller`, and source `$stack`",
            ));
        }
        let tapped = require_bool(map, "tapped", "reanimate")?;
        let ec_schema = map
            .get("schema_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| err("reanimate entry_counter requires integer `schema_version`"))?;
        let ec = map
            .get("entry_counter")
            .and_then(Value::as_object)
            .ok_or_else(|| err("reanimate `entry_counter` must be an object"))?;

        let entry_counter = match ec_schema {
            6 => {
                if !ctx.has_capability(CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS) {
                    return Err(err(
                        "reanimation entry counter v6 lacks its exact selected result",
                    ));
                }
                require_exact_keys(
                    ec,
                    &["amount", "counter_name", "required_entry_type"],
                    "reanimate.entry_counter",
                )?;
                let kind = lower_counter_kind(
                    require_str(ec, "counter_name", "reanimate.entry_counter")?,
                    ctx.schema_version,
                )?;
                let count = require_positive_u32(ec, "amount", "reanimate.entry_counter")?;
                let required_type = parse_card_type_name(require_str(
                    ec,
                    "required_entry_type",
                    "reanimate.entry_counter",
                )?)?;
                EntryCounterOperand {
                    kind,
                    count,
                    required_type,
                }
            }
            3 => {
                if !ctx.has_capability(CAP_REANIMATE_ENTRY_COUNTERS)
                    || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
                {
                    return Err(err(
                        "reanimate entry_counter v3 requires `zone.reanimate.entry_counters` and `zone.reanimate.fixed_target`",
                    ));
                }
                require_exact_keys(ec, &["amount", "counter_name"], "reanimate.entry_counter")?;
                let required_type = infer_unambiguous_target_card_type(&targets[0]).ok_or_else(
                    || {
                        err(
                            "reanimate entry_counter v3 omits `required_entry_type` and target does not prove a single card type for EntryCounterOperand.required_type",
                        )
                    },
                )?;
                let kind = lower_counter_kind(
                    require_str(ec, "counter_name", "reanimate.entry_counter")?,
                    ctx.schema_version,
                )?;
                let count = require_positive_u32(ec, "amount", "reanimate.entry_counter")?;
                EntryCounterOperand {
                    kind,
                    count,
                    required_type,
                }
            }
            other => {
                return Err(err(format!(
                    "reanimate entry_counter schema_version `{other}` is unsupported (expected 3 or 6)"
                )));
            }
        };

        if tapped || !spell || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
            if ctx.schema_version < 6 {
                return Err(err(
                    "reanimate entry_counter with tapped=true, non-spell source, or non-own-graveyard target requires schema version 6+",
                ));
            }
            return Ok(Operation::ReanimateTargets {
                targets: vec![0],
                tapped,
                entry_counter: Some(entry_counter),
            });
        }
        return Ok(Operation::Reanimate {
            target: 0,
            entry_counter: Some(entry_counter),
        });
    }

    require_exact_keys(map, &["op", "card", "controller", "tapped"], "reanimate")?;
    let tapped = require_bool(map, "tapped", "reanimate")?;
    if require_str(map, "card", "reanimate")? != "$target.0"
        || require_str(map, "controller", "reanimate")? != "$controller"
        || !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET)
    {
        return Err(err(
            "reanimate lacks its exact bound `$target.0`, `$controller`, or `zone.reanimate.fixed_target` capability",
        ));
    }

    if tapped || !spell || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }]) {
        if ctx.schema_version < 6 {
            return Err(err(
                "reanimate with tapped=true or non-own-graveyard target requires schema version 6+",
            ));
        }
        return Ok(Operation::ReanimateTargets {
            targets: vec![0],
            tapped,
            entry_counter: None,
        });
    }

    Ok(Operation::Reanimate {
        target: 0,
        entry_counter: None,
    })
}

#[cfg(test)]
mod tests {
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::zone_moves::exile_reanimate_gy::{
        lower_exile_from_graveyard, lower_exile_graveyard,
    };
    use crate::lowering::instructions::zone_moves::graveyard_return_reanimate_gy::lower_return_from_graveyard;
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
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
            effects: vec![],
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

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn own_gy_any() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn departure_return_requires_matching_version_and_link() {
        for (version, tag) in [(22, "enchanted-departure-linked-return"), (39, "coin-counter-departure-linked-return")] {
            let (rec, mut prog) = make_ctx("permanent.leave", "battlefield", vec![]);
            prog.abilities[0].coverage.push(tag.into());
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let mut body = json!({"op":"reanimate","schema_version":version,"controller":"$controller",
                "enchanted_departure_arrivals":"$context.enchanted_departure_arrivals"});
            assert_eq!(lower_reanimate(&ctx, as_map(&body), &[], &mut vec![]).unwrap(),
                Operation::ReanimateDepartedPermanent);
            body["schema_version"] = json!(if version == 22 {39} else {22});
            assert!(lower_reanimate(&ctx, as_map(&body), &[], &mut vec![]).is_err());
            body["schema_version"] = json!(version);
            body["extra"] = json!(true);
            assert!(lower_reanimate(&ctx, as_map(&body), &[], &mut vec![]).is_err());
        }
    }

    #[test]
    fn reanimate_lowers_basic_and_entry_counter_v3_and_v6() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let basic = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ctx, as_map(&basic), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        assert_eq!(
            lower_reanimate(&ctx, as_map(&basic), &[any_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        // v3 entry_counter with unambiguous creature target (Evil Reawakened shape)
        let (ec_rec, ec_prog) = make_ctx(
            "resolve",
            "stack",
            vec![CAP_REANIMATE_FIXED_TARGET, CAP_REANIMATE_ENTRY_COUNTERS],
        );
        let ec_base = LoweringContext::new(&ec_rec, &ec_prog, 6);
        let ec_ctx = ec_base
            .for_ability(&ec_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v3 = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": { "amount": 2, "counter_name": "+1/+1" },
            "schema_version": 3,
            "source": "$stack",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ec_ctx, as_map(&ec_v3), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                    required_type: CardType::Creature,
                }),
            }
        );

        // Fails closed if target does not prove a single card type
        let err_ambig =
            lower_reanimate(&ec_ctx, as_map(&ec_v3), &[own_gy_any()], &mut derivs).unwrap_err();
        assert!(
            err_ambig
                .message
                .contains("EntryCounterOperand.required_type")
        );
    }

    #[test]
    fn reanimate_lowers_battlefield_and_tapped_entry_counters_w7() {
        let mut derivs = Vec::new();

        // v6 entry_counter on a battlefield-admitted triggered ability (e.g. creature.attacks)
        // lowers faithfully to ReanimateTargets with tapped + entry_counter preserved.
        let (bf_v6_rec, bf_v6_prog) = make_ctx(
            "creature.attacks",
            "battlefield",
            vec![
                CAP_REANIMATE_FIXED_TARGET,
                CAP_REANIMATE_CONDITIONAL_ENTRY_COUNTERS,
            ],
        );
        let bf_v6_base = LoweringContext::new(&bf_v6_rec, &bf_v6_prog, 6);
        let bf_v6_ctx = bf_v6_base
            .for_ability(&bf_v6_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v6_tapped = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": {
                "amount": 1,
                "counter_name": "+1/+1",
                "required_entry_type": "creature",
            },
            "schema_version": 6,
            "source": "$stack",
            "tapped": true,
        });
        assert_eq!(
            lower_reanimate(
                &bf_v6_ctx,
                as_map(&ec_v6_tapped),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                    required_type: CardType::Creature,
                }),
            }
        );

        // v6 entry_counter still fails closed without its capability.
        let (nocap_rec, nocap_prog) = make_ctx(
            "creature.attacks",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET],
        );
        let nocap_base = LoweringContext::new(&nocap_rec, &nocap_prog, 6);
        let nocap_ctx = nocap_base
            .for_ability(&nocap_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(
                &nocap_ctx,
                as_map(&ec_v6_tapped),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("reanimation entry counter v6")
        );

        // v3 entry_counter on a battlefield-admitted triggered ability (e.g. permanent.enter.self)
        let (bf_v3_rec, bf_v3_prog) = make_ctx(
            "permanent.enter.self",
            "battlefield",
            vec![CAP_REANIMATE_FIXED_TARGET, CAP_REANIMATE_ENTRY_COUNTERS],
        );
        let bf_v3_base = LoweringContext::new(&bf_v3_rec, &bf_v3_prog, 6);
        let bf_v3_ctx = bf_v3_base
            .for_ability(&bf_v3_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ec_v3_bf = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "entry_counter": { "amount": 2, "counter_name": "+1/+1" },
            "schema_version": 3,
            "source": "$stack",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(
                &bf_v3_ctx,
                as_map(&ec_v3_bf),
                &[own_gy_creature()],
                &mut derivs,
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                    required_type: CardType::Creature,
                }),
            }
        );

        // controller "$target.owner.0" (Kenrith / Bilbo shape) fails closed with exact gap message.
        let owner_ctrl = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$target.owner.0",
            "tapped": false,
        });
        assert!(
            lower_reanimate(
                &bf_v3_ctx,
                as_map(&owner_ctrl),
                &[any_gy_creature()],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("$target.owner.0")
        );
    }

    #[test]
    fn reanimate_fails_closed_on_known_wave5_gaps() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let followup = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "followup": { "departure": "exile", "end_step": "next" },
            "schema_version": 4,
            "tapped": false,
        });
        assert!(
            lower_reanimate(&ctx, as_map(&followup), &[own_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("followup")
        );

        let context_card = json!({
            "op": "reanimate",
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(&ctx, as_map(&context_card), &[], &mut derivs).unwrap(),
            Operation::ReanimateContextCardLki {
                controller: ReanimateReturnController::ContextOwner,
                tapped: false,
                entry_counter: None,
                return_as_enchantment: false,
                transformed_entry: false,
            }
        );

        let subtype_grant = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "reanimation_entry_color": "B",
            "reanimation_entry_subtype": "zombie",
            "schema_version": 25,
            "tapped": false,
        });
        assert!(
            lower_reanimate(
                &ctx,
                as_map(&subtype_grant),
                &[any_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("reanimation form requires its exact target, timing and entry characteristics")
        );

        use _np_rules_native::game::artifacts::instruction::ReanimatedForm;
        let (rec, mut prog) = make_ctx("resolve", "stack", vec![
            CAP_REANIMATE_FIXED_TARGET,
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "zone.reanimate.fixed_entry_color_and_subtype",
            "zone.reanimate.returned_creature_quality",
        ]);
        let ability = &mut prog.abilities[0];
        ability.provenance["template_id"] = json!("reanimate-target-any-graveyard-permanent-v1-black_zombie-v1");
        ability.target_schema = Some(json!({
            "categories": ["card"], "count": 1, "owner_relation": "any",
            "types_any": ["creature"], "zones": ["graveyard"]
        }));
        ability.effects = vec![subtype_grant];
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&rec, program, 6).for_ability(ability).unwrap().for_instruction(0);
            lower_reanimate(&ctx, as_map(&ability.effects[0]), &[any_gy_creature()], &mut Vec::new())
        };
        assert_eq!(
            lower(&prog).unwrap(),
            Operation::ReanimateWithForm { target: 0, form: ReanimatedForm::BlackZombie }
        );
        prog.abilities[0].effects[0]["reanimation_entry_color"] = json!("R");
        assert!(lower(&prog).is_err());
    }

    #[test]
    fn graveyard_object_targets_and_admission_guards_w7q() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v4 = LoweringContext::new(&rec, &prog, 4);
        let ctx_v4 = base_v4
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let obj_gy_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let obj_gy_instant = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Instant],
                ..ObjectPredicate::default()
            },
        };

        // Accept: Object[Graveyard, Creature] reanimates via ReanimateTargets on v6+.
        let basic = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": false,
        });
        assert_eq!(
            lower_reanimate(
                &ctx_v6,
                as_map(&basic),
                &[obj_gy_creature.clone()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }
        );

        // Adjacent reject: Object[Graveyard, Instant] is not a permanent graveyard target.
        assert!(
            lower_reanimate(&ctx_v6, as_map(&basic), &[obj_gy_instant], &mut derivs)
                .unwrap_err()
                .message
                .contains("non-instant/non-sorcery")
        );

        // Accept: Object[Graveyard, Creature] works for return_from_graveyard (hand) and exile_from_graveyard on v6+.
        let r_hand = json!({ "op": "return_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_return_from_graveyard(
                &ctx_v6,
                as_map(&r_hand),
                &[obj_gy_creature.clone()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        // Adjacent reject: return_from_graveyard to hand with AnyGraveyard/Object[Graveyard] rejects on v4.
        assert!(
            lower_return_from_graveyard(
                &ctx_v4,
                as_map(&r_hand),
                &[obj_gy_creature.clone()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("schema version 6+")
        );
        let ex_one = json!({ "op": "exile_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_exile_from_graveyard(&ctx_v6, as_map(&ex_one), &[obj_gy_creature], &mut derivs)
                .unwrap(),
            Operation::Exile { target: 0 }
        );

        // Adjacent reject: exile_graveyard $target.0 rejects TargetController (only Player/OpponentPlayer admitted).
        let ex_target = json!({ "op": "exile_graveyard", "player": "$target.0" });
        assert!(
            lower_exile_graveyard(
                &ctx_v6,
                as_map(&ex_target),
                &[TargetRequirement::TargetController],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("single player target")
        );

        // Adjacent reject: newly listed rare corpus keys fail closed cleanly.
        let transformed = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "transformed_entry": true,
            "tapped": false,
        });
        assert!(
            lower_reanimate(
                &ctx_v6,
                as_map(&transformed),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("transformed_entry")
        );
        let toughness_life = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "returned_creature_toughness_life": true,
            "tapped": false,
        });
        assert!(
            lower_reanimate(
                &ctx_v6,
                as_map(&toughness_life),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("returned_creature_toughness_life")
        );
    }

    #[test]
    fn reanimate_admits_v6_hand_activated_source_w8() {
        let mut derivs = Vec::new();
        let own_gy_land = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        };
        let basic_tapped = json!({
            "op": "reanimate",
            "card": "$target.0",
            "controller": "$controller",
            "tapped": true,
        });

        // Accept: V6 hand activated ability (Altanak, the Thrice-Called shape).
        let (hand_rec, hand_prog) = make_ctx("activate", "hand", vec![CAP_REANIMATE_FIXED_TARGET]);
        let hand_base_v6 = LoweringContext::new(&hand_rec, &hand_prog, 6);
        let hand_ctx_v6 = hand_base_v6
            .for_ability(&hand_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_reanimate(
                &hand_ctx_v6,
                as_map(&basic_tapped),
                &[own_gy_land.clone()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: None,
            }
        );

        // Adjacent reject: V4 hand activated ability is not admitted.
        let hand_base_v4 = LoweringContext::new(&hand_rec, &hand_prog, 4);
        let hand_ctx_v4 = hand_base_v4
            .for_ability(&hand_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(
                &hand_ctx_v4,
                as_map(&basic_tapped),
                &[own_gy_land.clone()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("V6 hand/graveyard activated ability")
        );

        // Adjacent reject: non-activate event from hand (e.g. triggered) is not admitted.
        let (trig_rec, trig_prog) =
            make_ctx("step.begin", "hand", vec![CAP_REANIMATE_FIXED_TARGET]);
        let trig_base = LoweringContext::new(&trig_rec, &trig_prog, 6);
        let trig_ctx = trig_base
            .for_ability(&trig_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(
                &trig_ctx,
                as_map(&basic_tapped),
                &[own_gy_land.clone()],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("V6 hand/graveyard activated ability")
        );

        // Accept: V6 graveyard activated ability (Onakke Oathkeeper shape).
        let (gy_rec, gy_prog) =
            make_ctx("activate", "graveyard", vec![CAP_REANIMATE_FIXED_TARGET]);
        let gy_base_v6 = LoweringContext::new(&gy_rec, &gy_prog, 6);
        let gy_ctx_v6 = gy_base_v6
            .for_ability(&gy_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_reanimate(
                &gy_ctx_v6,
                as_map(&basic_tapped),
                &[own_gy_land.clone()],
                &mut derivs
            )
            .unwrap(),
            Operation::ReanimateTargets {
                targets: vec![0],
                tapped: true,
                entry_counter: None,
            }
        );

        // Adjacent reject: V4 graveyard activated ability is not admitted.
        let gy_base_v4 = LoweringContext::new(&gy_rec, &gy_prog, 4);
        let gy_ctx_v4 = gy_base_v4
            .for_ability(&gy_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_reanimate(
                &gy_ctx_v4,
                as_map(&basic_tapped),
                &[own_gy_land],
                &mut derivs
            )
            .unwrap_err()
            .message
            .contains("V6 hand/graveyard activated ability")
        );
    }

    #[test]
    fn reanimate_subtype_bonus_registers_a_path_bound_elf_warrior() {
        use _np_rules_native::game::artifacts::ManaColor;

        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let effect = json!({
            "op": "reanimate",
            "schema_version": 108,
            "controller": "$controller",
            "card": "$target.0",
            "tapped": false,
            "followup": { "count": 2, "subtype": "elf", "tokens": "elf_warrior_1_1_green" }
        });
        let mut derivatives = Vec::new();
        let op = lower_reanimate(&ctx, as_map(&effect), &[any_gy_creature()], &mut derivatives).unwrap();
        let [token] = derivatives.as_slice() else { panic!("expected one exact Elf Warrior derivative") };
        assert_eq!(op.token_definition(), Some(&token.id));
        let path = ctx.instruction_path().unwrap();
        assert!(path.children().is_empty());
        assert_eq!(token.parent_ability, prog.abilities[0].key);
        assert_eq!(token.id, format!("token:{}:{}", token.parent_ability, path.root()));
        assert!(token.instruction_path.is_none());
        assert_eq!(token.name, "Elf Warrior Token");
        assert_eq!(token.card_types, [CardType::Creature]);
        assert_eq!(token.subtypes, ["elf", "warrior"]);
        assert_eq!(token.colors, [ManaColor::Green]);
        assert_eq!((token.power, token.toughness), (Some(1), Some(1)));
        assert!(token.abilities.is_empty());

        for (pointer, invalid) in [
            ("/followup/count", json!(1)),
            ("/followup/subtype", json!("warrior")),
            ("/followup/tokens", json!("other_token")),
        ] {
            let mut bad = effect.clone();
            *bad.pointer_mut(pointer).unwrap() = invalid;
            let mut rejected = Vec::new();
            assert!(lower_reanimate(&ctx, as_map(&bad), &[any_gy_creature()], &mut rejected).is_err());
            assert!(rejected.is_empty());
        }
    }

    #[test]
    fn reanimate_wave3_variants_lower_losslessly_and_fail_closed() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // 1. ReanimateWithFollowup (sv=4)
        let fu_sv4 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "controllers_next",
                "haste_duration": "zone_object",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 4,
            "tapped": false
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&fu_sv4), &[any_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: false,
                entry_counter: None,
                followup: Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::ControllersNext,
                        exile_on_leave: false,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::ZoneObject),
                    ..ReanimateFollowup::default()
                }),
            }
        );
        // Fail closed on schema_version < 6
        assert!(
            lower_reanimate(&ctx_v5, as_map(&fu_sv4), &[any_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema version 6+")
        );

        // 2. ReanimateWithFollowup (sv=5 exile_on_leave + power_boost)
        let fu_sv5 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "next",
                "exile_on_leave": true,
                "haste_duration": "zone_object",
                "power_boost": 2
            },
            "op": "reanimate",
            "schema_version": 5,
            "tapped": false
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&fu_sv5), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: false,
                entry_counter: None,
                followup: Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::Next,
                        exile_on_leave: true,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::ZoneObject),
                    power_boost: 2,
                    ..ReanimateFollowup::default()
                }),
            }
        );

        // 3. ReanimateWithFollowup (sv=66 entry_counter + haste_duration)
        let fu_sv66 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "entry_counter": { "amount": 1, "counter_name": "finality" },
                "haste_duration": "until_end_of_turn"
            },
            "op": "reanimate",
            "schema_version": 66,
            "tapped": false
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&fu_sv66), &[own_gy_creature()], &mut derivs).unwrap(),
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: false,
                entry_counter: None,
                followup: Box::new(ReanimateFollowup {
                    entry_counter: Some(EntryCounterOperand {
                        kind: CounterKind::Finality,
                        count: 1,
                        required_type: CardType::Creature,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                    ..ReanimateFollowup::default()
                }),
            }
        );
        // Fail closed when target does not prove a single CardType
        assert!(
            lower_reanimate(&ctx_v6, as_map(&fu_sv66), &[own_gy_any()], &mut derivs)
                .unwrap_err()
                .message
                .contains("EntryCounterOperand.required_type")
        );

        // 4. The checked self-attack entry form uses the typed operation (sv=109).
        let fu_sv109 = json!({
            "card": "$target.0",
            "controller": "$controller",
            "followup": {
                "base_stats": [1, 1],
                "entry_counter": { "amount": 1, "counter_name": "finality" },
                "keyword": "Flying",
                "subtype": "spirit"
            },
            "op": "reanimate",
            "schema_version": 109,
            "tapped": false
        });
        use _np_rules_native::game::artifacts::instruction::ReanimatedForm;
        assert!(lower_reanimate(&ctx_v6, as_map(&fu_sv109), &[own_gy_creature()], &mut derivs).is_err());

        let (attack_card, mut attack_program) = make_ctx("creature.attacks", "battlefield", vec![
            CAP_REANIMATE_FIXED_TARGET,
            CAP_REANIMATE_ENTRY_COUNTERS,
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "continuous.resolution.fixed_keyword_zone_object",
            "counter.producer.effect_entry",
            "counter.rule.finality",
        ]);
        let attack = &mut attack_program.abilities[0];
        attack.provenance["template_id"] = json!("fixed-typed-effect-source-attacks-trigger-v1");
        attack.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
        attack.target_schema = Some(json!({
            "categories": ["card"],
            "characteristic_forms_any": [
                {"subtypes_any":[],"supertypes_any":[],"types_all":["artifact"]},
                {"subtypes_any":[],"supertypes_any":[],"types_all":["creature"]},
                {"subtypes_any":[],"subtypes_none":["aura"],"supertypes_any":[],"types_all":["enchantment"]}
            ],
            "mana_value_max": 3,
            "owner_relation": "you",
            "up_to": 1,
            "zones": ["graveyard"],
        }));
        attack.effects = vec![fu_sv109];
        let lower_attack = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&attack_card, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            let groups = crate::lowering::targets::lower_target_groups(&ctx, ability.target_schema.as_ref().unwrap())?;
            let [group] = groups.as_slice() else { panic!("expected one optional graveyard target group") };
            assert!(matches!(group.requirement, TargetRequirement::OwnGraveyard { maximum_mana_value: Some(3), .. }));
            lower_reanimate(&ctx, as_map(&ability.effects[0]), std::slice::from_ref(&group.requirement), &mut Vec::new())
        };
        assert_eq!(
            lower_attack(&attack_program).unwrap(),
            Operation::ReanimateWithForm { target: 0, form: ReanimatedForm::FlyingSpiritCreature }
        );
        attack_program.abilities[0].effects[0]["followup"]["entry_counter"]["amount"] = json!(2);
        assert!(lower_attack(&attack_program).is_err());

        // 5. ReanimateControllerGraveyardTop (sv=20)
        let top_gy = json!({
            "controller": "$controller",
            "followup": {
                "departure": "exile",
                "end_step": "next",
                "haste_duration": "until_end_of_turn",
                "power_boost": 0
            },
            "op": "reanimate",
            "schema_version": 20,
            "selection": "controller_graveyard_top_creature",
            "tapped": false
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&top_gy), &[], &mut derivs).unwrap(),
            Operation::ReanimateControllerGraveyardTop {
                tapped: false,
                followup: Some(Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::Next,
                        exile_on_leave: false,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                    ..ReanimateFollowup::default()
                })),
            }
        );
        // Fail closed with unexpected target
        assert!(
            lower_reanimate(&ctx_v6, as_map(&top_gy), &[own_gy_creature()], &mut derivs)
                .unwrap_err()
                .message
                .contains("must not declare targets")
        );

        // 6. ReanimateContextCardLki (transformed + entry counter, and Enduring*)
        let ojer_taq = json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": true,
            "transformed_entry": true
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&ojer_taq), &[], &mut derivs).unwrap(),
            Operation::ReanimateContextCardLki {
                controller: ReanimateReturnController::ContextOwner,
                tapped: true,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                    required_type: CardType::Creature,
                }),
                return_as_enchantment: false,
                transformed_entry: true,
            }
        );
        assert!(
            lower_reanimate(&ctx_v5, as_map(&ojer_taq), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema version 6+")
        );

        let enduring = json!({
            "card": "$context.card",
            "controller": "$context.owner",
            "death_enchantment_return_version": 1,
            "entry_counter": null,
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "op": "reanimate",
            "schema_version": 2,
            "source": "$stack",
            "tapped": false
        });
        assert_eq!(
            lower_reanimate(&ctx_v6, as_map(&enduring), &[], &mut derivs).unwrap(),
            Operation::ReanimateContextCardLki {
                controller: ReanimateReturnController::ContextOwner,
                tapped: false,
                entry_counter: None,
                return_as_enchantment: true,
                transformed_entry: false,
            }
        );

        // 7. ReanimateAttachmentDeparture
        let attach_ret = json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 1,
                "timing": "next_end_step",
                "transformed": true
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        });
        // Keep the malformed historical fixture as a hard failure.
        assert!(lower_reanimate(&ctx_v6, as_map(&attach_ret), &[], &mut derivs).is_err());
        for (version, scope, timing, transformed, expected_scope, expected_timing) in [
            (
                1,
                "any",
                "next_end_step",
                false,
                AttachmentReturnGraveyardScope::Any,
                AttachmentReturnTiming::NextEndStep,
            ),
            (
                1,
                "any",
                "immediate",
                true,
                AttachmentReturnGraveyardScope::Any,
                AttachmentReturnTiming::Immediate,
            ),
            (
                1,
                "controller",
                "immediate",
                false,
                AttachmentReturnGraveyardScope::Controller,
                AttachmentReturnTiming::Immediate,
            ),
            (
                2,
                "any",
                "immediate",
                false,
                AttachmentReturnGraveyardScope::Any,
                AttachmentReturnTiming::Immediate,
            ),
        ] {
            let mut valid = attach_ret.clone();
            valid["attachment_return"] = json!({
                "graveyard_scope": scope, "schema_version": version,
                "timing": timing, "transformed": transformed
            });
            assert_eq!(
                lower_reanimate(&ctx_v6, as_map(&valid), &[], &mut derivs).unwrap(),
                Operation::ReanimateAttachmentDeparture {
                    graveyard_scope: expected_scope,
                    timing: expected_timing,
                    transformed,
                }
            );
        }
        assert!(
            lower_reanimate(&ctx_v5, as_map(&attach_ret), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("schema version 6+")
        );
    }
}

/// The legacy conditional-entry carrier permits either a card type or a
/// canonical creature subtype. Keep its subtype path distinct from type-only
/// entry counters and verify the source-power target envelope.
pub(crate) fn is_subtype_entry_counter(map: &Map<String, Value>) -> bool {
    map.get("entry_counter").and_then(|counter| counter.get("required_entry_type"))
        .and_then(Value::as_str)
        .is_some_and(|name| _np_rules_native::game::effects::CREATURE_SUBTYPES.binary_search(&name).is_ok())
}

pub(crate) fn lower_subtype_entry_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::ManaValueFilter;
    let invalid = || crate::lowering::context::LoweringError::native("subtype entry counters require exact targeted reanimation");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let subtype = map.get("entry_counter").and_then(|counter| counter.get("required_entry_type"))
        .and_then(Value::as_str).ok_or_else(invalid)?;
    let count = map.get("entry_counter").and_then(|counter| counter.get("amount"))
        .and_then(Value::as_u64).and_then(|count| u32::try_from(count).ok()).unwrap_or(0);
    let expected = serde_json::json!({"op":"reanimate","card":"$target.0","controller":"$controller",
        "entry_counter":{"amount":count,"counter_name":"+1/+1","required_entry_type":subtype},
        "schema_version":6,"source":"$stack","tapped":false});
    if ctx.schema_version < 6 || !is_subtype_entry_counter(map) || expected.as_object() != Some(map) {
        return Err(invalid());
    }
    if count == 2 {
        use _np_rules_native::game::artifacts::ObjectPredicate;
        let printed = ctx.face.and_then(|face| ability.source_line().and_then(|line| line.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index as usize)));
        let expected = TargetRequirement::OwnGraveyard { predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }, maximum_mana_value: None };
        if !crate::lowering::context::is_spell_source(ctx) || !ctx.is_current_face(ability)
            || ctx.current_mode.is_some() || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0)
            || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
            || subtype != "hero" || targets != [expected]
            || printed != Some(concat!("Return target creature card from your graveyard to the battlefield. ",
                "If a Hero enters this way, it enters with two additional +1/+1 counters on it."))
            || !["counter.producer.effect_entry", "zone.reanimate.conditional_entry_counters",
                "zone.reanimate.entry_counters", "zone.reanimate.fixed_target"]
                .iter().all(|cap| ability.has_capability(cap))
        {
            return Err(invalid());
        }
        return Ok(Operation::ReanimateWithSubtypeEntryCounter { subtype: subtype.into(), count });
    }
    if count != 1 || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.event_condition.as_ref() != Some(&serde_json::json!({
            "field":"card","op":"eq","value":"$source.ref"
        }))
        || !matches!(targets, [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]
            if predicate.zones == [Zone::Graveyard] && predicate.types_any == [CardType::Creature]
                && predicate.mana_value == Some(ManaValueFilter::AtMostSourcePower))
        || !["counter.producer.effect_entry","target.card.mana_value_source_power",
            "target.revalidate_resolution","zone.reanimate.conditional_entry_counters",
            "zone.reanimate.fixed_target"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    Ok(Operation::ReanimateWithSubtypeEntryCounter { subtype: subtype.into(), count })
}

#[cfg(test)]
mod subtype_entry_tests {
    use super::*;
    use _np_rules_native::game::artifacts::object_predicate::{ManaValueFilter,ObjectPredicate};
    use crate::lowering::input::{AbilityIR,CardRecord,CardProgram};
    use serde_json::json;
    #[test]
    fn source_power_reanimation_reserves_the_canonical_creature_subtype_for_entry() {
        let record=CardRecord::default();
        let program=CardProgram::default();
        let ability=AbilityIR { event:"creature.attacks".into(),active_zone:"battlefield".into(),
            event_condition:Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
            capability_dependencies:["counter.producer.effect_entry","target.card.mana_value_source_power",
                "target.revalidate_resolution","zone.reanimate.conditional_entry_counters",
                "zone.reanimate.fixed_target"].map(str::to_owned).to_vec(),
            ..AbilityIR::default() };
        let mut ctx=LoweringContext::new(&record,&program,6);
        ctx.current_ability=Some(&ability);
        let targets=[TargetRequirement::OwnGraveyard { predicate:ObjectPredicate {
            zones:vec![Zone::Graveyard],types_any:vec![CardType::Creature],
            mana_value:Some(ManaValueFilter::AtMostSourcePower), ..ObjectPredicate::default()
        },maximum_mana_value:None }];
        let mut effect=json!({"op":"reanimate","card":"$target.0","controller":"$controller",
            "entry_counter":{"amount":1,"counter_name":"+1/+1","required_entry_type":"hero"},
            "schema_version":6,"source":"$stack","tapped":false});
        assert_eq!(lower_subtype_entry_counter(&ctx,effect.as_object().unwrap(),&targets).unwrap(),
            Operation::ReanimateWithSubtypeEntryCounter { subtype:"hero".into(), count: 1 });
        effect["entry_counter"]["required_entry_type"]=json!("legendary");
        assert!(lower_subtype_entry_counter(&ctx,effect.as_object().unwrap(),&targets).is_err());
    }
}
