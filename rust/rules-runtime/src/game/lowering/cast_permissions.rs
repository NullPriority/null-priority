//! Authenticated single-face cast timing, lifecycle permissions, intrinsic
//! counter prohibitions, and Overload alternate spell prices.
//!
//! Directly reuses `crate::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/cast_permissions.py`.

use std::fmt::Write as _;

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u64,
    is_version_one,
};
use super::costs::{checked_mana_vector, parse_printed_mana_cost};
use super::input::AbilityIR;
use crate::game::artifacts::cast_permissions::{AlternativeCastCondition, CastPermission};
use crate::game::artifacts::{AbilityKind, ManaCost};
use crate::game::state::Zone;

const FLASH_CAST_PERMISSION_HANDLER_ID: &str = "ability.static.flash.v1";
const FLASH_CAPABILITY: &str = "timing.cast.printed_flash";
const FLASH_TEMPLATE_ID: &str = "printed-flash-cast-permission-v1";

const FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-mana.v1";
const FLASHBACK_CAPABILITY: &str = "casting.flashback.fixed_mana";
const FLASHBACK_TEMPLATE_ID: &str = "ordinary-fixed-mana-flashback-v1";

const SELF_PUBLIC_ZONE_CAST_HANDLER_ID: &str = "permission.cast.self-public-zones.v1";
const SELF_PUBLIC_ZONE_CAST_CAPABILITY: &str = "casting.zone.self_public_repeatable";
const SELF_PUBLIC_ZONE_CAST_EVENT: &str = "cast.zone.permission";
const SELF_PUBLIC_ZONE_CAST_TEMPLATE_ID: &str = "self-public-zone-cast-v1";

const FIXED_CAST_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
const FIXED_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_public";
const FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_zone_cast";
const ESCAPE_EXILE_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_exile";

const EVOKE_HANDLER_ID: &str = "casting.evoke.fixed-mana.v1";
const EVOKE_CAPABILITY_ID: &str = "casting.evoke.fixed_mana";

const BESTOW_HANDLER_ID: &str = "casting.bestow.fixed-mana.v1";
const BESTOW_CAPABILITY_ID: &str = "casting.bestow.fixed_mana";

const FIXED_PUBLIC_ALT_COST_HANDLER_ID: &str = "casting.alternative-cost.fixed-public.v1";
const FIXED_PUBLIC_ALT_COST_CAPABILITY: &str = "casting.alternative_cost.fixed_public";

const INTRINSIC_COUNTER_PROHIBITION_TEMPLATE: &str = "intrinsic-spell-counter-prohibition-v1";
const INTRINSIC_COUNTER_PROHIBITION_CAPABILITY: &str = "stack.counter.prohibition.intrinsic";

const OVERLOAD_CAPABILITY: &str = "casting.alternative_cost.overload_fixed_mana";
const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

const CAST_PERMISSION_HANDLERS: &[&str] = &[
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_HANDLER_ID,
    FIXED_CAST_LIFECYCLE_HANDLER_ID,
    EVOKE_HANDLER_ID,
    BESTOW_HANDLER_ID,
    FIXED_PUBLIC_ALT_COST_HANDLER_ID,
];

const STRICT_HANDLERS: &[&str] = &[
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_HANDLER_ID,
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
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
        LoweringError::native(format!("Handler {handler_ids:?} descriptor must be an object"))
    })?;
    Ok(Some(descriptor))
}

fn verify_front_source_line(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    line: u64,
    oracle_line: &str,
    label: &str,
) -> LoweringResult<()> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native(format!("{label} requires a single normal verified front face"))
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

fn char_slice(text: &str, start: usize, end: usize) -> Option<&str> {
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

fn source_span(ability: &AbilityIR) -> Option<(usize, usize, u64)> {
    let span = ability.provenance.get("source_span")?.as_object()?;
    let start = usize::try_from(span.get("start")?.as_u64()?).ok()?;
    let end = usize::try_from(span.get("end")?.as_u64()?).ok()?;
    let line = span.get("line")?.as_u64()?;
    Some((start, end, line))
}

/// Remove parenthetical reminder clauses and normalize surrounding whitespace.
fn without_parenthetical_reminder(text: &str) -> String {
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

fn check_matching_ordinary_cost(
    cost_text: &str,
    expected: ManaCost,
    label: &str,
) -> LoweringResult<()> {
    let (parsed, complex) = parse_printed_mana_cost(Some(cost_text))?;
    if !complex.is_empty() || parsed != expected {
        return Err(LoweringError::native(format!(
            "{label} mana vector does not match its cost text {cost_text:?}"
        )));
    }
    Ok(())
}

fn validate_ab_line<'a>(spec: &'a Map<String, Value>, label: &str) -> LoweringResult<(u64, &'a str)> {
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

fn wrap_permission(permission: CastPermission) -> LoweringResult<Option<AbilityKind>> {
    permission
        .validate()
        .map_err(|msg| LoweringError::native(msg.to_string()))?;
    Ok(Some(AbilityKind::CastPermission { permission }))
}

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
        FIXED_CAST_LIFECYCLE_HANDLER_ID => lower_fixed_lifecycle(ctx, ability, raw),
        EVOKE_HANDLER_ID => lower_evoke_permission(ctx, ability, raw),
        BESTOW_HANDLER_ID => lower_bestow_permission(ctx, ability, raw),
        FIXED_PUBLIC_ALT_COST_HANDLER_ID => lower_alternative_fixed_mana(ctx, ability, raw),
        _ => Ok(None),
    }
}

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
        || !require_exact_coverage_set(ability, &["generated_oracle_ir", "activated_ability", "counter"])
    {
        return Err(LoweringError::native(
            "Intrinsic counter prohibition requires its exact face-local stack declaration",
        ));
    }

    let prev_is_boundary = start == 0 || text.chars().nth(start - 1) == Some('\n');
    let next_is_boundary = match text.chars().nth(end) {
        None | Some('\n') => true,
        Some(_) => false,
    };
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

fn lower_printed_flash(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Printed Flash timing requires a verified front face")
    })?;
    let (start, end, line) = source_span(ability).ok_or_else(|| {
        LoweringError::native("Printed Flash timing does not match the stock single-face source row")
    })?;
    let slice = char_slice(&face.oracle_text, start, end).ok_or_else(|| {
        LoweringError::native("Printed Flash timing does not match the stock single-face source row")
    })?;
    let expected_perm = descriptor
        .get("permission")
        .and_then(Value::as_object)
        .is_some_and(|perm| {
            has_exact_keys(perm, &["schema_version", "scope", "timing"])
                && is_version_one(&perm["schema_version"])
                && perm["scope"].as_str() == Some("this_face")
                && perm["timing"].as_str() == Some("instant")
        });
    if line == 0
        || !without_parenthetical_reminder(slice).eq_ignore_ascii_case("flash")
        || ability.ability_id != format!("static:front:n{line}:flash")
        || ability.event != "cast.permission"
        || ability.active_zone != "playable"
        || ability.template_id() != Some(FLASH_TEMPLATE_ID)
        || !require_exact_capability_set(ability, &[FLASH_CAPABILITY])
        || !has_exact_keys(descriptor, &["event", "handler_id", "permission", "schema_version"])
        || descriptor["event"].as_str() != Some("cast.permission")
        || descriptor["handler_id"].as_str() != Some(FLASH_CAST_PERMISSION_HANDLER_ID)
        || !is_version_one(&descriptor["schema_version"])
        || !expected_perm
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }
    wrap_permission(CastPermission::PrintedFlash)
}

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
    check_matching_ordinary_cost(cost_text, mana, "Flashback")?;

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
    let expected_version: u64 = match kind {
        "escape" | "foretell" | "plot" => 3,
        "madness" | "warp" => 1,
        _ => return Ok(None),
    };
    if lifecycle.get("schema_version").and_then(Value::as_u64) != Some(expected_version) {
        return Ok(None);
    }
    if matches!(lifecycle.get("mana_cost"), None | Some(Value::Null))
        || lifecycle
            .get("additional_costs")
            .and_then(Value::as_array)
            .is_some_and(|arr| !arr.is_empty())
    {
        return Ok(None);
    }

    let mut required_caps = vec![FIXED_CAST_LIFECYCLE_CAPABILITY_ID];
    if matches!(kind, "escape" | "foretell" | "plot") {
        required_caps.push(FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID);
    }
    if kind == "escape" {
        required_caps.push(ESCAPE_EXILE_CAPABILITY);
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
    if !has_exact_keys(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "lifecycle",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
        || checked[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
    {
        return Err(LoweringError::native(format!(
            "Native {kind} requires a closed v1 complete-card carrier"
        )));
    }

    let expected_keys: &[&str] = if expected_version == 3 {
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
            "exile_count",
        ]
    } else {
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
        ]
    };
    if !has_exact_keys(lifecycle, expected_keys) {
        return Err(LoweringError::native(format!(
            "Native {kind} requires fixed ordinary mana only"
        )));
    }
    if expected_version == 3 && !lifecycle["counter_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} requires fixed ordinary mana only"
        )));
    }

    let label = format!("Native {kind}");
    let (line, oracle_line) = validate_ab_line(lifecycle, &label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, &label)?;
    let cost_text = exact_str(&lifecycle["cost_text"], &label)?;

    if kind == "escape" {
        let exile_other_count = exact_u16(&lifecycle["exile_count"], "Native Escape exile_count")?;
        if exile_other_count == 0 {
            return Err(LoweringError::native(
                "Native Escape requires a positive bounded graveyard exile count",
            ));
        }
        let mana = checked_mana_vector(&lifecycle["mana_cost"], false, "Native Escape")?;
        check_matching_ordinary_cost(cost_text, mana, "Native Escape")?;
        return wrap_permission(CastPermission::Escape {
            mana,
            exile_other_count,
        });
    }

    if expected_version == 3 && !lifecycle["exile_count"].is_null() {
        return Err(LoweringError::native(format!(
            "Native {kind} cannot carry a graveyard exile count"
        )));
    }
    let mana = checked_mana_vector(&lifecycle["mana_cost"], true, &label)?;
    check_matching_ordinary_cost(cost_text, mana, &label)?;
    let permission = match kind {
        "foretell" => CastPermission::Foretell { mana },
        "plot" => CastPermission::Plot { mana },
        "madness" => CastPermission::Madness { mana },
        "warp" => CastPermission::Warp { mana },
        _ => return Ok(None),
    };
    wrap_permission(permission)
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
    if !is_version_one(raw_evoke.get("schema_version").unwrap_or(&Value::Null))
        || variants.len() != 1
    {
        return Ok(None);
    }
    let Some(checked) = closed_carrier(
        ability,
        &[EVOKE_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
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
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Evoke")?;
    let cost_text = exact_str(&raw_evoke["cost_text"], "Native Evoke cost_text")?;
    let mana = checked_mana_vector(&variants[0], true, "Native Evoke")?;
    check_matching_ordinary_cost(cost_text, mana, "Native Evoke")?;
    wrap_permission(CastPermission::Evoke { mana })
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
    if !has_exact_keys(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "bestow",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
        || checked[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
        || !has_exact_keys(
            raw_bestow,
            &[
                "schema_version",
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_cost",
            ],
        )
    {
        return Err(LoweringError::native(
            "Native Bestow requires a closed fixed ordinary mana carrier",
        ));
    }
    let (line, oracle_line) = validate_ab_line(raw_bestow, "Native Bestow")?;
    verify_front_source_line(ctx, ability, line, oracle_line, "Native Bestow")?;
    let cost_text = exact_str(&raw_bestow["cost_text"], "Native Bestow cost_text")?;
    let mana = checked_mana_vector(&raw_bestow["mana_cost"], true, "Native Bestow")?;
    check_matching_ordinary_cost(cost_text, mana, "Native Bestow")?;
    wrap_permission(CastPermission::Bestow { mana })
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
        _ => return Ok(None),
    };
    if !matches!(kind_str, Some("spectacle" | "plain"))
        || !matches!(raw_alt.get("additional_costs").and_then(Value::as_array), Some(arr) if arr.is_empty())
        || matches!(raw_alt.get("cost_text"), None | Some(Value::Null))
        || !is_version_one(raw_cond.get("schema_version").unwrap_or(&Value::Null))
    {
        return Ok(None);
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
    if !has_exact_keys(
        checked,
        &[
            "handler_id",
            "schema_version",
            "event",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "alternative_cost",
        ],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
        || checked[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
        || !has_exact_keys(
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
        )
        || !is_version_one(&raw_alt["schema_version"])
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
    check_matching_ordinary_cost(cost_text, mana, &label)?;
    if kind_name == "spectacle" {
        wrap_permission(CastPermission::Spectacle { mana })
    } else {
        wrap_permission(CastPermission::AlternativeFixedMana { mana, condition })
    }
}

fn is_lower_hex_64(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
}

fn is_valid_instance_id(value: &str) -> bool {
    !value.is_empty()
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'-'))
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
    let proof = raw["overload"].as_object().ok_or_else(|| {
        LoweringError::native("Overload declaration fields are closed")
    })?;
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
