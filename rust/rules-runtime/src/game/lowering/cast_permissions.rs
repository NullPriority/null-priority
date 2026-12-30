//! Authenticated single-face cast timing, lifecycle permissions, payment
//! keywords, face-down routes, intrinsic counter prohibitions, and Overload
//! alternate spell prices.
//!
//! Directly reuses `crate::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/cast_permissions.py` and the closed
//! casting-keyword / lifecycle / face-down specifications in `quorune/`.

use std::collections::BTreeSet;
use std::fmt::Write as _;

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str,
    exact_u16, exact_u64, is_version_one,
};
use super::costs::{
    checked_mana_vector, fold_singleton_subtypes_all, parse_printed_mana_cost,
    require_matching_ordinary_cost_text,
};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate;
use crate::game::artifacts::cast_permissions::{
    AlternativeCastCondition, CastPermission, CastRestriction, ExileCastTiming, FlashCondition,
    TopOfLibraryFilter,
};
use crate::game::artifacts::cost::{
    ExtendedManaCost, SpecialManaSymbol, parse_special_mana_symbol,
};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use crate::game::artifacts::{AbilityKind, CardType, ManaColor, ManaCost};
use crate::game::state::Zone;

pub(crate) const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

const FLASH_CAST_PERMISSION_HANDLER_ID: &str = "ability.static.flash.v1";
const FLASH_CAPABILITY: &str = "timing.cast.printed_flash";
const FLASH_TEMPLATE_ID: &str = "printed-flash-cast-permission-v1";

const CONDITIONAL_FLASH_PERMISSION_HANDLER_ID: &str = "ability.static.conditional-flash.v1";
const CONDITIONAL_FLASH_CAPABILITY: &str = "timing.cast.conditional_self_flash";

const FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-mana.v1";
const FLASHBACK_CAPABILITY: &str = "casting.flashback.fixed_mana";
const FLASHBACK_TEMPLATE_ID: &str = "ordinary-fixed-mana-flashback-v1";
const COMMANDER_FLASHBACK_HANDLER_ID: &str = "casting.flashback.owned-commander-reduction.v1";

const SACRIFICE_FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-creature-sacrifice.v1";
const SACRIFICE_FLASHBACK_CAPABILITY: &str = "casting.flashback.fixed_creature_sacrifice";
const TAP_FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-tap-creatures.v1";

const SELF_PUBLIC_ZONE_CAST_HANDLER_ID: &str = "permission.cast.self-public-zones.v1";
const SELF_PUBLIC_ZONE_CAST_CAPABILITY: &str = "casting.zone.self_public_repeatable";
const SELF_PUBLIC_ZONE_CAST_EVENT: &str = "cast.zone.permission";
const SELF_PUBLIC_ZONE_CAST_TEMPLATE_ID: &str = "self-public-zone-cast-v1";
const SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID: &str =
    "permission.cast.self-zone-controlled-subtype.v1";
const SELF_ZONE_PUBLIC_STATE_HANDLER_ID: &str = "permission.cast.self-zone-public-state.v1";
const GRANTED_ESCAPE_HANDLER_ID: &str = "permission.cast.source-granted-escape.v1";

const TOP_OF_LIBRARY_HANDLER_ID: &str = "permission.cast.top-of-library.v1";
const TOP_OF_LIBRARY_CAPABILITY: &str = "casting.zone.top_of_library";
const LIBRARY_TOP_ACTION_HANDLER_ID: &str = "permission.action.library-top-action.v1";
const LIBRARY_TOP_ACTION_CAPABILITY: &str = "library.action.top.static";

const DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID: &str =
    "ability.static.declare-attackers-cast-restriction.v1";
const DECLARE_ATTACKERS_RESTRICTION_CAPABILITY: &str =
    "casting.restriction.declare_attackers_window";
const SELF_CAST_RESTRICTION_HANDLER_ID: &str = "ability.static.self-cast-restriction.v1";
const SELF_CAST_RESTRICTION_CAPABILITY: &str = "casting.restriction.self_fixed_public_condition";

const CAST_FROM_EXILE_HANDLER_ID: &str = "permission.cast.from-exile.v1";
const CAST_FROM_EXILE_CAPABILITY: &str = "casting.zone.from_exile";

const FIXED_CAST_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
const FIXED_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_public";
const FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_zone_cast";
const SNEAK_COMBAT_ENTRY_CAPABILITY: &str = "combat.entry.lifecycle.fixed_public";
const ESCAPE_EXILE_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_exile";
const RETRACE_DISCARD_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_discard";

const EVOKE_HANDLER_ID: &str = "casting.evoke.fixed-mana.v1";
const EVOKE_CAPABILITY_ID: &str = "casting.evoke.fixed_mana";

const BESTOW_HANDLER_ID: &str = "casting.bestow.fixed-mana.v1";
const BESTOW_CAPABILITY_ID: &str = "casting.bestow.fixed_mana";

const FIXED_PUBLIC_ALT_COST_HANDLER_ID: &str = "casting.alternative-cost.fixed-public.v1";
const FIXED_PUBLIC_ALT_COST_CAPABILITY: &str = "casting.alternative_cost.fixed_public";

const CONVOKE_HANDLER_ID: &str = "casting.payment.convoke.v1";
const CONVOKE_CAPABILITY: &str = "casting.payment.convoke";
const CONVOKE_TEMPLATE_ID: &str = "ordinary-convoke-payment-v1";

const DELVE_HANDLER_ID: &str = "casting.payment.delve.v1";
const DELVE_CAPABILITY: &str = "casting.payment.delve";
const DELVE_TEMPLATE_ID: &str = "ordinary-delve-payment-v1";

const IMPROVISE_HANDLER_ID: &str = "casting.payment.improvise.v1";
const IMPROVISE_CAPABILITY: &str = "casting.payment.improvise";
const IMPROVISE_TEMPLATE_ID: &str = "ordinary-improvise-payment-v1";

const ASSIST_HANDLER_ID: &str = "casting.payment.assist.v1";
const ASSIST_CAPABILITY: &str = "casting.payment.assist";
const ASSIST_TEMPLATE_ID: &str = "ordinary-assist-payment-v1";

const AFFINITY_V1_HANDLER_ID: &str = "casting.payment.affinity-artifacts.v1";
const AFFINITY_V1_CAPABILITY: &str = "casting.payment.affinity_artifacts";
const AFFINITY_V2_HANDLER_ID: &str = "casting.payment.affinity.v2";
const AFFINITY_V2_CAPABILITY: &str = "casting.payment.affinity";
const AFFINITY_V2_TEMPLATE_ID: &str = "typed-affinity-effective-query-v2";

const EMERGE_HANDLER_ID: &str = "casting.cost.emerge.fixed-mana.v1";
const EMERGE_CAPABILITY: &str = "casting.alternative_cost.emerge_fixed_mana";
const EMERGE_ARTIFACT_CAPABILITY: &str = "casting.alternative_cost.emerge_from_artifact";

const MORPH_HANDLER_ID: &str = "casting.morph.fixed-mana.v1";
const MEGAMORPH_HANDLER_ID: &str = "casting.megamorph.fixed-mana.v1";
const DISGUISE_HANDLER_ID: &str = "casting.disguise.fixed-mana.v1";
const CLOAK_HANDLER_ID: &str = "casting.cloak.fixed-mana.v1";
const NONMANA_MORPH_HANDLER_ID: &str = "casting.morph.fixed-nonmana.v1";
const VARIABLE_X_MORPH_HANDLER_ID: &str = "casting.morph.variable-x.v1";
const VARIABLE_X_MEGAMORPH_HANDLER_ID: &str = "casting.megamorph.variable-x.v1";
const VARIABLE_X_DISGUISE_HANDLER_ID: &str = "casting.disguise.variable-x.v1";

const INTRINSIC_COUNTER_PROHIBITION_TEMPLATE: &str = "intrinsic-spell-counter-prohibition-v1";
const INTRINSIC_COUNTER_PROHIBITION_CAPABILITY: &str = "stack.counter.prohibition.intrinsic";

const OVERLOAD_CAPABILITY: &str = "casting.alternative_cost.overload_fixed_mana";

const CAST_PERMISSION_HANDLERS: &[&str] = &[
    FLASH_CAST_PERMISSION_HANDLER_ID,
    CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    COMMANDER_FLASHBACK_HANDLER_ID,
    SACRIFICE_FLASHBACK_HANDLER_ID,
    TAP_FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_HANDLER_ID,
    SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID,
    SELF_ZONE_PUBLIC_STATE_HANDLER_ID,
    GRANTED_ESCAPE_HANDLER_ID,
    TOP_OF_LIBRARY_HANDLER_ID,
    LIBRARY_TOP_ACTION_HANDLER_ID,
    DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID,
    SELF_CAST_RESTRICTION_HANDLER_ID,
    CAST_FROM_EXILE_HANDLER_ID,
    FIXED_CAST_LIFECYCLE_HANDLER_ID,
    EVOKE_HANDLER_ID,
    BESTOW_HANDLER_ID,
    FIXED_PUBLIC_ALT_COST_HANDLER_ID,
    CONVOKE_HANDLER_ID,
    DELVE_HANDLER_ID,
    IMPROVISE_HANDLER_ID,
    ASSIST_HANDLER_ID,
    AFFINITY_V1_HANDLER_ID,
    AFFINITY_V2_HANDLER_ID,
    EMERGE_HANDLER_ID,
    MORPH_HANDLER_ID,
    MEGAMORPH_HANDLER_ID,
    DISGUISE_HANDLER_ID,
    CLOAK_HANDLER_ID,
    NONMANA_MORPH_HANDLER_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VARIABLE_X_MEGAMORPH_HANDLER_ID,
    VARIABLE_X_DISGUISE_HANDLER_ID,
];

const STRICT_HANDLERS: &[&str] = &[
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_HANDLER_ID,
];

const ZERO_MANA: ManaCost = ManaCost {
    generic: 0,
    colored: [0; 6],
};

// ---------------------------------------------------------------------------
// Shared carrier / source-line / key validators (reused by `costs.rs`)
// ---------------------------------------------------------------------------

pub(crate) fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

pub(crate) fn is_valid_instance_id(value: &str) -> bool {
    !value.is_empty()
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'-'))
}

fn has_capability(ability: &AbilityIR, cap: &str) -> bool {
    ability.has_capability(cap)
}

/// Return the unique handler descriptor on a closed, trusted, side-effect-free ability.
pub(crate) fn closed_carrier<'a>(
    ability: &'a AbilityIR,
    handler_ids: &[&str],
    event: Option<&str>,
    active_zone: Option<&str>,
    capabilities: &[&str],
) -> LoweringResult<Option<&'a Map<String, Value>>> {
    let matching: Vec<&'a Value> = ability
        .handlers
        .iter()
        .filter(|row| {
            row.get("handler_id")
                .and_then(Value::as_str)
                .is_some_and(|id| handler_ids.contains(&id))
        })
        .collect();
    if matching.is_empty() {
        return Ok(None);
    }
    if matching.len() != 1
        || ability.handlers.len() != 1
        || event.is_some_and(|expected| ability.event != expected)
        || active_zone.is_some_and(|expected| ability.active_zone != expected)
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "Handler {handler_ids:?} requires a single closed trusted carrier"
        )));
    }
    if !capabilities.iter().all(|cap| has_capability(ability, cap)) {
        return Err(LoweringError::native(format!(
            "Handler {handler_ids:?} lacks required capabilities {capabilities:?}"
        )));
    }
    let descriptor = matching[0].as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "Handler {handler_ids:?} descriptor must be an object"
        ))
    })?;
    Ok(Some(descriptor))
}

pub(crate) fn validate_complete_card_carrier(
    descriptor: &Map<String, Value>,
    expected_keys: &[&str],
    handler_id: &str,
    event: &str,
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(descriptor, expected_keys)
        || exact_str(&descriptor["handler_id"], label)? != handler_id
        || !is_version_one(&descriptor["schema_version"])
        || exact_str(&descriptor["event"], label)? != event
        || !exact_bool(&descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD], label)?
    {
        return Err(LoweringError::native(format!(
            "{label} requires a closed complete-card v1 carrier"
        )));
    }
    Ok(())
}

/// Validate `ability_id == "ab{line_index + 1}"` and nonempty `oracle_line`, returning 1-based line.
pub(crate) fn validate_ab_line<'a>(
    spec: &'a Map<String, Value>,
    label: &str,
) -> LoweringResult<(u64, &'a str)> {
    let line_index = exact_u64(&spec["line_index"], label)?;
    let ability_id = exact_str(&spec["ability_id"], label)?;
    let line = line_index
        .checked_add(1)
        .ok_or_else(|| LoweringError::native(format!("{label} line_index overflow")))?;
    if ability_id != format!("ab{line}") {
        return Err(LoweringError::native(format!(
            "{label} ability ID does not match its source line"
        )));
    }
    let oracle_line = exact_str(&spec["oracle_line"], label)?;
    if oracle_line.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} Oracle line is required"
        )));
    }
    Ok((line, oracle_line))
}

pub(crate) fn verify_front_source_line(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    line: u64,
    oracle_line: &str,
    label: &str,
) -> LoweringResult<()> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native(format!(
            "{label} requires a single normal verified front face"
        ))
    })?;
    if face.face_id != "front"
        || !ctx.is_current_face(ability)
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(format!(
            "{label} requires a single normal verified front face"
        )));
    }
    let oracle_lines: Vec<&str> = face.oracle_text.lines().collect();
    let idx = usize::try_from(line).ok().and_then(|n| n.checked_sub(1));
    let expected_ability_id = format!("static:front:n{line}");
    if idx.and_then(|i| oracle_lines.get(i).copied()) != Some(oracle_line)
        || ability.source_line() != u32::try_from(line).ok()
        || ability.ability_id != expected_ability_id
    {
        return Err(LoweringError::native(format!(
            "{label} does not match its verified printed source line"
        )));
    }
    Ok(())
}

pub(crate) fn char_slice(text: &str, start: usize, end: usize) -> Option<&str> {
    if start >= end {
        return None;
    }
    let mut byte_start = None;
    let mut byte_end = None;
    for (char_idx, (byte_idx, _)) in text.char_indices().enumerate() {
        if char_idx == start {
            byte_start = Some(byte_idx);
        }
        if char_idx == end {
            byte_end = Some(byte_idx);
            break;
        }
    }
    let char_count = text.chars().count();
    let start_b = byte_start?;
    let end_b = if end == char_count {
        text.len()
    } else {
        byte_end?
    };
    Some(&text[start_b..end_b])
}

pub(crate) fn source_span(ability: &AbilityIR) -> Option<(usize, usize, u64)> {
    let span = ability.provenance.get("source_span")?.as_object()?;
    let start = usize::try_from(span.get("start")?.as_u64()?).ok()?;
    let end = usize::try_from(span.get("end")?.as_u64()?).ok()?;
    let line = span.get("line")?.as_u64()?;
    Some((start, end, line))
}

/// Remove parenthetical reminder clauses and normalize surrounding whitespace.
pub(crate) fn without_parenthetical_reminder(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut depth = 0usize;
    for ch in text.chars() {
        match ch {
            '(' => depth += 1,
            ')' => {
                depth = depth.saturating_sub(1);
            }
            _ if depth == 0 => out.push(ch),
            _ => {}
        }
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn is_intrinsically_uncounterable_spell(text: &str) -> bool {
    let normalized = text.trim().trim_end_matches('.').to_ascii_lowercase();
    normalized == "this spell cannot be countered" || normalized == "this spell can't be countered"
}

fn parse_self_public_zones_from_text(text: &str) -> Option<Vec<Zone>> {
    let cleaned = without_parenthetical_reminder(text);
    let lowered = cleaned.trim().trim_end_matches('.').to_ascii_lowercase();
    let tail = lowered.strip_prefix("you may cast this card from ")?;
    let parts: Vec<&str> = tail.split(" or from ").collect();
    if parts.is_empty() || parts.len() > 2 {
        return None;
    }
    let mut names = Vec::with_capacity(parts.len());
    for part in parts {
        let zone_name = match part.trim() {
            "your graveyard" => "graveyard",
            "exile" => "exile",
            _ => return None,
        };
        if names.contains(&zone_name) {
            return None;
        }
        names.push(zone_name);
    }
    names.sort_unstable();
    Some(
        names
            .into_iter()
            .map(|name| match name {
                "exile" => Zone::Exile,
                _ => Zone::Graveyard,
            })
            .collect(),
    )
}

fn require_exact_capability_set(ability: &AbilityIR, expected: &[&str]) -> bool {
    ability.capability_dependencies.len() == expected.len()
        && expected
            .iter()
            .all(|cap| ability.capability_dependencies.iter().any(|item| item == cap))
}

fn require_exact_coverage_set(ability: &AbilityIR, expected: &[&str]) -> bool {
    ability.coverage.len() == expected.len()
        && expected
            .iter()
            .all(|tag| ability.coverage.iter().any(|item| item == tag))
}

fn wrap_permission(permission: CastPermission) -> LoweringResult<Option<AbilityKind>> {
    permission
        .validate()
        .map_err(|msg| LoweringError::native(msg.to_string()))?;
    Ok(Some(AbilityKind::CastPermission { permission }))
}

fn verify_payment_zone(ability: &AbilityIR, label: &str) -> LoweringResult<()> {
    if !matches!(ability.active_zone.as_str(), "stack" | "all") {
        return Err(LoweringError::native(format!(
            "{label} requires active_zone 'stack' or 'all'"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Public entry point
// ---------------------------------------------------------------------------

/// Return one source-verified `AbilityKind::CastPermission` or `Ok(None)` for unrelated abilities.
pub fn lower_cast_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 5 {
        return Ok(None);
    }
    if ctx.schema_version >= 6
        && ability.template_id() == Some(INTRINSIC_COUNTER_PROHIBITION_TEMPLATE)
    {
        return lower_intrinsic_counter_prohibition(ctx, ability);
    }

    let matching: Vec<&Value> = ability
        .handlers
        .iter()
        .filter(|row| {
            row.get("handler_id")
                .and_then(Value::as_str)
                .is_some_and(|id| CAST_PERMISSION_HANDLERS.contains(&id))
        })
        .collect();
    if matching.is_empty() {
        return Ok(None);
    }
    let first_id = matching[0]
        .get("handler_id")
        .and_then(Value::as_str)
        .unwrap_or("");

    if STRICT_HANDLERS.contains(&first_id) {
        let Some(descriptor) = closed_carrier(ability, STRICT_HANDLERS, None, None, &[])? else {
            return Ok(None);
        };
        if !ctx.face.is_some_and(|face| face.face_id == "front") {
            return Err(LoweringError::native(
                "Native cast permission requires a single closed face-local authority",
            ));
        }
        return match first_id {
            FLASH_CAST_PERMISSION_HANDLER_ID => lower_printed_flash(ctx, ability, descriptor),
            SELF_PUBLIC_ZONE_CAST_HANDLER_ID => lower_self_public_cast(ctx, ability, descriptor),
            _ => lower_fixed_flashback(ctx, ability, descriptor),
        };
    }

    if ctx.schema_version < 6 || matching.len() != 1 {
        return Ok(None);
    }
    let raw = matching[0].as_object().ok_or_else(|| {
        LoweringError::native("Cast permission handler descriptor must be an object")
    })?;
    match first_id {
        CONDITIONAL_FLASH_PERMISSION_HANDLER_ID => lower_conditional_flash(ability),
        FIXED_CAST_LIFECYCLE_HANDLER_ID => lower_fixed_lifecycle(ctx, ability, raw),
        EVOKE_HANDLER_ID => lower_evoke_permission(ctx, ability, raw),
        BESTOW_HANDLER_ID => lower_bestow_permission(ctx, ability, raw),
        FIXED_PUBLIC_ALT_COST_HANDLER_ID => lower_alternative_fixed_mana(ctx, ability, raw),
        SACRIFICE_FLASHBACK_HANDLER_ID => lower_sacrifice_flashback(ctx, ability),
        TAP_FLASHBACK_HANDLER_ID => lower_tap_flashback(ctx, ability),
        COMMANDER_FLASHBACK_HANDLER_ID => Err(LoweringError::native(
            "Owned-commander-reduced Flashback has no reduction field on CastPermission::Flashback yet",
        )),
        SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID => Err(LoweringError::native(
            "Self-zone cast permission with controlled_subtypes_any requires CastPermission subtype-condition support",
        )),
        SELF_ZONE_PUBLIC_STATE_HANDLER_ID => Err(LoweringError::native(
            "Public-state self-zone cast permission requires CastPermission source_condition support",
        )),
        GRANTED_ESCAPE_HANDLER_ID => Err(LoweringError::native(
            "Source-granted Escape requires dynamic printed-cost Escape permission support",
        )),
        NONMANA_MORPH_HANDLER_ID => Err(LoweringError::native(
            "Nonmana Morph requires nonmana additional-cost support on CastPermission::Morph",
        )),
        VARIABLE_X_MORPH_HANDLER_ID
        | VARIABLE_X_MEGAMORPH_HANDLER_ID
        | VARIABLE_X_DISGUISE_HANDLER_ID => Err(LoweringError::native(format!(
            "Variable-X face-down handler {first_id:?} is not yet represented on CastPermission"
        ))),
        CONVOKE_HANDLER_ID => lower_simple_payment_keyword(
            ability,
            CONVOKE_HANDLER_ID,
            CONVOKE_CAPABILITY,
            Some(CONVOKE_TEMPLATE_ID),
            "convoke",
            "Native Convoke",
            CastPermission::Convoke,
        ),
        DELVE_HANDLER_ID => lower_simple_payment_keyword(
            ability,
            DELVE_HANDLER_ID,
            DELVE_CAPABILITY,
            Some(DELVE_TEMPLATE_ID),
            "delve",
            "Native Delve",
            CastPermission::Delve,
        ),
        IMPROVISE_HANDLER_ID => lower_simple_payment_keyword(
            ability,
            IMPROVISE_HANDLER_ID,
            IMPROVISE_CAPABILITY,
            Some(IMPROVISE_TEMPLATE_ID),
            "improvise",
            "Native Improvise",
            CastPermission::Improvise,
        ),
        ASSIST_HANDLER_ID => lower_simple_payment_keyword(
            ability,
            ASSIST_HANDLER_ID,
            ASSIST_CAPABILITY,
            Some(ASSIST_TEMPLATE_ID),
            "assist",
            "Native Assist",
            CastPermission::Assist,
        ),
        AFFINITY_V1_HANDLER_ID => lower_affinity_v1(ability),
        AFFINITY_V2_HANDLER_ID => lower_affinity_v2(ctx, ability),
        EMERGE_HANDLER_ID => lower_emerge_permission(ability),
        MORPH_HANDLER_ID | MEGAMORPH_HANDLER_ID | DISGUISE_HANDLER_ID | CLOAK_HANDLER_ID => {
            super::face_down::lower_any_face_down_permission(ability)
        }
        TOP_OF_LIBRARY_HANDLER_ID => lower_top_of_library(ability),
        LIBRARY_TOP_ACTION_HANDLER_ID => lower_library_top_action(ability),
        DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID => lower_declare_attackers_restriction(ability),
        SELF_CAST_RESTRICTION_HANDLER_ID => lower_self_cast_restriction(ability),
        CAST_FROM_EXILE_HANDLER_ID => lower_cast_from_exile(ability),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Intrinsic counter prohibition & Flash
// ---------------------------------------------------------------------------

fn lower_intrinsic_counter_prohibition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let text = &face.oracle_text;
    let slice = char_slice(text, start, end).ok_or_else(|| {
        LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        )
    })?;
    let prefix_lines = text.chars().take(start).filter(|&c| c == '\n').count() as u64 + 1;
    let expected_ability_id = format!("static:front:n{line}");
    let expected_key = format!("{}:{expected_ability_id}", ctx.record.oracle_id);
    if face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
        || !ctx.is_current_face(ability)
        || line != prefix_lines
        || ability.ability_id != expected_ability_id
        || ability.key != expected_key
        || ability.event != "continuous"
        || ability.active_zone != "stack"
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
        || !require_exact_capability_set(ability, &[INTRINSIC_COUNTER_PROHIBITION_CAPABILITY])
        || !require_exact_coverage_set(
            ability,
            &["generated_oracle_ir", "activated_ability", "counter"],
        )
    {
        return Err(LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        ));
    }

    let prev_is_boundary = start == 0 || text.chars().nth(start - 1) == Some('\n');
    let next_is_boundary = matches!(text.chars().nth(end), None | Some('\n'));
    if !prev_is_boundary
        || !next_is_boundary
        || !is_intrinsically_uncounterable_spell(&without_parenthetical_reminder(slice))
    {
        return Err(LoweringError::native(
            "Intrinsic counter prohibition does not match the complete printed line",
        ));
    }
    wrap_permission(CastPermission::CannotBeCountered)
}

fn parse_flash_condition(raw: &str) -> Option<FlashCondition> {
    match raw {
        "your_turn" => Some(FlashCondition::YourTurn),
        "not_your_turn" => Some(FlashCondition::NotYourTurn),
        "opponent_turn" => Some(FlashCondition::OpponentTurn),
        "cast_another_spell_this_turn" => Some(FlashCondition::CastAnotherSpellThisTurn),
        "life_lost_this_turn" => Some(FlashCondition::LifeLostThisTurn),
        "opponent_controls_creature" => Some(FlashCondition::OpponentControlsCreature),
        _ => None,
    }
}

fn is_printed_flash_source_slice(slice: &str) -> bool {
    let cleaned = without_parenthetical_reminder(slice);
    if cleaned.eq_ignore_ascii_case("flash") {
        return true;
    }
    // Accept CR 702.8 multi-keyword lines where source_span covers the whole line,
    // e.g. "Flash; convoke (...)" or "Flash, haste", while rejecting conditional or prose lines.
    let mut parts = cleaned.split([';', ',']).map(str::trim);
    let Some(first) = parts.next() else {
        return false;
    };
    if !first.eq_ignore_ascii_case("flash") {
        return false;
    }
    let rest: Vec<&str> = parts.collect();
    !rest.is_empty()
        && rest.iter().all(|part| {
            !part.is_empty()
                && part.split_whitespace().count() <= 3
                && part
                    .chars()
                    .all(|ch| ch.is_ascii_alphabetic() || ch == ' ' || ch == '-')
        })
}

fn lower_printed_flash(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Printed Flash timing requires a verified front face")
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        )
    })?;
    let slice = char_slice(&face.oracle_text, start, end).ok_or_else(|| {
        LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        )
    })?;
    let perm = descriptor
        .get("permission")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "Printed Flash timing does not match the stock single-face source row",
            )
        })?;
    if line == 0
        || ability.event != "cast.permission"
        || ability.active_zone != "playable"
        || !require_exact_capability_set(ability, &[FLASH_CAPABILITY])
        || !has_exact_keys(
            descriptor,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || descriptor["event"].as_str() != Some("cast.permission")
        || descriptor["handler_id"].as_str() != Some(FLASH_CAST_PERMISSION_HANDLER_ID)
        || !is_version_one(&descriptor["schema_version"])
        || !is_version_one(&perm["schema_version"])
        || perm.get("scope").and_then(Value::as_str) != Some("this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }

    if perm.contains_key("condition") {
        if ctx.schema_version < 6
            || !has_exact_keys(perm, &["schema_version", "scope", "timing", "condition"])
            || ability.ability_id != format!("static:front:n{line}:flash")
        {
            return Err(LoweringError::native(
                "Conditional Flash requires schema-v6 and a closed condition",
            ));
        }
        let cond_str = exact_str(&perm["condition"], "Conditional Flash condition")?;
        let condition = parse_flash_condition(cond_str).ok_or_else(|| {
            LoweringError::native(format!(
                "Conditional Flash condition {cond_str:?} is outside the closed family"
            ))
        })?;
        return wrap_permission(CastPermission::FlashWithCondition { condition });
    }

    if !is_printed_flash_source_slice(slice)
        || ability.ability_id != format!("static:front:n{line}:flash")
        || ability.template_id() != Some(FLASH_TEMPLATE_ID)
        || !has_exact_keys(perm, &["schema_version", "scope", "timing"])
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }
    wrap_permission(CastPermission::PrintedFlash)
}

fn lower_conditional_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CONDITIONAL_FLASH_PERMISSION_HANDLER_ID],
        Some("cast.permission"),
        None,
        &[CONDITIONAL_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "source_condition"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Conditional Flash permission requires a closed v1 carrier",
        ));
    }
    let cond = checked["source_condition"].as_object().ok_or_else(|| {
        LoweringError::native("Conditional Flash source_condition must be an object")
    })?;
    let cond_ver = cond.get("schema_version").and_then(Value::as_u64);
    let cond_kind = cond.get("kind").and_then(Value::as_str);
    let amount = cond.get("amount").and_then(Value::as_u64);
    let counter_null = cond.get("counter_name").is_some_and(Value::is_null);

    let condition = if cond_ver == Some(1)
        && has_exact_keys(cond, &["schema_version", "kind", "amount", "counter_name"])
        && counter_null
    {
        match (cond_kind, amount) {
            (Some("controller_turn"), Some(0)) => FlashCondition::YourTurn,
            (Some("other_turn"), Some(0)) => FlashCondition::NotYourTurn,
            (Some("controller_spell_cast_count_at_least"), Some(1)) => {
                FlashCondition::CastAnotherSpellThisTurn
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "Conditional Flash source_condition kind {cond_kind:?} (amount={amount:?}) is outside FlashCondition"
                )));
            }
        }
    } else {
        return Err(LoweringError::native(format!(
            "Conditional Flash source_condition schema_version {cond_ver:?} kind {cond_kind:?} is outside FlashCondition"
        )));
    };
    wrap_permission(CastPermission::FlashWithCondition { condition })
}

// ---------------------------------------------------------------------------
// Flashback (fixed mana, sacrifice, tap)
// ---------------------------------------------------------------------------

fn lower_fixed_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "cast.cost"
        || ability.active_zone != "all"
        || ability.template_id() != Some(FLASHBACK_TEMPLATE_ID)
        || !require_exact_capability_set(ability, &[FLASHBACK_CAPABILITY])
        || !has_exact_keys(
            descriptor,
            &[
                "event",
                "handler_id",
                "schema_version",
                "flashback",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            ],
        )
        || descriptor["event"].as_str() != Some("cast.cost")
        || !is_version_one(&descriptor["schema_version"])
        || descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
    {
        return Err(LoweringError::native(
            "Flashback requires the trusted fixed-mana cast-cost carrier",
        ));
    }
    let proof = descriptor["flashback"].as_object().ok_or_else(|| {
        LoweringError::native("Flashback requires a closed flashback descriptor object")
    })?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "life_payment",
        ],
    ) || !is_version_one(&proof["schema_version"])
        || !proof["life_payment"].is_null()
    {
        return Err(LoweringError::native(
            "Flashback is outside the bound fixed-mana-only source line",
        ));
    }
    let (line, oracle_line) = validate_ab_line(proof, "Flashback")?;
    let cost_text = exact_str(&proof["cost_text"], "Flashback cost_text")?;
    let mana = checked_mana_vector(&proof["mana_cost"], true, "Flashback")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Flashback")?;

    let cleaned = without_parenthetical_reminder(oracle_line);
    if !cleaned
        .to_ascii_lowercase()
        .starts_with("flashback ")
    {
        return Err(LoweringError::native(
            "Flashback Oracle line does not match fixed-mana Flashback grammar",
        ));
    }

    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Flashback is outside the bound fixed-mana-only source line")
    })?;
    let oracle_lines: Vec<&str> = face.oracle_text.lines().collect();
    let idx = usize::try_from(line).ok().and_then(|n| n.checked_sub(1));
    if idx.and_then(|i| oracle_lines.get(i).copied()) != Some(oracle_line)
        || ability.source_line() != u32::try_from(line).ok()
        || ability.ability_id != format!("static:front:n{line}")
    {
        return Err(LoweringError::native(
            "Flashback is outside the bound fixed-mana-only source line",
        ));
    }
    wrap_permission(CastPermission::Flashback { mana })
}

fn lower_sacrifice_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[SACRIFICE_FLASHBACK_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[SACRIFICE_FLASHBACK_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "flashback",
        ],
        SACRIFICE_FLASHBACK_HANDLER_ID,
        "cast.cost",
        "Sacrifice Flashback",
    )?;
    let spec = checked["flashback"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Sacrifice Flashback descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "ability_id", "line_index", "oracle_line"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Sacrifice Flashback descriptor has unexpected fields",
        ));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Sacrifice Flashback")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Sacrifice Flashback")?;
    let cleaned = without_parenthetical_reminder(oracle_line)
        .trim_end_matches('.')
        .to_ascii_lowercase();
    if cleaned != "flashback—sacrifice three creatures"
        && cleaned != "flashback–sacrifice three creatures"
    {
        return Err(LoweringError::native(
            "Sacrifice Flashback requires 'Flashback—Sacrifice three creatures'",
        ));
    }
    let object_cost = SelectedCost {
        operation: SelectedOperation::Sacrifice,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count: 3,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }),
    };
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana: ZERO_MANA,
        object_cost,
        condition: AlternativeCastCondition::Always,
    })
}

fn lower_tap_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[TAP_FLASHBACK_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FLASHBACK_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "flashback",
        ],
        TAP_FLASHBACK_HANDLER_ID,
        "cast.cost",
        "Tap Flashback",
    )?;
    let spec = checked["flashback"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Tap Flashback descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "ability_id", "line_index", "oracle_line"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Tap Flashback descriptor has unexpected fields",
        ));
    }
    let (line, oracle_line) = validate_ab_line(spec, "Tap Flashback")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Tap Flashback")?;
    let cleaned = without_parenthetical_reminder(oracle_line)
        .trim_end_matches('.')
        .to_ascii_lowercase();
    if cleaned != "flashback—tap three untapped white creatures you control"
        && cleaned != "flashback–tap three untapped white creatures you control"
    {
        return Err(LoweringError::native(
            "Tap Flashback requires 'Flashback—Tap three untapped white creatures you control'",
        ));
    }
    let object_cost = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count: 3,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            types_all: vec![CardType::Creature],
            colors_all: vec![ManaColor::White],
            ..ObjectPredicate::default()
        }),
    };
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana: ZERO_MANA,
        object_cost,
        condition: AlternativeCastCondition::Always,
    })
}

// ---------------------------------------------------------------------------
// Public zones, top of library, cast from exile
// ---------------------------------------------------------------------------

fn lower_self_public_cast(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    let slice = char_slice(&face.oracle_text, start, end).ok_or_else(|| {
        LoweringError::native("Public-zone cast permission must bind its exact source and face")
    })?;
    if line == 0
        || ability.ability_id != format!("static:front:n{line}")
        || ability.event != SELF_PUBLIC_ZONE_CAST_EVENT
        || ability.active_zone != "all"
        || ability.template_id() != Some(SELF_PUBLIC_ZONE_CAST_TEMPLATE_ID)
        || !require_exact_capability_set(ability, &[SELF_PUBLIC_ZONE_CAST_CAPABILITY])
    {
        return Err(LoweringError::native(
            "Public-zone cast permission must bind its exact source and face",
        ));
    }
    if !has_exact_keys(
        descriptor,
        &[
            "handler_id",
            "schema_version",
            "event",
            "source_zones",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        ],
    ) || descriptor["handler_id"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_HANDLER_ID)
        || !is_version_one(&descriptor["schema_version"])
        || descriptor["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
        || !exact_bool(&descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD], "self public cast")?
    {
        return Err(LoweringError::native(
            "Self public-zone casting permission identity changed",
        ));
    }
    let raw_zones = descriptor["source_zones"].as_array().ok_or_else(|| {
        LoweringError::native("Self casting requires distinct canonical public source zones")
    })?;
    if raw_zones.is_empty() || raw_zones.len() > 2 {
        return Err(LoweringError::native(
            "Self casting requires distinct canonical public source zones",
        ));
    }
    let mut zone_names = Vec::with_capacity(raw_zones.len());
    for raw in raw_zones {
        let name = exact_str(raw, "source_zones entry")?;
        if !matches!(name, "graveyard" | "exile") {
            return Err(LoweringError::native(
                "Self casting requires distinct canonical public source zones",
            ));
        }
        zone_names.push(name);
    }
    let mut sorted = zone_names.clone();
    sorted.sort_unstable();
    sorted.dedup();
    if sorted != zone_names {
        return Err(LoweringError::native(
            "Self casting requires distinct canonical public source zones",
        ));
    }
    let zones: Vec<Zone> = zone_names
        .into_iter()
        .map(|name| match name {
            "exile" => Zone::Exile,
            _ => Zone::Graveyard,
        })
        .collect();
    if parse_self_public_zones_from_text(slice).as_deref() != Some(zones.as_slice()) {
        return Err(LoweringError::native(
            "Public-zone cast permission does not match its source line",
        ));
    }
    wrap_permission(CastPermission::PrintedPublicZones { zones })
}

fn lower_top_of_library(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[TOP_OF_LIBRARY_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("battlefield"),
        &[TOP_OF_LIBRARY_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "filter"])
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
    {
        return Err(LoweringError::native(
            "PlayFromTopOfLibrary requires a closed v1 carrier",
        ));
    }
    let filter_str = exact_str(&checked["filter"], "PlayFromTopOfLibrary filter")?;
    let filter = match filter_str {
        "any" => TopOfLibraryFilter::Any,
        "lands" => TopOfLibraryFilter::Lands,
        "nonland" => TopOfLibraryFilter::Nonland,
        "spell" => TopOfLibraryFilter::Spell,
        other => {
            let card_type = card_type_from_name(other).ok_or_else(|| {
                LoweringError::native(format!(
                    "PlayFromTopOfLibrary filter {other:?} is outside the closed family"
                ))
            })?;
            TopOfLibraryFilter::CardType { card_type }
        }
    };
    wrap_permission(CastPermission::PlayFromTopOfLibrary { filter })
}

fn is_unqualified_land_query(value: &Value) -> bool {
    const QUERY_KEYS: &[&str] = &[
        "colors_all",
        "colors_any",
        "controller",
        "exclude_ref",
        "excluded_types",
        "include_phased_out",
        "keywords_all",
        "known_to_actor",
        "owner",
        "subtypes_all",
        "supertypes_all",
        "tapped",
        "token",
        "types_all",
        "types_any",
        "zones",
    ];
    let Some(query) = value.as_object() else {
        return false;
    };
    if !has_exact_keys(query, QUERY_KEYS) {
        return false;
    }
    let types_all_is_land = query["types_all"]
        .as_array()
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("land"));
    let empty_arrays = [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_any",
        "zones",
    ]
    .iter()
    .all(|key| query[*key].as_array().is_some_and(Vec::is_empty));
    let null_fields = [
        "controller",
        "exclude_ref",
        "known_to_actor",
        "owner",
        "tapped",
        "token",
    ]
    .iter()
    .all(|key| query[*key].is_null());
    types_all_is_land
        && empty_arrays
        && null_fields
        && query["include_phased_out"].as_bool() == Some(false)
}

fn lower_library_top_action(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[LIBRARY_TOP_ACTION_HANDLER_ID],
        Some("action.permission"),
        Some("battlefield"),
        &[LIBRARY_TOP_ACTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &[
            "event",
            "handler_id",
            "land_queries",
            "schema_version",
            "spell_queries",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("action.permission")
    {
        return Err(LoweringError::native(
            "library-top-action permission requires a closed v1 carrier",
        ));
    }
    let spell_queries = checked["spell_queries"].as_array().ok_or_else(|| {
        LoweringError::native("library-top-action spell_queries must be an array")
    })?;
    if !spell_queries.is_empty() {
        return Err(LoweringError::native(
            "library-top-action with spell_queries requires top_of_library_cast_origin runtime hook",
        ));
    }
    let land_queries = checked["land_queries"].as_array().ok_or_else(|| {
        LoweringError::native("library-top-action land_queries must be an array")
    })?;
    if land_queries.len() != 1 || !is_unqualified_land_query(&land_queries[0]) {
        return Err(LoweringError::native(
            "library-top-action supports only a single unqualified land query",
        ));
    }
    wrap_permission(CastPermission::PlayFromTopOfLibrary {
        filter: TopOfLibraryFilter::Lands,
    })
}

fn lower_declare_attackers_restriction(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID],
        Some("cast.restriction"),
        Some("playable"),
        &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["event", "handler_id", "restriction", "schema_version"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.restriction")
    {
        return Err(LoweringError::native(
            "declare-attackers cast restriction requires a closed v1 carrier",
        ));
    }
    let restriction = checked["restriction"].as_object().ok_or_else(|| {
        LoweringError::native("declare-attackers cast restriction descriptor must be an object")
    })?;
    if !has_exact_keys(restriction, &["require_attacked", "schema_version"])
        || !is_version_one(&restriction["schema_version"])
    {
        return Err(LoweringError::native(
            "declare-attackers cast restriction requires closed v1 fields",
        ));
    }
    let require_attacked = exact_bool(
        &restriction["require_attacked"],
        "declare-attackers cast restriction require_attacked",
    )?;
    wrap_permission(CastPermission::RestrictedWindow {
        window: CastRestriction::DeclareAttackers { require_attacked },
    })
}

fn lower_self_cast_restriction(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[SELF_CAST_RESTRICTION_HANDLER_ID],
        Some("cast.restriction"),
        Some("playable"),
        &[SELF_CAST_RESTRICTION_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.restriction")
    {
        return Err(LoweringError::native(
            "self-cast restriction requires a closed v1 carrier",
        ));
    }
    let cond = checked
        .get("source_condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("self-cast restriction source_condition must be an object")
        })?;
    let cond_kind = exact_str(&cond["kind"], "self-cast restriction source_condition.kind")?;
    let version = checked
        .get("intrinsic_condition_version")
        .and_then(Value::as_u64);
    if version == Some(4) && cond_kind == "opponent_upkeep_window" {
        if !has_exact_keys(
            checked,
            &[
                "event",
                "handler_id",
                "intrinsic_condition_version",
                "schema_version",
                "source_condition",
            ],
        ) || !has_exact_keys(cond, &["kind", "schema_version", "window"])
            || !is_version_one(&cond["schema_version"])
        {
            return Err(LoweringError::native(
                "opponent_upkeep_window cast restriction requires closed v1 fields",
            ));
        }
        let window = match exact_str(&cond["window"], "opponent_upkeep_window window")? {
            "entire_turn" => CastRestriction::OpponentTurn,
            "during_upkeep" => CastRestriction::DuringOpponentUpkeep,
            "after_upkeep" => CastRestriction::AfterOpponentUpkeep,
            other => {
                return Err(LoweringError::native(format!(
                    "opponent_upkeep_window window {other:?} is outside the closed family"
                )));
            }
        };
        return wrap_permission(CastPermission::RestrictedWindow { window });
    }
    Err(LoweringError::native(format!(
        "self-cast restriction source_condition {cond_kind:?} (version {version:?}) is not yet represented on CastRestriction"
    )))
}

fn lower_cast_from_exile(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CAST_FROM_EXILE_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("all"),
        &[CAST_FROM_EXILE_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "timing", "mana_cost"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
    {
        return Err(LoweringError::native(
            "CastFromExile requires a closed v1 carrier",
        ));
    }
    let timing = match exact_str(&checked["timing"], "CastFromExile timing")? {
        "normal" => ExileCastTiming::Normal,
        "until_end_of_turn" => ExileCastTiming::UntilEndOfTurn,
        "next_turn" => ExileCastTiming::NextTurn,
        "while_exiled" => ExileCastTiming::WhileExiled,
        "may_play_land" => ExileCastTiming::MayPlayLand,
        other => {
            return Err(LoweringError::native(format!(
                "CastFromExile timing {other:?} is outside the closed family"
            )));
        }
    };
    let mana = match &checked["mana_cost"] {
        Value::Null => None,
        raw => Some(checked_mana_vector(raw, true, "CastFromExile")?),
    };
    wrap_permission(CastPermission::CastFromExile { timing, mana })
}

// ---------------------------------------------------------------------------
// Payment keywords (Convoke, Delve, Improvise, Assist, Affinity) & Emerge
// ---------------------------------------------------------------------------

fn lower_simple_payment_keyword(
    ability: &AbilityIR,
    handler_id: &str,
    capability: &str,
    template_id: Option<&str>,
    kind: &str,
    label: &str,
    permission: CastPermission,
) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, label)?;
    let Some(checked) = closed_carrier(
        ability,
        &[handler_id],
        Some("cast.cost"),
        None,
        &[capability],
    )?
    else {
        return Ok(None);
    };
    if let Some(expected_tpl) = template_id {
        if let Some(actual_tpl) = ability.template_id() {
            if actual_tpl != expected_tpl {
                return Err(LoweringError::native(format!(
                    "{label} template_id {actual_tpl:?} does not match {expected_tpl:?}"
                )));
            }
        }
    }
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "payment"])
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(format!(
            "{label} requires a closed v1 cast.cost handler"
        )));
    }
    let payment = checked["payment"]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} payment descriptor must be an object")))?;
    if !has_exact_keys(payment, &["schema_version", "kind"])
        || !is_version_one(&payment["schema_version"])
        || exact_str(&payment["kind"], label)? != kind
    {
        return Err(LoweringError::native(format!(
            "{label} payment descriptor fields are closed"
        )));
    }
    wrap_permission(permission)
}

fn lower_affinity_v1(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, "Native Affinity")?;
    let Some(checked) = closed_carrier(
        ability,
        &[AFFINITY_V1_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[AFFINITY_V1_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "payment"])
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(
            "Native Affinity v1 requires a closed cast.cost handler",
        ));
    }
    let payment = checked["payment"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Affinity payment descriptor must be an object"))?;
    if !has_exact_keys(payment, &["schema_version", "kind", "card_type"])
        || !is_version_one(&payment["schema_version"])
        || exact_str(&payment["kind"], "Native Affinity")? != "affinity"
        || exact_str(&payment["card_type"], "Native Affinity")? != "artifact"
    {
        return Err(LoweringError::native(
            "Affinity v1 payment must be the closed artifact-count family",
        ));
    }
    wrap_permission(CastPermission::Affinity {
        quality: "artifacts".to_string(),
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    })
}

fn lower_affinity_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    verify_payment_zone(ability, "Native typed Affinity")?;
    let Some(checked) = closed_carrier(
        ability,
        &[AFFINITY_V2_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[AFFINITY_V2_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if let Some(tpl) = ability.template_id() {
        if tpl != AFFINITY_V2_TEMPLATE_ID {
            return Err(LoweringError::native(format!(
                "Typed Affinity template_id {tpl:?} does not match {AFFINITY_V2_TEMPLATE_ID:?}"
            )));
        }
    }
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "payment"])
        || checked["schema_version"].as_u64() != Some(2)
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(
            "Typed Affinity requires a closed v2 cast.cost handler",
        ));
    }
    let payment = checked["payment"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Typed Affinity payment must be an object"))?;
    if !has_exact_keys(payment, &["schema_version", "quality", "queries_any"])
        || payment["schema_version"].as_u64() != Some(2)
    {
        return Err(LoweringError::native(
            "Typed Affinity payment descriptor fields are closed",
        ));
    }
    let quality = exact_str(&payment["quality"], "Typed Affinity quality")?
        .trim()
        .to_ascii_lowercase();
    let queries = payment["queries_any"]
        .as_array()
        .filter(|arr| arr.len() == 1)
        .ok_or_else(|| {
            LoweringError::native(
                "Typed Affinity lowering requires a single characteristic query",
            )
        })?;
    let query_val = fold_singleton_subtypes_all(&queries[0])?;
    let predicate = lower_object_predicate(
        &query_val,
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    wrap_permission(CastPermission::Affinity { quality, predicate })
}

fn lower_emerge_permission(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[EMERGE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[EMERGE_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "emerge",
        ],
        EMERGE_HANDLER_ID,
        "cast.cost",
        "Native Emerge",
    )?;
    let spec = checked["emerge"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Emerge descriptor must be an object"))?;
    let version = exact_u64(&spec["schema_version"], "Native Emerge schema_version")?;
    let sacrifice_type = match version {
        1 => {
            if !has_exact_keys(spec, &["schema_version", "instance_id", "requirements"]) {
                return Err(LoweringError::native(
                    "Native Emerge v1 declaration fields are closed",
                ));
            }
            CardType::Creature
        }
        2 => {
            if !has_exact_keys(
                spec,
                &["schema_version", "instance_id", "requirements", "quality"],
            ) || !has_capability(ability, EMERGE_ARTIFACT_CAPABILITY)
            {
                return Err(LoweringError::native(
                    "Native Emerge v2 requires closed artifact fields and capability",
                ));
            }
            if exact_str(&spec["quality"], "Native Emerge quality")? != "artifact" {
                return Err(LoweringError::native(
                    "Native Emerge v2 quality must be 'artifact'",
                ));
            }
            CardType::Artifact
        }
        _ => {
            return Err(LoweringError::native(
                "Unsupported Native Emerge schema_version",
            ));
        }
    };
    let instance_id = exact_str(&spec["instance_id"], "Native Emerge instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native Emerge instance_id is malformed",
        ));
    }
    let mana = checked_mana_vector(&spec["requirements"], true, "Native Emerge")?;
    wrap_permission(CastPermission::Emerge {
        mana,
        sacrifice_type,
    })
}

// ---------------------------------------------------------------------------
// Fixed public cast lifecycles
// ---------------------------------------------------------------------------

fn lower_fixed_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(lifecycle) = raw.get("lifecycle").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(kind) = lifecycle.get("kind").and_then(Value::as_str) else {
        return Ok(None);
    };
    let raw_version = lifecycle.get("schema_version").and_then(Value::as_u64);
    match (kind, raw_version) {
        ("buyback", Some(5)) => {
            return Err(LoweringError::native(
                "Nonmana Buyback (lifecycle schema_version 5) requires nonmana additional-cost support on CastPermission::Buyback",
            ));
        }
        ("escape", Some(6)) => {
            return Err(LoweringError::native(
                "Granted Escape (lifecycle schema_version 6) requires dynamic printed-cost Escape support",
            ));
        }
        ("plot", Some(7)) => {
            return Err(LoweringError::native(
                "External Plot (lifecycle schema_version 7) requires external designation permission support",
            ));
        }
        ("warp", Some(8)) => {
            return Err(LoweringError::native(
                "Hybrid Warp (lifecycle schema_version 8) requires ExtendedManaCost on CastPermission::Warp",
            ));
        }
        ("madness", Some(9)) => {
            return Err(LoweringError::native(
                "Life Madness (lifecycle schema_version 9) requires life payment on CastPermission::Madness",
            ));
        }
        ("web-slinging", _) => {
            return Err(LoweringError::native(format!(
                "Lifecycle kind {kind:?} has no CastPermission variant yet"
            )));
        }
        _ => {}
    }
    let expected_version: u64 = match kind {
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" => 3,
        "suspend" => 2,
        "mayhem" => 4,
        "madness" | "warp" | "sneak" | "buyback" | "dash" | "blitz" | "retrace" => 1,
        other => {
            return Err(LoweringError::native(format!(
                "Unsupported fixed cast lifecycle kind {other:?}"
            )));
        }
    };
    if raw_version != Some(expected_version) {
        return Err(LoweringError::native(format!(
            "Fixed cast lifecycle {kind:?} requires schema_version {expected_version} (got {raw_version:?})"
        )));
    }
    if lifecycle
        .get("additional_costs")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty())
    {
        return Err(LoweringError::native(format!(
            "Fixed cast lifecycle {kind:?} with additional_costs is not yet represented on CastPermission"
        )));
    }

    let is_bare_kind = matches!(kind, "retrace" | "jump-start" | "rebound" | "aftermath");
    if !is_bare_kind
        && kind != "mayhem"
        && matches!(lifecycle.get("mana_cost"), None | Some(Value::Null))
    {
        return Ok(None);
    }

    let mut required_caps = vec![FIXED_CAST_LIFECYCLE_CAPABILITY_ID];
    if matches!(
        kind,
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" | "sneak"
    ) {
        required_caps.push(FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID);
    }
    if kind == "sneak" {
        required_caps.push(SNEAK_COMBAT_ENTRY_CAPABILITY);
    }
    if kind == "escape" {
        required_caps.push(ESCAPE_EXILE_CAPABILITY);
    }
    if matches!(kind, "retrace" | "jump-start") {
        required_caps.push(RETRACE_DISCARD_CAPABILITY);
    }
    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_CAST_LIFECYCLE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &required_caps,
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "lifecycle",
        ],
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "cast.cost",
        &format!("Native {kind}"),
    )?;

    let expected_keys: &[&str] = match expected_version {
        3 | 4 => &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
            "exile_count",
        ],
        2 => &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
        ],
        _ => &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
        ],
    };
    if !has_exact_keys(lifecycle, expected_keys) {
        return Err(LoweringError::native(format!(
            "Native {kind} requires closed fixed lifecycle fields"
        )));
    }

    let label = format!("Native {kind}");
    let (line, oracle_line) = validate_ab_line(lifecycle, &label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, &label)?;

    if kind == "suspend" {
        let time_counters = exact_u16(&lifecycle["counter_count"], "Native Suspend counter_count")?;
        if time_counters == 0 {
            return Err(LoweringError::native(
                "Native Suspend requires a positive time counter count",
            ));
        }
        let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
        let mana = checked_mana_vector(&lifecycle["mana_cost"], true, &label)?;
        require_matching_ordinary_cost_text(cost_text, mana, &label)?;
        return wrap_permission(CastPermission::Suspend {
            mana,
            time_counters,
        });
    }

    if expected_version >= 2 && !lifecycle["counter_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} cannot carry a time counter count"
        )));
    }

    if kind == "escape" {
        let exile_other_count = exact_u16(&lifecycle["exile_count"], "Native Escape exile_count")?;
        if exile_other_count == 0 {
            return Err(LoweringError::native(
                "Native Escape requires a positive bounded graveyard exile count",
            ));
        }
        let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
        let mana = checked_mana_vector(&lifecycle["mana_cost"], false, "Native Escape")?;
        require_matching_ordinary_cost_text(cost_text, mana, "Native Escape")?;
        return wrap_permission(CastPermission::Escape {
            mana,
            exile_other_count,
        });
    }

    if expected_version >= 3 && !lifecycle["exile_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} cannot carry a graveyard exile count"
        )));
    }

    if is_bare_kind {
        if !lifecycle["cost_text"].is_null() || !lifecycle["mana_cost"].is_null() {
            return Err(LoweringError::native(format!(
                "Native {kind} cannot carry a fixed mana cost"
            )));
        }
        let permission = match kind {
            "retrace" => CastPermission::Retrace,
            "jump-start" => CastPermission::JumpStart,
            "rebound" => CastPermission::Rebound,
            "aftermath" => CastPermission::Aftermath,
            _ => return Ok(None),
        };
        return wrap_permission(permission);
    }

    if kind == "mayhem" {
        let mana = match (&lifecycle["cost_text"], &lifecycle["mana_cost"]) {
            (Value::Null, Value::Null) => None,
            (cost_val, mana_val) => {
                let cost_text = exact_str(cost_val, &label)?;
                let parsed = checked_mana_vector(mana_val, true, &label)?;
                require_matching_ordinary_cost_text(cost_text, parsed, &label)?;
                Some(parsed)
            }
        };
        return wrap_permission(CastPermission::Mayhem { mana });
    }

    let cost_text = exact_str(&lifecycle["cost_text"], &label)?;
    let mana = checked_mana_vector(&lifecycle["mana_cost"], true, &label)?;
    require_matching_ordinary_cost_text(cost_text, mana, &label)?;
    let permission = match kind {
        "foretell" => CastPermission::Foretell { mana },
        "plot" => CastPermission::Plot { mana },
        "madness" => CastPermission::Madness { mana },
        "warp" => CastPermission::Warp { mana },
        "sneak" => CastPermission::Sneak { mana },
        "buyback" => CastPermission::Buyback { mana },
        "dash" => CastPermission::Dash { mana },
        "blitz" => CastPermission::Blitz { mana },
        _ => return Ok(None),
    };
    wrap_permission(permission)
}

// ---------------------------------------------------------------------------
// Evoke, Bestow, Alternative fixed mana (Spectacle, Plain, Surge)
// ---------------------------------------------------------------------------

fn expand_hybrid_mana_variants(
    base: ManaCost,
    symbols: &[SpecialManaSymbol],
) -> LoweringResult<BTreeSet<(u16, [u16; 6])>> {
    if symbols.len() > 8 {
        return Err(LoweringError::native(
            "Native Evoke hybrid symbol count exceeds expansion limit",
        ));
    }
    let mut states = BTreeSet::new();
    states.insert((base.generic, base.colored));
    for &symbol in symbols {
        let SpecialManaSymbol::Hybrid { left, right } = symbol else {
            return Err(LoweringError::native(
                "Multi-variant/hybrid Evoke supports colored hybrid symbols only",
            ));
        };
        if left == right {
            return Err(LoweringError::native(
                "Native Evoke hybrid symbol requires two distinct colors",
            ));
        }
        let mut next = BTreeSet::new();
        for (generic, colored) in states {
            for color in [left, right] {
                let mut updated = colored;
                let idx = color.index();
                updated[idx] = updated[idx].checked_add(1).ok_or_else(|| {
                    LoweringError::native("Native Evoke hybrid mana expansion overflow")
                })?;
                next.insert((generic, updated));
            }
        }
        states = next;
    }
    Ok(states)
}

fn verify_evoke_source_line(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    line: u64,
    oracle_line: &str,
) -> LoweringResult<()> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Native Evoke requires a single normal verified front face")
    })?;
    if face.face_id != "front"
        || !ctx.is_current_face(ability)
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Native Evoke requires a single normal verified front face",
        ));
    }
    let oracle_lines: Vec<&str> = face.oracle_text.lines().collect();
    let idx = usize::try_from(line).ok().and_then(|n| n.checked_sub(1));
    let printed_line = idx
        .and_then(|i| oracle_lines.get(i).copied())
        .ok_or_else(|| {
            LoweringError::native("Native Evoke does not match its verified printed source line")
        })?;
    let expected_ability_id = format!("static:front:n{line}");
    if (printed_line != oracle_line && without_parenthetical_reminder(printed_line) != oracle_line)
        || ability.source_line() != u32::try_from(line).ok()
        || ability.ability_id != expected_ability_id
    {
        return Err(LoweringError::native(
            "Native Evoke does not match its verified printed source line",
        ));
    }
    Ok(())
}

fn lower_evoke_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_evoke) = raw.get("evoke").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(variants) = raw_evoke.get("mana_variants").and_then(Value::as_array) else {
        return Ok(None);
    };
    let raw_evoke_sv = raw_evoke.get("schema_version").and_then(Value::as_u64);
    if !matches!(raw_evoke_sv, Some(1 | 2)) || variants.is_empty() {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires ExtendedManaCost on CastPermission::Evoke",
        ));
    }
    verify_payment_zone(ability, "Native Evoke")?;
    let Some(checked) = closed_carrier(
        ability,
        &[EVOKE_HANDLER_ID],
        Some("cast.cost"),
        None,
        &[EVOKE_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(checked, &["handler_id", "schema_version", "event", "evoke"])
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
        || !has_exact_keys(
            raw_evoke,
            &[
                "schema_version",
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_variants",
            ],
        )
    {
        return Err(LoweringError::native(
            "Native Evoke requires one closed fixed non-hybrid mana cost",
        ));
    }
    let (line, oracle_line) = validate_ab_line(raw_evoke, "Native Evoke")?;
    verify_evoke_source_line(ctx, ability, line, oracle_line)?;
    let cost_text = exact_str(&raw_evoke["cost_text"], "Native Evoke cost_text")?;
    if variants.len() == 1 {
        let mana = checked_mana_vector(&variants[0], true, "Native Evoke")?;
        require_matching_ordinary_cost_text(cost_text, mana, "Native Evoke")?;
        return wrap_permission(CastPermission::Evoke {
            mana,
            extended_mana: None,
        });
    }
    if raw_evoke_sv != Some(2) {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires schema_version 2",
        ));
    }
    let (mana, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if complex.is_empty() {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke requires hybrid mana symbols in cost_text",
        ));
    }
    let mut symbols = Vec::with_capacity(complex.len());
    for raw_symbol in &complex {
        let parsed = parse_special_mana_symbol(raw_symbol)
            .map_err(|err| LoweringError::native(err.to_string()))?;
        match parsed {
            SpecialManaSymbol::Hybrid { left, right } if left != right => {
                symbols.push(parsed);
            }
            _ => {
                return Err(LoweringError::native(
                    "Multi-variant/hybrid Evoke supports distinct colored hybrid symbols only",
                ));
            }
        }
    }
    let extended = ExtendedManaCost {
        symbols,
        x_count: 0,
    };
    extended
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let expected = expand_hybrid_mana_variants(mana, &extended.symbols)?;
    let mut actual = BTreeSet::new();
    for variant in variants {
        let parsed = checked_mana_vector(variant, true, "Native Evoke")?;
        if !actual.insert((parsed.generic, parsed.colored)) {
            return Err(LoweringError::native(
                "Multi-variant/hybrid Evoke mana_variants must be unique",
            ));
        }
    }
    if actual != expected {
        return Err(LoweringError::native(
            "Multi-variant/hybrid Evoke mana_variants do not match cost_text expansion",
        ));
    }
    wrap_permission(CastPermission::Evoke {
        mana,
        extended_mana: Some(extended),
    })
}

fn lower_bestow_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_bestow) = raw.get("bestow").and_then(Value::as_object) else {
        return Ok(None);
    };
    if !is_version_one(raw_bestow.get("schema_version").unwrap_or(&Value::Null)) {
        return Ok(None);
    }
    let Some(checked) = closed_carrier(
        ability,
        &[BESTOW_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[BESTOW_CAPABILITY_ID],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "bestow",
        ],
        BESTOW_HANDLER_ID,
        "cast.cost",
        "Native Bestow",
    )?;
    if !has_exact_keys(
        raw_bestow,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
        ],
    ) {
        return Err(LoweringError::native(
            "Native Bestow requires a closed fixed ordinary mana carrier",
        ));
    }
    let (line, oracle_line) = validate_ab_line(raw_bestow, "Native Bestow")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Bestow")?;
    let cost_text = exact_str(&raw_bestow["cost_text"], "Native Bestow cost_text")?;
    let mana = checked_mana_vector(&raw_bestow["mana_cost"], true, "Native Bestow")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Native Bestow")?;
    wrap_permission(CastPermission::Bestow { mana })
}

fn lower_alt_object_cost(
    ctx: &LoweringContext<'_>,
    raw_cost: &Value,
) -> LoweringResult<SelectedCost> {
    let desc = raw_cost.as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast additional cost descriptor must be an object")
    })?;
    if !has_exact_keys(
        desc,
        &[
            "schema_version",
            "kind",
            "operation",
            "count",
            "choice_field",
            "predicate",
        ],
    ) || !is_version_one(&desc["schema_version"])
        || exact_str(&desc["kind"], "alternative cast additional cost")? != "zone_change"
    {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    }
    let count = exact_u16(&desc["count"], "alternative cast additional cost count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Alternative cast additional cost requires a positive count",
        ));
    }
    let operation_str = exact_str(
        &desc["operation"],
        "alternative cast additional cost operation",
    )?;
    let choice_field = exact_str(
        &desc["choice_field"],
        "alternative cast additional cost choice_field",
    )?;
    let (operation, access, source_relation, payer_key, expected_zone) =
        match (operation_str, choice_field) {
            ("sacrifice_one", "sacrifice_cards") => (
                SelectedOperation::Sacrifice,
                PayerAccess::ControlledBattlefield,
                SourceRelation::Eligible,
                "controller",
                "battlefield",
            ),
            ("discard_one", "discard_cards") => (
                SelectedOperation::Discard,
                PayerAccess::OwnHand,
                SourceRelation::Another,
                "owner",
                "hand",
            ),
            ("exile_one_from_graveyard", "exile_cards") => (
                SelectedOperation::Exile,
                PayerAccess::OwnGraveyard,
                SourceRelation::Another,
                "owner",
                "graveyard",
            ),
            ("exile_one_from_hand", "exile_cards") => (
                SelectedOperation::Exile,
                PayerAccess::OwnHand,
                SourceRelation::Another,
                "owner",
                "hand",
            ),
            _ => {
                return Err(LoweringError::native(format!(
                    "Alternative cast cost operation {operation_str:?} is not yet represented on CastPermission"
                )));
            }
        };
    let raw_pred = desc["predicate"].as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast additional cost predicate must be an object")
    })?;
    let valid_zone = raw_pred
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some(expected_zone));
    let payer = raw_pred.get(payer_key).and_then(Value::as_str);
    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
    if !valid_zone || payer != Some("$actor") || known != Some(true) {
        return Err(LoweringError::native(format!(
            "Alternative cast additional cost requires payer {payer_key}=\"$actor\", known_to_actor=true, and zones=[\"{expected_zone}\"]"
        )));
    }
    let mut cleaned = raw_pred.clone();
    cleaned.remove(payer_key);
    cleaned.remove("known_to_actor");
    let predicate = lower_object_predicate(
        &Value::Object(cleaned),
        &[access.zone()],
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    let term = SelectedCost {
        operation,
        access,
        source_relation,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(term)
}

fn lower_alternative_with_object_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_alt: &Map<String, Value>,
    raw_cond: &Map<String, Value>,
    kind_str: Option<&str>,
    condition: AlternativeCastCondition,
    additional_costs: &[Value],
) -> LoweringResult<Option<AbilityKind>> {
    if !is_version_one(raw_alt.get("schema_version").unwrap_or(&Value::Null))
        || kind_str != Some("plain")
        || additional_costs.len() != 1
        || ctx.schema_version < 6
        || !is_version_one(raw_cond.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    }
    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_PUBLIC_ALT_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "alternative_cost",
        ],
        FIXED_PUBLIC_ALT_COST_HANDLER_ID,
        "cast.cost",
        "Native alternative cast cost",
    )?;
    if !has_exact_keys(
        raw_alt,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "condition",
            "cost_text",
            "mana_requirements",
            "additional_costs",
        ],
    ) || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
        || !raw_cond["basic_land_type"].is_null()
    {
        return Err(LoweringError::native(
            "Native alternative cast cost requires a closed v1 descriptor",
        ));
    }
    if !matches!(
        condition,
        AlternativeCastCondition::Always
            | AlternativeCastCondition::NotYourTurn
            | AlternativeCastCondition::YourTurn
    ) {
        return Err(LoweringError::native(
            "Plain alternative cost has an unsupported condition",
        ));
    }
    let label = "Native plain";
    let (line, oracle_line) = validate_ab_line(raw_alt, label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, label)?;
    let mana = if raw_alt["cost_text"].is_null() {
        let parsed = checked_mana_vector(&raw_alt["mana_requirements"], true, label)?;
        if parsed != ZERO_MANA {
            return Err(LoweringError::native(
                "Alternative cast cost with null cost_text requires zero mana_requirements",
            ));
        }
        parsed
    } else {
        let cost_text = exact_str(&raw_alt["cost_text"], label)?;
        let parsed = checked_mana_vector(&raw_alt["mana_requirements"], true, label)?;
        require_matching_ordinary_cost_text(cost_text, parsed, label)?;
        parsed
    };
    let object_cost = lower_alt_object_cost(ctx, &additional_costs[0])?;
    wrap_permission(CastPermission::AlternateCostWithObjectCost {
        mana,
        object_cost,
        condition,
    })
}

fn lower_alternative_fixed_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw_alt) = raw.get("alternative_cost").and_then(Value::as_object) else {
        return Ok(None);
    };
    let Some(raw_cond) = raw_alt.get("condition").and_then(Value::as_object) else {
        return Ok(None);
    };
    let kind_str = raw_alt.get("kind").and_then(Value::as_str);
    let cond_str = raw_cond.get("kind").and_then(Value::as_str);
    let condition = match cond_str {
        Some("always") => AlternativeCastCondition::Always,
        Some("opponent_lost_life") => AlternativeCastCondition::OpponentLostLife,
        Some("controller_cast_another_spell") => {
            AlternativeCastCondition::ControllerCastAnotherSpell
        }
        Some("not_your_turn") => AlternativeCastCondition::NotYourTurn,
        Some("your_turn") => AlternativeCastCondition::YourTurn,
        other => {
            return Err(LoweringError::native(format!(
                "Alternative cast cost condition {other:?} is outside AlternativeCastCondition"
            )));
        }
    };
    if !matches!(kind_str, Some("spectacle" | "plain" | "surge")) {
        return Err(LoweringError::native(format!(
            "Alternative cast cost kind {kind_str:?} is outside the closed family"
        )));
    }
    let Some(additional_costs) = raw_alt.get("additional_costs").and_then(Value::as_array) else {
        return Err(LoweringError::native(
            "Alternative cast cost with additional_costs is not yet represented on CastPermission",
        ));
    };
    if !additional_costs.is_empty() {
        return lower_alternative_with_object_cost(
            ctx,
            ability,
            raw_alt,
            raw_cond,
            kind_str,
            condition,
            additional_costs,
        );
    }
    if matches!(raw_alt.get("cost_text"), None | Some(Value::Null))
        || !is_version_one(raw_cond.get("schema_version").unwrap_or(&Value::Null))
    {
        return Err(LoweringError::native(
            "Alternative cast cost requires fixed ordinary cost_text and v1 condition",
        ));
    }

    let Some(checked) = closed_carrier(
        ability,
        &[FIXED_PUBLIC_ALT_COST_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    validate_complete_card_carrier(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "alternative_cost",
        ],
        FIXED_PUBLIC_ALT_COST_HANDLER_ID,
        "cast.cost",
        "Native alternative cast cost",
    )?;
    if !has_exact_keys(
        raw_alt,
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "condition",
            "cost_text",
            "mana_requirements",
            "additional_costs",
        ],
    ) || !is_version_one(&raw_alt["schema_version"])
        || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
        || !raw_cond["basic_land_type"].is_null()
    {
        return Err(LoweringError::native(
            "Native alternative cast cost requires fixed ordinary mana only",
        ));
    }

    let kind_name = kind_str.expect("checked Some");
    if kind_name == "spectacle" && condition != AlternativeCastCondition::OpponentLostLife {
        return Err(LoweringError::native(
            "Keyword alternative cost has the wrong condition",
        ));
    }
    if kind_name == "surge" && condition != AlternativeCastCondition::ControllerCastAnotherSpell {
        return Err(LoweringError::native(
            "Surge alternative cost requires controller_cast_another_spell",
        ));
    }
    if kind_name == "plain"
        && !matches!(
            condition,
            AlternativeCastCondition::Always
                | AlternativeCastCondition::NotYourTurn
                | AlternativeCastCondition::YourTurn
        )
    {
        return Err(LoweringError::native(
            "Plain alternative cost has an unsupported condition",
        ));
    }

    let label = format!("Native {kind_name}");
    let (line, oracle_line) = validate_ab_line(raw_alt, &label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, &label)?;
    let cost_text = exact_str(&raw_alt["cost_text"], &label)?;
    let mana = checked_mana_vector(&raw_alt["mana_requirements"], true, &label)?;
    require_matching_ordinary_cost_text(cost_text, mana, &label)?;
    if kind_name == "spectacle" {
        wrap_permission(CastPermission::Spectacle { mana })
    } else {
        wrap_permission(CastPermission::AlternativeFixedMana { mana, condition })
    }
}

// ---------------------------------------------------------------------------
// Overload paired-slot SHA-256 verification (preserved intact)
// ---------------------------------------------------------------------------

fn is_lower_hex_64(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
}

fn write_canonical_json(value: &Value, out: &mut String) -> LoweringResult<()> {
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(flag) => out.push_str(if *flag { "true" } else { "false" }),
        Value::Number(num) => out.push_str(&num.to_string()),
        Value::String(text) => {
            let encoded = serde_json::to_string(text).map_err(|err| {
                LoweringError::native(format!("canonical JSON string error: {err}"))
            })?;
            out.push_str(&encoded);
        }
        Value::Array(items) => {
            out.push('[');
            for (idx, item) in items.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                write_canonical_json(item, out)?;
            }
            out.push(']');
        }
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            out.push('{');
            for (idx, key) in keys.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                let encoded_key = serde_json::to_string(key).map_err(|err| {
                    LoweringError::native(format!("canonical JSON key error: {err}"))
                })?;
                out.push_str(&encoded_key);
                out.push(':');
                write_canonical_json(&map[*key], out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

fn overload_body_fingerprint(
    effects: &[Value],
    target_schema: Option<&Value>,
) -> LoweringResult<String> {
    let mut payload = Map::new();
    payload.insert("effects".to_string(), Value::Array(effects.to_vec()));
    payload.insert(
        "target_schema".to_string(),
        target_schema.cloned().unwrap_or(Value::Null),
    );
    let mut canonical = String::new();
    write_canonical_json(&Value::Object(payload), &mut canonical)?;
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, canonical.as_bytes()).as_ref() {
        let _ = write!(&mut hex, "{byte:02x}");
    }
    Ok(hex)
}

/// Verify the shared Overload price envelope and both actual authored spell bodies.
pub(crate) fn overload_price(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    let Some(raw) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Ok(None);
    };
    if ctx.schema_version < 5 || !raw.contains_key("overload") {
        return Ok(None);
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Overload needs its exact fixed single-face price envelope")
    })?;
    if !has_exact_keys(raw, &["overload"])
        || face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Overload needs its exact fixed single-face price envelope",
        ));
    }
    let proof = raw["overload"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Overload declaration fields are closed"))?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "instance_id",
            "requirements",
            "normal_fingerprint",
            "overloaded_fingerprint",
        ],
    ) || !is_version_one(&proof["schema_version"])
    {
        return Err(LoweringError::native(
            "Overload declaration fields are closed",
        ));
    }
    let instance_id = exact_str(&proof["instance_id"], "Overload instance_id")?;
    let normal_fp = exact_str(&proof["normal_fingerprint"], "Overload normal_fingerprint")?;
    let overloaded_fp = exact_str(
        &proof["overloaded_fingerprint"],
        "Overload overloaded_fingerprint",
    )?;
    if !is_valid_instance_id(instance_id)
        || !is_lower_hex_64(normal_fp)
        || !is_lower_hex_64(overloaded_fp)
        || normal_fp == overloaded_fp
    {
        return Err(LoweringError::native(
            "A paid text variant requires a fixed price and two distinct correlated spell bodies",
        ));
    }
    let mana = checked_mana_vector(&proof["requirements"], true, "Overload")?;

    let normal_id = format!("spell:{}", face.face_id);
    let alternate_id = format!("{normal_id}:overload");
    let mut normal: Option<&AbilityIR> = None;
    let mut alternate: Option<&AbilityIR> = None;
    for candidate in &ctx.program.abilities {
        if !ctx.is_current_face(candidate) {
            continue;
        }
        if candidate.ability_id == normal_id {
            normal = Some(candidate);
        } else if candidate.ability_id == alternate_id {
            alternate = Some(candidate);
        }
    }
    let (Some(normal), Some(alternate)) = (normal, alternate) else {
        return Err(LoweringError::native(
            "Overload lost its exact normal or alternate spell source slot",
        ));
    };
    if ability.ability_id != normal_id && ability.ability_id != alternate_id {
        return Err(LoweringError::native(
            "Overload lost its exact normal or alternate spell source slot",
        ));
    }
    for candidate in [normal, alternate] {
        let expected_key = format!("{}:{}", ctx.record.oracle_id, candidate.ability_id);
        if candidate.key != expected_key
            || candidate.cost_schema.as_ref() != ability.cost_schema.as_ref()
            || candidate.event != "resolve"
            || candidate.active_zone != "stack"
            || candidate.destination.as_deref() != Some("graveyard")
            || !candidate.handlers.is_empty()
            || candidate.effects.is_empty()
            || candidate.trust_level != "trusted"
            || candidate.requires_arbiter
            || !candidate.has_capability(OVERLOAD_CAPABILITY)
        {
            return Err(LoweringError::native(
                "Overload source slots have different authored price or scope",
            ));
        }
    }

    let normal_targets_ok = normal
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .is_some_and(|obj| !obj.contains_key("modes"));
    if !normal_targets_ok
        || alternate.target_schema.is_some()
        || overload_body_fingerprint(&normal.effects, normal.target_schema.as_ref())? != normal_fp
        || overload_body_fingerprint(&alternate.effects, alternate.target_schema.as_ref())?
            != overloaded_fp
    {
        return Err(LoweringError::native(
            "Overload requires exact targeted and untargeted native bodies",
        ));
    }
    Ok(Some(mana))
}

/// Return the verified Overload alternate mana cost for an `:overload` spell slot.
pub fn overload_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if !ability.ability_id.ends_with(":overload") {
        return Ok(None);
    }
    overload_price(ctx, ability)
}

// ---------------------------------------------------------------------------
// Cohesive unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};

    const MORPH_CAPABILITY: &str = "casting.morph.fixed_mana";
    const MEGAMORPH_CAPABILITY: &str = "casting.megamorph.fixed_mana";
    const DISGUISE_CAPABILITY: &str = "casting.disguise.fixed_mana";
    const CLOAK_CAPABILITY: &str = "casting.cloak.fixed_mana";

    fn base_record(oracle_id: &str, oracle_text: &str) -> CardRecord {
        CardRecord {
            oracle_id: oracle_id.to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            oracle_text: oracle_text.to_string(),
            ..CardRecord::default()
        }
    }

    fn base_program(oracle_id: &str, oracle_text: &str, abilities: Vec<AbilityIR>) -> CardProgram {
        CardProgram {
            oracle_id: oracle_id.to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{1}{U}".to_string()),
                oracle_text: oracle_text.to_string(),
                ..FaceIR::default()
            }],
            abilities,
            ..CardProgram::default()
        }
    }

    fn mana_json(generic: u16, w: u16, u: u16, b: u16, r: u16, g: u16, c: u16) -> Value {
        json!({
            "GENERIC": generic,
            "W": w,
            "U": u,
            "B": b,
            "R": r,
            "G": g,
            "C": c
        })
    }

    fn static_ability(
        ability_id: &str,
        event: &str,
        active_zone: &str,
        template_id: Option<&str>,
        line: u64,
        start: u64,
        end: u64,
        caps: &[&str],
        handler: Value,
    ) -> AbilityIR {
        let mut prov = Map::new();
        prov.insert(
            "source_span".to_string(),
            json!({ "start": start, "end": end, "line": line }),
        );
        if let Some(tpl) = template_id {
            prov.insert("template_id".to_string(), json!(tpl));
        }
        AbilityIR {
            key: format!("oid:{ability_id}"),
            ability_id: ability_id.to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.iter().map(|s| s.to_string()).collect(),
            handlers: vec![handler],
            provenance: Value::Object(prov),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn reminder_stripping_handles_nested_parens() {
        assert_eq!(
            without_parenthetical_reminder("Flash (You may cast this spell (any time).)"),
            "Flash"
        );
        assert_eq!(
            without_parenthetical_reminder("This spell can't be countered. (Really.)"),
            "This spell can't be countered."
        );
    }

    #[test]
    fn lowers_flash_and_conditional_flash() {
        let text = "Flash (Cast any time.)";
        let ab = static_ability(
            "static:front:n1:flash",
            "cast.permission",
            "playable",
            Some(FLASH_TEMPLATE_ID),
            1,
            0,
            text.chars().count() as u64,
            &[FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
                "schema_version": 1,
                "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
            }),
        );
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![ab.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 5);
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PrintedFlash
            })
        );

        let convoke_text = "Flash; convoke (Your creatures can help cast this spell.)\nFlying";
        let convoke_line = "Flash; convoke (Your creatures can help cast this spell.)";
        let convoke_ab = static_ability(
            "static:front:n1:flash",
            "cast.permission",
            "playable",
            Some(FLASH_TEMPLATE_ID),
            1,
            0,
            convoke_line.chars().count() as u64,
            &[FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
                "schema_version": 1,
                "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
            }),
        );
        let convoke_rec = base_record("oid", convoke_text);
        let convoke_prog = base_program("oid", convoke_text, vec![convoke_ab.clone()]);
        let convoke_ctx = LoweringContext::new(&convoke_rec, &convoke_prog, 5);
        assert_eq!(
            lower_cast_permission(&convoke_ctx, &convoke_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PrintedFlash
            })
        );

        for rejected in [
            "Flash if you control a creature",
            "Flash; only on your turn",
            "Flash. When this enters, draw a card.",
        ] {
            let bad_ab = static_ability(
                "static:front:n1:flash",
                "cast.permission",
                "playable",
                Some(FLASH_TEMPLATE_ID),
                1,
                0,
                rejected.chars().count() as u64,
                &[FLASH_CAPABILITY],
                json!({
                    "event": "cast.permission",
                    "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
                    "schema_version": 1,
                    "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
                }),
            );
            let bad_rec = base_record("oid", rejected);
            let bad_prog = base_program("oid", rejected, vec![bad_ab.clone()]);
            let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 5);
            assert!(
                lower_cast_permission(&bad_ctx, &bad_ab).is_err(),
                "must reject non-keyword Flash line: {rejected:?}"
            );
        }

        let cond_ab = static_ability(
            "static:front:n1:flash",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
                "schema_version": 1,
                "permission": {
                    "schema_version": 1,
                    "scope": "this_face",
                    "timing": "instant",
                    "condition": "opponent_turn"
                }
            }),
        );
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_cast_permission(&ctx_v5, &cond_ab).is_err());
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        assert_eq!(
            lower_cast_permission(&ctx_v6, &cond_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::FlashWithCondition {
                    condition: FlashCondition::OpponentTurn
                }
            })
        );

        let public_cond_ab = static_ability(
            "static:front:n1:flash",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[CONDITIONAL_FLASH_CAPABILITY],
            json!({
                "handler_id": CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.permission",
                "source_condition": {
                    "schema_version": 1,
                    "kind": "other_turn",
                    "amount": 0,
                    "counter_name": null
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &public_cond_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::FlashWithCondition {
                    condition: FlashCondition::NotYourTurn
                }
            })
        );
    }

    #[test]
    fn lowers_payment_keywords_and_affinity() {
        let text = "Convoke";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        for (handler_id, cap, tpl, kind, expected) in [
            (
                CONVOKE_HANDLER_ID,
                CONVOKE_CAPABILITY,
                CONVOKE_TEMPLATE_ID,
                "convoke",
                CastPermission::Convoke,
            ),
            (
                DELVE_HANDLER_ID,
                DELVE_CAPABILITY,
                DELVE_TEMPLATE_ID,
                "delve",
                CastPermission::Delve,
            ),
            (
                IMPROVISE_HANDLER_ID,
                IMPROVISE_CAPABILITY,
                IMPROVISE_TEMPLATE_ID,
                "improvise",
                CastPermission::Improvise,
            ),
            (
                ASSIST_HANDLER_ID,
                ASSIST_CAPABILITY,
                ASSIST_TEMPLATE_ID,
                "assist",
                CastPermission::Assist,
            ),
        ] {
            let ab = static_ability(
                "static:front:n1",
                "cast.cost",
                "stack",
                Some(tpl),
                1,
                0,
                text.len() as u64,
                &[cap],
                json!({
                    "handler_id": handler_id,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "payment": { "schema_version": 1, "kind": kind }
                }),
            );
            assert_eq!(
                lower_cast_permission(&ctx, &ab).unwrap(),
                Some(AbilityKind::CastPermission {
                    permission: expected
                })
            );
        }

        let aff_v1 = static_ability(
            "static:front:n1",
            "cast.cost",
            "stack",
            None,
            1,
            0,
            text.len() as u64,
            &[AFFINITY_V1_CAPABILITY],
            json!({
                "handler_id": AFFINITY_V1_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "payment": { "schema_version": 1, "kind": "affinity", "card_type": "artifact" }
            }),
        );
        assert!(matches!(
            lower_cast_permission(&ctx, &aff_v1).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Affinity { quality, .. }
            }) if quality == "artifacts"
        ));
    }

    #[test]
    fn lowers_extended_lifecycles_and_face_down() {
        let suspend_line = "Suspend 3—{R}";
        let rec = base_record("oid", suspend_line);
        let prog = base_program("oid", suspend_line, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let suspend_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            suspend_line.chars().count() as u64,
            &[FIXED_CAST_LIFECYCLE_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": suspend_line,
                    "kind": "suspend",
                    "cost_text": "{R}",
                    "mana_cost": mana_json(0, 0, 0, 0, 1, 0, 0),
                    "counter_count": 3
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &suspend_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Suspend {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0, 0, 0, 1, 0, 0],
                    },
                    time_counters: 3,
                }
            })
        );

        let disguise_ab = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            12,
            &[DISGUISE_CAPABILITY],
            json!({
                "handler_id": DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "disguise",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &disguise_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                    extended_mana: None,
                }
            })
        );

        let hybrid_warp = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            10,
            &[FIXED_CAST_LIFECYCLE_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 8,
                    "kind": "warp"
                }
            }),
        );
        assert!(
            lower_cast_permission(&ctx, &hybrid_warp)
                .unwrap_err()
                .message
                .contains("ExtendedManaCost")
        );

        let cmd_fb = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            10,
            &[FLASHBACK_CAPABILITY],
            json!({
                "handler_id": COMMANDER_FLASHBACK_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost"
            }),
        );
        assert!(
            lower_cast_permission(&ctx, &cmd_fb)
                .unwrap_err()
                .message
                .contains("Flashback")
        );
    }

    #[test]
    fn overload_rejects_mismatched_sha256_fingerprint() {
        let normal_effects = vec![json!({"op": "deal_damage", "amount": 2})];
        let alt_effects = vec![json!({"op": "deal_damage_each", "amount": 2})];
        let normal_target = json!({"kind": "creature"});
        let normal_fp = overload_body_fingerprint(&normal_effects, Some(&normal_target)).unwrap();
        let alt_fp = overload_body_fingerprint(&alt_effects, None).unwrap();

        let schema = json!({
            "overload": {
                "schema_version": 1,
                "instance_id": "ov:1",
                "requirements": mana_json(2, 0, 0, 0, 2, 0, 0),
                "normal_fingerprint": normal_fp,
                "overloaded_fingerprint": alt_fp
            }
        });
        let normal = AbilityIR {
            key: "oid:spell:front".to_string(),
            ability_id: "spell:front".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![OVERLOAD_CAPABILITY.to_string()],
            effects: normal_effects,
            target_schema: Some(normal_target),
            cost_schema: Some(schema.clone()),
            ..AbilityIR::default()
        };
        let alternate = AbilityIR {
            key: "oid:spell:front:overload".to_string(),
            ability_id: "spell:front:overload".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![OVERLOAD_CAPABILITY.to_string()],
            effects: alt_effects,
            target_schema: None,
            cost_schema: Some(schema),
            ..AbilityIR::default()
        };
        let rec = base_record("oid", "Deal 2 damage.");
        let prog = base_program("oid", "Deal 2 damage.", vec![normal, alternate.clone()]);
        let ctx = LoweringContext::new(&rec, &prog, 5);
        assert_eq!(
            overload_mana(&ctx, &alternate).unwrap(),
            Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 2, 0, 0],
            })
        );

        let mut tampered_alt = alternate.clone();
        tampered_alt.effects = vec![json!({"op": "deal_damage_each", "amount": 99})];
        let tampered_prog = base_program(
            "oid",
            "Deal 2 damage.",
            vec![prog.abilities[0].clone(), tampered_alt.clone()],
        );
        let tampered_ctx = LoweringContext::new(&rec, &tampered_prog, 5);
        assert!(overload_mana(&tampered_ctx, &tampered_alt).is_err());
    }

    #[test]
    fn lowers_declare_attackers_and_opponent_upkeep_cast_restrictions() {
        let text = "Cast this spell only during the declare attackers step.";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        for require_attacked in [true, false] {
            let ab = static_ability(
                "static:front:n1",
                "cast.restriction",
                "playable",
                Some("declare-attackers-cast-restriction-v1"),
                1,
                0,
                text.len() as u64,
                &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
                json!({
                    "event": "cast.restriction",
                    "handler_id": DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID,
                    "schema_version": 1,
                    "restriction": {
                        "require_attacked": require_attacked,
                        "schema_version": 1
                    }
                }),
            );
            assert_eq!(
                lower_cast_permission(&ctx, &ab).unwrap(),
                Some(AbilityKind::CastPermission {
                    permission: CastPermission::RestrictedWindow {
                        window: CastRestriction::DeclareAttackers { require_attacked }
                    }
                })
            );
        }

        let bad_zone = static_ability(
            "static:front:n1",
            "cast.restriction",
            "battlefield",
            Some("declare-attackers-cast-restriction-v1"),
            1,
            0,
            text.len() as u64,
            &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
            json!({
                "event": "cast.restriction",
                "handler_id": DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID,
                "schema_version": 1,
                "restriction": { "require_attacked": true, "schema_version": 1 }
            }),
        );
        assert!(lower_cast_permission(&ctx, &bad_zone).is_err());

        for (window_str, expected) in [
            ("entire_turn", CastRestriction::OpponentTurn),
            ("during_upkeep", CastRestriction::DuringOpponentUpkeep),
            ("after_upkeep", CastRestriction::AfterOpponentUpkeep),
        ] {
            let ab = static_ability(
                "static:front:n1",
                "cast.restriction",
                "playable",
                Some("fixed-self-cast-opponent-upkeep-v4"),
                1,
                0,
                text.len() as u64,
                &[SELF_CAST_RESTRICTION_CAPABILITY],
                json!({
                    "event": "cast.restriction",
                    "handler_id": SELF_CAST_RESTRICTION_HANDLER_ID,
                    "intrinsic_condition_version": 4,
                    "schema_version": 1,
                    "source_condition": {
                        "kind": "opponent_upkeep_window",
                        "schema_version": 1,
                        "window": window_str
                    }
                }),
            );
            assert_eq!(
                lower_cast_permission(&ctx, &ab).unwrap(),
                Some(AbilityKind::CastPermission {
                    permission: CastPermission::RestrictedWindow { window: expected }
                })
            );
        }

        let unsupported_cond = static_ability(
            "static:front:n1",
            "cast.restriction",
            "playable",
            Some("fixed-self-cast-own-turn-v3"),
            1,
            0,
            text.len() as u64,
            &[SELF_CAST_RESTRICTION_CAPABILITY],
            json!({
                "event": "cast.restriction",
                "handler_id": SELF_CAST_RESTRICTION_HANDLER_ID,
                "intrinsic_condition_version": 3,
                "schema_version": 1,
                "source_condition": {
                    "kind": "controller_turn",
                    "schema_version": 1
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &unsupported_cond).is_err());
    }

    #[test]
    fn lowers_unqualified_land_only_library_top_action() {
        let text = "You may play lands from the top of your library.";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let land_query = json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["land"],
            "types_any": [],
            "zones": []
        });
        let ab = static_ability(
            "static:front:n1",
            "action.permission",
            "battlefield",
            Some("play-land-library-top-v1"),
            1,
            0,
            text.len() as u64,
            &[LIBRARY_TOP_ACTION_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                "land_queries": [land_query.clone()],
                "schema_version": 1,
                "spell_queries": []
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::Lands
                }
            })
        );

        let with_spell_query = static_ability(
            "static:front:n1",
            "action.permission",
            "battlefield",
            Some("play-and-cast-library-top-v1"),
            1,
            0,
            text.len() as u64,
            &[LIBRARY_TOP_ACTION_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                "land_queries": [land_query.clone()],
                "schema_version": 1,
                "spell_queries": [land_query]
            }),
        );
        assert!(lower_cast_permission(&ctx, &with_spell_query).is_err());

        let qualified_land = static_ability(
            "static:front:n1",
            "action.permission",
            "battlefield",
            Some("qualified-library-top-action-v2"),
            1,
            0,
            text.len() as u64,
            &[LIBRARY_TOP_ACTION_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                "land_queries": [{
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": ["forest"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["land"],
                    "types_any": [],
                    "zones": []
                }],
                "schema_version": 1,
                "spell_queries": []
            }),
        );
        assert!(lower_cast_permission(&ctx, &qualified_land).is_err());
    }

    #[test]
    fn face_down_method_accepts_megamorph_and_legacy_morph_and_rejects_mismatch() {
        let text = "Megamorph {1}{U}";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let megamorph = static_ability(
            "static:front:n1",
            "megamorph.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[MEGAMORPH_CAPABILITY],
            json!({
                "handler_id": MEGAMORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "megamorph.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "megamorph",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &megamorph).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Megamorph {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    }
                }
            })
        );

        let legacy_morph = static_ability(
            "static:front:n1",
            "morph.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[MORPH_CAPABILITY],
            json!({
                "handler_id": MORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 0, 0, 0, 0, 1)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &legacy_morph).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 0, 0, 1],
                    }
                }
            })
        );

        let mismatched = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[DISGUISE_CAPABILITY],
            json!({
                "handler_id": DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "megamorph",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &mismatched).is_err());

        let missing_inner_method = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[DISGUISE_CAPABILITY],
            json!({
                "handler_id": DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &missing_inner_method).is_err());

        let both_keys = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[DISGUISE_CAPABILITY],
            json!({
                "handler_id": DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "disguise": {
                    "schema_version": 1,
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                },
                "face_down_method": {
                    "schema_version": 1,
                    "method": "disguise",
                    "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &both_keys).is_err());

        let v2_disguise = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[DISGUISE_CAPABILITY],
            json!({
                "handler_id": DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 2,
                    "method": "disguise",
                    "requirements": mana_json(2, 0, 0, 0, 0, 0, 0),
                    "hybrid_symbols": ["B/R", "B/R"]
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &v2_disguise).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    extended_mana: Some(ExtendedManaCost {
                        symbols: vec![
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Black,
                                right: ManaColor::Red,
                            },
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Black,
                                right: ManaColor::Red,
                            },
                        ],
                        x_count: 0,
                    }),
                }
            })
        );

        let cloak = static_ability(
            "static:front:n1",
            "cloak.action",
            "all",
            None,
            1,
            0,
            text.len() as u64,
            &[CLOAK_CAPABILITY],
            json!({
                "handler_id": CLOAK_HANDLER_ID,
                "schema_version": 1,
                "event": "cloak.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 1,
                    "method": "cloak",
                    "requirements": mana_json(2, 0, 1, 0, 0, 0, 0)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &cloak).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Cloak {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    }
                }
            })
        );
    }

    #[test]
    fn evoke_lowers_v2_single_variant_and_hybrid_and_rejects_bad_variants() {
        let single_line = "Evoke {2}{U}";
        let single_rec = base_record("oid", single_line);
        let single_prog = base_program("oid", single_line, vec![]);
        let single_ctx = LoweringContext::new(&single_rec, &single_prog, 6);
        let single_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            single_line.len() as u64,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": single_line,
                    "cost_text": "{2}{U}",
                    "mana_variants": [mana_json(2, 0, 1, 0, 0, 0, 0)]
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&single_ctx, &single_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Evoke {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                    extended_mana: None,
                }
            })
        );

        let hybrid_line = "Evoke {R/W}{R/W}";
        let hybrid_rec = base_record("oid", hybrid_line);
        let hybrid_prog = base_program("oid", hybrid_line, vec![]);
        let hybrid_ctx = LoweringContext::new(&hybrid_rec, &hybrid_prog, 6);
        let hybrid_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            hybrid_line.len() as u64,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": hybrid_line,
                    "cost_text": "{R/W}{R/W}",
                    "mana_variants": [
                        mana_json(0, 0, 0, 0, 2, 0, 0),
                        mana_json(0, 1, 0, 0, 1, 0, 0),
                        mana_json(0, 2, 0, 0, 0, 0, 0)
                    ]
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&hybrid_ctx, &hybrid_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Evoke {
                    mana: ZERO_MANA,
                    extended_mana: Some(ExtendedManaCost {
                        symbols: vec![
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Red,
                                right: ManaColor::White,
                            },
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Red,
                                right: ManaColor::White,
                            },
                        ],
                        x_count: 0,
                    }),
                }
            })
        );

        let dup_variants = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            hybrid_line.len() as u64,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": hybrid_line,
                    "cost_text": "{R/W}{R/W}",
                    "mana_variants": [
                        mana_json(0, 0, 0, 0, 2, 0, 0),
                        mana_json(0, 0, 0, 0, 2, 0, 0),
                        mana_json(0, 2, 0, 0, 0, 0, 0)
                    ]
                }
            }),
        );
        assert!(lower_cast_permission(&hybrid_ctx, &dup_variants).is_err());

        let missing_variant = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            hybrid_line.len() as u64,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": hybrid_line,
                    "cost_text": "{R/W}{R/W}",
                    "mana_variants": [
                        mana_json(0, 0, 0, 0, 2, 0, 0),
                        mana_json(0, 2, 0, 0, 0, 0, 0)
                    ]
                }
            }),
        );
        assert!(lower_cast_permission(&hybrid_ctx, &missing_variant).is_err());

        let twobrid_line = "Evoke {2/R}{2/R}";
        let twobrid_rec = base_record("oid", twobrid_line);
        let twobrid_prog = base_program("oid", twobrid_line, vec![]);
        let twobrid_ctx = LoweringContext::new(&twobrid_rec, &twobrid_prog, 6);
        let twobrid_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            twobrid_line.len() as u64,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": twobrid_line,
                    "cost_text": "{2/R}{2/R}",
                    "mana_variants": [
                        mana_json(4, 0, 0, 0, 0, 0, 0),
                        mana_json(0, 0, 0, 0, 2, 0, 0)
                    ]
                }
            }),
        );
        assert!(lower_cast_permission(&twobrid_ctx, &twobrid_ab).is_err());

        // Corpus shape: active_zone == "stack" and reminder text stripped in oracle_line.
        let evoked_oracle = "When this creature enters, destroy target artifact.\nEvoke {R} (You may cast this spell for its evoke cost. If you do, it's sacrificed when it enters.)";
        let evoked_rec = base_record("oid", evoked_oracle);
        let evoked_prog = base_program("oid", evoked_oracle, vec![]);
        let evoked_ctx = LoweringContext::new(&evoked_rec, &evoked_prog, 6);
        let evoked_ab = static_ability(
            "static:front:n2",
            "cast.cost",
            "stack",
            None,
            2,
            0,
            9,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab2",
                    "line_index": 1,
                    "oracle_line": "Evoke {R}",
                    "cost_text": "{R}",
                    "mana_variants": [mana_json(0, 0, 0, 0, 1, 0, 0)]
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&evoked_ctx, &evoked_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Evoke {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0, 0, 0, 1, 0, 0],
                    },
                    extended_mana: None,
                }
            })
        );

        let hybrid_rem_oracle = "Evoke {R/G}{R/G} (You may cast this spell for its evoke cost. If you do, it's sacrificed when it enters.)";
        let hybrid_rem_rec = base_record("oid", hybrid_rem_oracle);
        let hybrid_rem_prog = base_program("oid", hybrid_rem_oracle, vec![]);
        let hybrid_rem_ctx = LoweringContext::new(&hybrid_rem_rec, &hybrid_rem_prog, 6);
        let hybrid_rem_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "stack",
            None,
            1,
            0,
            16,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Evoke {R/G}{R/G}",
                    "cost_text": "{R/G}{R/G}",
                    "mana_variants": [
                        mana_json(0, 0, 0, 0, 2, 0, 0),
                        mana_json(0, 0, 0, 0, 1, 1, 0),
                        mana_json(0, 0, 0, 0, 0, 2, 0)
                    ]
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&hybrid_rem_ctx, &hybrid_rem_ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Evoke {
                    mana: ZERO_MANA,
                    extended_mana: Some(ExtendedManaCost {
                        symbols: vec![
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Red,
                                right: ManaColor::Green,
                            },
                            SpecialManaSymbol::Hybrid {
                                left: ManaColor::Red,
                                right: ManaColor::Green,
                            },
                        ],
                        x_count: 0,
                    }),
                }
            })
        );

        let bad_evoke_zone = static_ability(
            "static:front:n2",
            "cast.cost",
            "battlefield",
            None,
            2,
            0,
            9,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab2",
                    "line_index": 1,
                    "oracle_line": "Evoke {R}",
                    "cost_text": "{R}",
                    "mana_variants": [mana_json(0, 0, 0, 0, 1, 0, 0)]
                }
            }),
        );
        assert!(lower_cast_permission(&evoked_ctx, &bad_evoke_zone).is_err());

        let bad_evoke_line = static_ability(
            "static:front:n2",
            "cast.cost",
            "stack",
            None,
            2,
            0,
            9,
            &[EVOKE_CAPABILITY_ID],
            json!({
                "handler_id": EVOKE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "evoke": {
                    "schema_version": 2,
                    "ability_id": "ab2",
                    "line_index": 1,
                    "oracle_line": "Evoke {U}",
                    "cost_text": "{U}",
                    "mana_variants": [mana_json(0, 1, 0, 0, 0, 0, 0)]
                }
            }),
        );
        assert!(lower_cast_permission(&evoked_ctx, &bad_evoke_line).is_err());
    }

    #[test]
    fn lowers_sneak_lifecycle_and_rejects_missing_combat_entry_cap() {
        let line = "Sneak {2}{W}{B} (You may cast this spell for {2}{W}{B} if you also return an unblocked attacker you control to hand during the declare blockers step. It enters tapped and attacking.)";
        let rec = base_record("oid", line);
        let prog = base_program("oid", line, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let handler = json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 1,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": line,
                "kind": "sneak",
                "cost_text": "{2}{W}{B}",
                "mana_cost": mana_json(2, 1, 0, 1, 0, 0, 0)
            }
        });
        let ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            line.chars().count() as u64,
            &[
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
                SNEAK_COMBAT_ENTRY_CAPABILITY,
            ],
            handler.clone(),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Sneak {
                    mana: ManaCost {
                        generic: 2,
                        colored: [1, 0, 1, 0, 0, 0],
                    }
                }
            })
        );

        let missing_cap = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            line.chars().count() as u64,
            &[
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            ],
            handler.clone(),
        );
        assert!(lower_cast_permission(&ctx, &missing_cap).is_err());

        let tampered_line = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            line.chars().count() as u64,
            &[
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
                SNEAK_COMBAT_ENTRY_CAPABILITY,
            ],
            json!({
                "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Sneak {2}{W}{B}",
                    "kind": "sneak",
                    "cost_text": "{2}{W}{B}",
                    "mana_cost": mana_json(2, 1, 0, 1, 0, 0, 0)
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &tampered_line).is_err());
    }

    #[test]
    fn alt_cost_lowers_tier_a_and_b_and_rejects_tier_c() {
        let make_pred = |zone: &str, payer_key: &str, types_all: Value, subtypes_all: Value, colors_all: Value| {
            let mut pred = json!({
                "colors_all": colors_all,
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": subtypes_all,
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": [zone]
            });
            pred.as_object_mut()
                .unwrap()
                .insert(payer_key.to_string(), json!("$actor"));
            pred
        };
        let make_alt = |line: &str, alt_sv: u64, cond_kind: &str, cost_text: Value, mana: Value, additional_costs: Value| {
            let rec = base_record("oid", line);
            let prog = base_program("oid", line, vec![]);
            let ab = static_ability(
                "static:front:n1",
                "cast.cost",
                "all",
                None,
                1,
                0,
                line.chars().count() as u64,
                &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
                json!({
                    "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": true,
                    "alternative_cost": {
                        "schema_version": alt_sv,
                        "ability_id": "ab1",
                        "line_index": 0,
                        "oracle_line": line,
                        "kind": "plain",
                        "condition": {
                            "schema_version": 1,
                            "kind": cond_kind,
                            "basic_land_type": null
                        },
                        "cost_text": cost_text,
                        "mana_requirements": mana,
                        "additional_costs": additional_costs
                    }
                }),
            );
            (rec, prog, ab)
        };

        // Tier A: sacrifice_one (Mine Collapse)
        let (rec, prog, ab) = make_alt(
            "If it's your turn, you may sacrifice a Mountain rather than pay this spell's mana cost.",
            1,
            "your_turn",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 1,
                "choice_field": "sacrifice_cards",
                "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["mountain"]), json!([]))
            }]),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&ctx, &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for sacrifice_one");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(condition, AlternativeCastCondition::YourTurn);
        assert_eq!(object_cost.operation, SelectedOperation::Sacrifice);
        assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
        assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
        assert_eq!(object_cost.count, 1);
        let pred = object_cost.predicate.unwrap();
        assert_eq!(pred.zones, vec![Zone::Battlefield]);
        assert_eq!(pred.controller, ControllerRelation::Any);
        assert_eq!(pred.types_all, vec![CardType::Land]);
        assert_eq!(pred.subtypes_all, vec!["mountain"]);

        // Tier A: discard_one (Abolish)
        let (rec, prog, ab) = make_alt(
            "You may discard a Plains card rather than pay this spell's mana cost.",
            1,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "discard_one",
                "count": 1,
                "choice_field": "discard_cards",
                "predicate": make_pred("hand", "owner", json!([]), json!(["plains"]), json!([]))
            }]),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&ctx, &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for discard_one");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(condition, AlternativeCastCondition::Always);
        assert_eq!(object_cost.operation, SelectedOperation::Discard);
        assert_eq!(object_cost.access, PayerAccess::OwnHand);
        assert_eq!(object_cost.source_relation, SourceRelation::Another);
        assert_eq!(object_cost.predicate.unwrap().subtypes_all, vec!["plains"]);

        // Tier A: exile_one_from_graveyard with mana (Stalwart Valkyrie)
        let (rec, prog, ab) = make_alt(
            "You may pay {1}{W} and exile a creature card from your graveyard rather than pay this spell's mana cost.",
            1,
            "always",
            json!("{1}{W}"),
            mana_json(1, 1, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_graveyard",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": make_pred("graveyard", "owner", json!(["creature"]), json!([]), json!([]))
            }]),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&ctx, &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for exile_one_from_graveyard");
        };
        assert_eq!(
            mana,
            ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }
        );
        assert_eq!(condition, AlternativeCastCondition::Always);
        assert_eq!(object_cost.operation, SelectedOperation::Exile);
        assert_eq!(object_cost.access, PayerAccess::OwnGraveyard);
        assert_eq!(object_cost.source_relation, SourceRelation::Another);
        assert_eq!(
            object_cost.predicate.unwrap().types_all,
            vec![CardType::Creature]
        );

        // Tier B: exile_one_from_hand (Force of Rage)
        let (rec, prog, ab) = make_alt(
            "If it's not your turn, you may exile a red card from your hand rather than pay this spell's mana cost.",
            1,
            "not_your_turn",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_hand",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["R"]))
            }]),
        );
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&ctx, &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for exile_one_from_hand");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(condition, AlternativeCastCondition::NotYourTurn);
        assert_eq!(object_cost.operation, SelectedOperation::Exile);
        assert_eq!(object_cost.access, PayerAccess::OwnHand);
        assert_eq!(object_cost.source_relation, SourceRelation::Another);
        let pred = object_cost.predicate.unwrap();
        assert_eq!(pred.zones, vec![Zone::Hand]);
        assert_eq!(pred.colors_all, vec![ManaColor::Red]);

        // Tier C fail-closed: return_one_to_owner_hand, Shoal (sv=2), FoW (sv=3/len=2), Sephara (sv=4), Foil (sv=11)
        let (rec, prog, ab) = make_alt(
            "You may return an Island you control to its owner's hand rather than pay this spell's mana cost.",
            1,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "return_one_to_owner_hand",
                "count": 1,
                "choice_field": "return_cards",
                "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["island"]), json!([]))
            }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        let (rec, prog, ab) = make_alt(
            "You may exile a white card with mana value X from your hand rather than pay this spell's mana cost.",
            2,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_hand",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["W"]))
            }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        let (rec, prog, ab) = make_alt(
            "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.",
            3,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([
                { "schema_version": 1, "kind": "fixed_life_payment", "amount": 1 },
                {
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "exile_one_from_hand",
                    "count": 1,
                    "choice_field": "exile_cards",
                    "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["U"]))
                }
            ]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        let (rec, prog, ab) = make_alt(
            "You may pay {W} and tap four untapped creatures you control with flying rather than pay this spell's mana cost.",
            4,
            "always",
            json!("{W}"),
            mana_json(0, 1, 0, 0, 0, 0, 0),
            json!([{ "schema_version": 1, "kind": "fixed_tap", "count": 4 }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        let (rec, prog, ab) = make_alt(
            "You may discard an Island card and another card rather than pay this spell's mana cost.",
            1,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 11,
                "kind": "zone_change",
                "operation": "discard_one",
                "count": 2,
                "choice_field": "discard_cards",
                "island_pair": true,
                "predicate": make_pred("hand", "owner", json!([]), json!([]), json!([]))
            }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        // Non-zero mana with null cost_text and wrong payer/known_to_actor stay rejected
        let (rec, prog, ab) = make_alt(
            "You may sacrifice a Mountain rather than pay this spell's mana cost.",
            1,
            "always",
            Value::Null,
            mana_json(1, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 1,
                "choice_field": "sacrifice_cards",
                "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["mountain"]), json!([]))
            }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        let mut bad_pred = make_pred("battlefield", "controller", json!(["land"]), json!(["mountain"]), json!([]));
        bad_pred["known_to_actor"] = json!(false);
        let (rec, prog, ab) = make_alt(
            "You may sacrifice a Mountain rather than pay this spell's mana cost.",
            1,
            "always",
            Value::Null,
            mana_json(0, 0, 0, 0, 0, 0, 0),
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 1,
                "choice_field": "sacrifice_cards",
                "predicate": bad_pred
            }]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    }
}
