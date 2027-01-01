//! Authenticated single-face cast timing, lifecycle permissions, payment
//! keywords, face-down routes, intrinsic counter prohibitions, and Overload
//! alternate spell prices.
//!
//! Directly reuses `_np_rules_native::game::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/cast_permissions.py` and the closed
//! casting-keyword / lifecycle / face-down specifications in `quorune/`.

mod top_library_land;
pub(crate) mod cascade_grants;
pub(crate) mod cipher;
pub(crate) mod destination;
pub(crate) mod graveyard_graveyard_hand_ext;
pub(crate) mod impulse;
pub(crate) mod impulse_exile_phase;
pub(crate) mod next_spell;
pub(crate) mod restrictions;
pub(crate) mod static_rules;

pub(crate) mod graveyard;
pub(crate) mod targeted_graveyard;

use std::collections::BTreeSet;
use std::fmt::Write as _;

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str,
    exact_u16, exact_u32, exact_u64, is_version_one, keyword_from_name,
};
use super::costs::{
    checked_mana_vector, fold_singleton_subtypes_all, other_query_fields_are_default,
    parse_printed_mana_cost, require_matching_ordinary_cost_text,
};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate;
use _np_rules_native::game::artifacts::cast_permissions::{
    AlternativeCastCondition, BattlefieldGrantOrigin, BattlefieldGrantTurnLimitedScope,
    BuybackAdditionalCost, CastPermission, CastRestriction, ExileCastTiming, FlashCondition,
    MorphAdditionalCost, SourceCastOrigin, TopOfLibraryFilter,
};
use _np_rules_native::game::artifacts::cost::{
    ExtendedManaCost, SpecialManaSymbol, parse_special_mana_symbol,
};
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ObjectPredicate,
};
use _np_rules_native::game::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use _np_rules_native::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor, ManaCost};
use _np_rules_native::game::effects::static_permissions::{
    HANDLER_ADDITIONAL_LAND_PLAY, HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
    HANDLER_LAND_PLAY_OWN_GRAVEYARD, HANDLER_LIBRARY_TOP_VISIBILITY,
    HANDLER_OPENING_HAND_BATTLEFIELD, LandPlayScope, LibraryTopScope, LibraryTopVisibility,
    StaticActionPermission, validate_static_permission,
};
use _np_rules_native::game::state::Zone;

pub(crate) const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

const FLASH_CAST_PERMISSION_HANDLER_ID: &str = "ability.static.flash.v1";
const FLASH_CAPABILITY: &str = "timing.cast.printed_flash";
const FLASH_TEMPLATE_ID: &str = "printed-flash-cast-permission-v1";

const CONDITIONAL_FLASH_PERMISSION_HANDLER_ID: &str = "ability.static.conditional-flash.v1";
const CONDITIONAL_FLASH_CAPABILITY: &str = "timing.cast.conditional_self_flash";

const CLASSIC_FLASH_CLEANUP_HANDLER_ID: &str = "permission.cast.classic-flash-cleanup.v1";
const CLASSIC_FLASH_CLEANUP_CAPABILITY: &str = "casting.permission.classic_flash_cleanup";

const MANA_SURCHARGE_FLASH_HANDLER_ID: &str = "permission.cast.mana-surcharge-flash.v1";
const MANA_SURCHARGE_FLASH_CAPABILITY: &str = "timing.cast.mana_surcharge_flash";

const TAP_PERMANENTS_FLASH_HANDLER_ID: &str = "permission.cast.tap-permanents-flash.v1";
const TAP_PERMANENTS_FLASH_CAPABILITY: &str = "timing.cast.tap_permanents_flash";

const COMMANDER_TARGET_FLASH_HANDLER_ID: &str = "permission.cast.commander-target-flash.v1";
const COMMANDER_TARGET_FLASH_CAPABILITY: &str = "timing.cast.commander_target_flash";

const FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-mana.v1";
const FLASHBACK_CAPABILITY: &str = "casting.flashback.fixed_mana";
const FIXED_LIFE_PAYMENT_CAPABILITY: &str = "casting.additional_cost.fixed_life_payment";
const FLASHBACK_TEMPLATE_ID: &str = "ordinary-fixed-mana-flashback-v1";
const COMMANDER_FLASHBACK_HANDLER_ID: &str = "casting.flashback.owned-commander-reduction.v1";

const SACRIFICE_FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-creature-sacrifice.v1";
const SACRIFICE_FLASHBACK_CAPABILITY: &str = "casting.flashback.fixed_creature_sacrifice";
const TAP_FLASHBACK_HANDLER_ID: &str = "casting.flashback.fixed-tap-creatures.v1";

const GRAVEYARD_PAID_HANDLER: &str = "permission.cast.self-graveyard-fixed-payment.v1";
const GRAVEYARD_DISCARD_HANDLER: &str = "permission.cast.self-graveyard-discard.v1";
const GRAVEYARD_DISCARD_CAPS: &[&str] = &[
    "casting.additional_cost.zone_change.fixed_discard",
    "casting.zone.self_graveyard.fixed_discard",
    "casting.zone.self_public_repeatable",
];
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
const BUYBACK_NONMANA_CAPABILITY: &str = "casting.buyback.fixed_nonmana";
const BUYBACK_SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_sacrifice";
const BUYBACK_RANDOM_DISCARD_CAPABILITY: &str = "casting.additional_cost.fixed_random_discard";

const EVOKE_HANDLER_ID: &str = "casting.evoke.fixed-mana.v1";
const EVOKE_CAPABILITY_ID: &str = "casting.evoke.fixed_mana";
const EVOKE_HAND_EXILE_HANDLER_ID: &str = "casting.evoke.fixed-hand-exile.v1";
const EVOKE_HAND_EXILE_CAPABILITY_ID: &str = "casting.evoke.fixed_hand_exile";

const DISTURB_HANDLER_ID: &str = "casting.cost.disturb.fixed-mana.v1";
const DISTURB_CAPABILITY_ID: &str = "casting.lifecycle.disturb_fixed_mana";

const IMPENDING_HANDLER_ID: &str = "casting.impending.fixed-mana.v1";
const IMPENDING_CAPABILITY_ID: &str = "casting.impending.fixed_mana";

const SOURCE_ONCE_OWN_TURN_HANDLER_ID: &str = "permission.cast.source-once-own-turn.v1";
const SOURCE_ONCE_PER_TURN_CAPABILITY_ID: &str = "casting.permission.source_once_per_turn";

const BESTOW_HANDLER_ID: &str = "casting.bestow.fixed-mana.v1";
const BESTOW_CAPABILITY_ID: &str = "casting.bestow.fixed_mana";

const FIXED_PUBLIC_ALT_COST_HANDLER_ID: &str = "casting.alternative-cost.fixed-public.v1";
const FIXED_PUBLIC_ALT_COST_CAPABILITY: &str = "casting.alternative_cost.fixed_public";
const FIXED_BATTLEFIELD_GRANT_HANDLER_ID: &str =
    "casting.alternative-cost.fixed-battlefield-grant.v1";
const FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID: &str =
    "casting.alternative_cost.fixed_battlefield_grant";
const TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID: &str =
    "casting.alternative_cost.turn_limited_battlefield_grant";
const FIXED_TAP_ADDITIONAL_COST_CAPABILITY: &str = "casting.additional_cost.fixed_tap";
const WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY: &str =
    "casting.alternative_cost.white_and_four_flying_taps";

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

const BEAM_ME_UP_HANDLER_ID: &str = "beam-me-up-fixed-mana-v1";
const BEAM_ME_UP_CAPABILITY: &str = "casting.beam_me_up.fixed_mana";

const HARMONIZE_FIXED_MANA_HANDLER_ID: &str = "casting.harmonize.fixed-mana.v1";
const HARMONIZE_FIXED_MANA_CAPABILITY: &str = "casting.harmonize.fixed_mana";
const HARMONIZE_ANNOUNCED_X_HANDLER_ID: &str = "casting.harmonize.fixed-announced-x.v1";
const HARMONIZE_ANNOUNCED_X_CAPABILITY: &str = "casting.harmonize.fixed_announced_x";
const HARMONIZE_DECLARED_EFFECT_AMOUNT_CAPABILITY: &str =
    "quantity_expression.declared_effect_amount";
const HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY: &str =
    "zone.change.destination_replacement";

const OFFERING_HANDLER_ID: &str = "casting.cost.offering.v1";
const OFFERING_CAPABILITY: &str = "casting.additional_cost.offering";

const MORPH_HANDLER_ID: &str = "casting.morph.fixed-mana.v1";
const MEGAMORPH_HANDLER_ID: &str = "casting.megamorph.fixed-mana.v1";
const DISGUISE_HANDLER_ID: &str = "casting.disguise.fixed-mana.v1";
const CLOAK_HANDLER_ID: &str = "casting.cloak.fixed-mana.v1";
const NONMANA_MORPH_HANDLER_ID: &str = "casting.morph.fixed-nonmana.v1";
const NONMANA_MORPH_CAPABILITY: &str = "casting.morph.fixed_nonmana";
const VARIABLE_X_MORPH_HANDLER_ID: &str = "casting.morph.variable-x.v1";
const VARIABLE_X_MEGAMORPH_HANDLER_ID: &str = "casting.megamorph.variable-x.v1";
const VARIABLE_X_DISGUISE_HANDLER_ID: &str = "casting.disguise.variable-x.v1";

const INTRINSIC_COUNTER_PROHIBITION_TEMPLATE: &str = "intrinsic-spell-counter-prohibition-v1";
const INTRINSIC_COUNTER_PROHIBITION_CAPABILITY: &str = "stack.counter.prohibition.intrinsic";

const OVERLOAD_CAPABILITY: &str = "casting.alternative_cost.overload_fixed_mana";
const CLEAVE_CAPABILITY: &str = "casting.alternative_cost.cleave_fixed_mana";

const ACTION_PERMISSION_EVENT: &str = "action.permission";
const LIBRARY_TOP_VISIBILITY_CAPABILITY: &str = "library.visibility.top.static";
const ADDITIONAL_LAND_PLAY_CAPABILITY: &str = "land.play.additional.static";
const ADDITIONAL_LAND_PLAY_ALL_PLAYERS_CAPABILITY: &str = "land.play.additional.all_players";
const OPENING_HAND_BATTLEFIELD_CAPABILITY: &str = "game.opening_hand.battlefield";
const LAND_PLAY_OWN_GRAVEYARD_CAPABILITY: &str = "land.play.from_own_graveyard";

const STATIC_ACTION_PERMISSION_HANDLERS: &[&str] = &[
    HANDLER_LIBRARY_TOP_VISIBILITY,
    HANDLER_ADDITIONAL_LAND_PLAY,
    HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
    HANDLER_OPENING_HAND_BATTLEFIELD,
    HANDLER_LAND_PLAY_OWN_GRAVEYARD,
];

const CAST_PERMISSION_HANDLERS: &[&str] = &[
    GRAVEYARD_DISCARD_HANDLER,
    GRAVEYARD_PAID_HANDLER,
    FLASH_CAST_PERMISSION_HANDLER_ID,
    CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
    CLASSIC_FLASH_CLEANUP_HANDLER_ID,
    MANA_SURCHARGE_FLASH_HANDLER_ID,
    TAP_PERMANENTS_FLASH_HANDLER_ID,
    COMMANDER_TARGET_FLASH_HANDLER_ID,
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
    EVOKE_HAND_EXILE_HANDLER_ID,
    DISTURB_HANDLER_ID,
    IMPENDING_HANDLER_ID,
    SOURCE_ONCE_OWN_TURN_HANDLER_ID,
    BESTOW_HANDLER_ID,
    FIXED_PUBLIC_ALT_COST_HANDLER_ID,
    FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
    CONVOKE_HANDLER_ID,
    DELVE_HANDLER_ID,
    IMPROVISE_HANDLER_ID,
    ASSIST_HANDLER_ID,
    AFFINITY_V1_HANDLER_ID,
    AFFINITY_V2_HANDLER_ID,
    EMERGE_HANDLER_ID,
    BEAM_ME_UP_HANDLER_ID,
    HARMONIZE_FIXED_MANA_HANDLER_ID,
    HARMONIZE_ANNOUNCED_X_HANDLER_ID,
    OFFERING_HANDLER_ID,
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

pub(crate) use super::context::exact_keys as has_exact_keys;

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

/// Read the same verified front-face text for span and line checks. Compact
/// program faces carry only the authoritative hash; the record supplies text.
pub(crate) fn verified_front_text<'a>(
    ctx:&LoweringContext<'a>,ability:&AbilityIR,label:&str,
)->LoweringResult<&'a str>{
    let invalid=||LoweringError::native(format!("{label} requires a single normal verified front face"));
    let face=ctx.face.ok_or_else(invalid)?;
    if face.face_id!="front" || !ctx.is_current_face(ability) || ctx.record.layout!="normal"
        || !ctx.record.faces.is_empty()
    { return Err(invalid()); }
    if !face.oracle_text.is_empty() { return Ok(face.oracle_text.as_str()); }
    if ctx.program.faces.len()!=1 || ctx.record.oracle_id!=ctx.program.oracle_id {
        return Err(invalid());
    }
    let text=ctx.record.oracle_text.as_str();
    let digest=ring::digest::digest(&ring::digest::SHA256,text.as_bytes());
    let actual=digest.as_ref().iter().map(|byte|format!("{byte:02x}")).collect::<String>();
    if text.is_empty() || face.oracle_text_hash.as_deref()!=Some(actual.as_str())
        || ctx.program.oracle_source_hash!=actual
    { return Err(invalid()); }
    Ok(text)
}

pub(crate) fn verify_front_source_line(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    line: u64,
    oracle_line: &str,
    label: &str,
) -> LoweringResult<()> {
    let oracle_lines: Vec<&str> = verified_front_text(ctx,ability,label)?.lines().collect();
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

mod static_payment;

pub(crate) use static_payment::lower as lower_static_cast_payment;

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
        && expected.iter().all(|cap| {
            ability
                .capability_dependencies
                .iter()
                .any(|item| item == cap)
        })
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
        let face_ok = if first_id == FLASH_CAST_PERMISSION_HANDLER_ID {
            ctx.face.is_some() && ctx.is_current_face(ability)
        } else {
            ctx.face.is_some_and(|face| face.face_id == "front")
        };
        if !face_ok {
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
        CONDITIONAL_FLASH_PERMISSION_HANDLER_ID => lower_conditional_flash(ctx, ability),
        CLASSIC_FLASH_CLEANUP_HANDLER_ID => lower_classic_flash_cleanup(ability),
        MANA_SURCHARGE_FLASH_HANDLER_ID => lower_mana_surcharge_flash(ability),
        TAP_PERMANENTS_FLASH_HANDLER_ID => lower_tap_permanents_flash(ability),
        COMMANDER_TARGET_FLASH_HANDLER_ID => lower_commander_target_flash(ability),
        FIXED_CAST_LIFECYCLE_HANDLER_ID => lower_fixed_lifecycle(ctx, ability, raw),
        EVOKE_HANDLER_ID => lower_evoke_permission(ctx, ability, raw),
        DISTURB_HANDLER_ID => {
            let spec = parse_disturb_spec(ability)?;
            wrap_permission(CastPermission::Disturb {
                mana: spec.mana,
                front_face: spec.front_face,
                back_face: spec.back_face,
                instance_id: spec.instance_id,
            })
        }
        IMPENDING_HANDLER_ID => {
            let spec = parse_impending_spec(ability)?;
            wrap_permission(CastPermission::Impending {
                mana: spec.mana,
                time_counters: spec.time_counters,
            })
        }
        EVOKE_HAND_EXILE_HANDLER_ID => {
            let spec = parse_evoke_hand_exile_spec(ability)?;
            verify_evoke_hand_exile_source(ctx, ability, &spec)?;
            wrap_permission(CastPermission::EvokeHandExile {
                mana: ZERO_MANA,
                exile_hand_color: spec.color,
            })
        }
        SOURCE_ONCE_OWN_TURN_HANDLER_ID => {
            let spec = parse_source_once_own_turn_spec(ctx, ability)?;
            wrap_permission(CastPermission::SourceOnceOwnTurn {
                origins: spec.origins,
                predicates_any: spec.predicates_any,
                without_mana_cost: spec.without_mana_cost,
            })
        }
        BESTOW_HANDLER_ID => lower_bestow_permission(ctx, ability, raw),
        GRAVEYARD_DISCARD_HANDLER => lower_graveyard_discard(ctx, ability),
        GRAVEYARD_PAID_HANDLER => lower_graveyard_paid(ctx, ability),
        FIXED_PUBLIC_ALT_COST_HANDLER_ID => lower_alternative_fixed_mana(ctx, ability, raw),
        FIXED_BATTLEFIELD_GRANT_HANDLER_ID => {
            let spec = parse_fixed_battlefield_grant_spec(ctx, ability)?;
            if ctx.record.layout == "split"
                && matches!((spec.origin, spec.turn_limited_scope),
                    (BattlefieldGrantOrigin::Exile, Some(BattlefieldGrantTurnLimitedScope::ExiledSpell))
                    | (BattlefieldGrantOrigin::Hand, Some(BattlefieldGrantTurnLimitedScope::OwnTurnHandLife)))
                && matches!(
                    super::layouts_extra::validate_split_faces(ctx.record, ctx.program, ctx.schema_version),
                    Ok(split) if split.subfamily == super::layouts_extra::SplitSubfamily::Room
                )
            {
                let price = if spec.origin == BattlefieldGrantOrigin::Exile {
                    "zero-mana exile casting"
                } else {
                    "own-turn hand casting for life equal to mana value"
                };
                return Err(LoweringError::native(format!(
                    "Room {price} requires an unlocked-door quote and a committed per-source turn use"
                )));
            }
            wrap_permission(CastPermission::BattlefieldAltCostGrant {
                mana: spec.mana,
                origin: spec.origin,
                predicate: spec.predicate,
                without_mana_cost: spec.without_mana_cost,
                turn_limited_scope: spec.turn_limited_scope,
            })
        }
        SACRIFICE_FLASHBACK_HANDLER_ID => lower_sacrifice_flashback(ctx, ability),
        TAP_FLASHBACK_HANDLER_ID => lower_tap_flashback(ctx, ability),
        COMMANDER_FLASHBACK_HANDLER_ID => lower_commander_flashback(&ctx, ability),
        SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID => lower_controlled_subtype_graveyard_cast(ctx, ability),
        SELF_ZONE_PUBLIC_STATE_HANDLER_ID => lower_public_graveyard_cast(ctx, ability),
        GRANTED_ESCAPE_HANDLER_ID => Err(LoweringError::native(
            "Source-granted Escape requires dynamic printed-cost Escape permission support",
        )),
        NONMANA_MORPH_HANDLER_ID => lower_nonmana_morph(ability),
        VARIABLE_X_MORPH_HANDLER_ID | VARIABLE_X_MEGAMORPH_HANDLER_ID => {
            Err(LoweringError::native(format!(
                "Variable-X face-down handler {first_id:?} is not yet represented on CastPermission"
            )))
        }
        VARIABLE_X_DISGUISE_HANDLER_ID => super::face_down::lower_disguise(ability),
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
        BEAM_ME_UP_HANDLER_ID => lower_beam_me_up_permission(ability),
        HARMONIZE_FIXED_MANA_HANDLER_ID => lower_harmonize_permission(ctx, ability, false),
        HARMONIZE_ANNOUNCED_X_HANDLER_ID => lower_harmonize_permission(ctx, ability, true),
        OFFERING_HANDLER_ID => lower_offering_permission(ctx, ability),
        MORPH_HANDLER_ID | MEGAMORPH_HANDLER_ID | DISGUISE_HANDLER_ID | CLOAK_HANDLER_ID => {
            super::face_down::lower_any_face_down_permission(ability)
        }
        TOP_OF_LIBRARY_HANDLER_ID => lower_top_of_library(ability),
        LIBRARY_TOP_ACTION_HANDLER_ID => {
            if let Some(permission) = top_library_land::lower_combined(ctx, ability)? {
                Ok(Some(AbilityKind::StaticActionPermission { permission }))
            } else {
                lower_library_top_action(ability)
            }
        }
        DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID => lower_declare_attackers_restriction(ability),
        SELF_CAST_RESTRICTION_HANDLER_ID => lower_self_cast_restriction(ability),
        CAST_FROM_EXILE_HANDLER_ID => lower_cast_from_exile(ability),
        _ => Ok(None),
    }
}

fn wrap_static_action_permission(
    permission: StaticActionPermission,
) -> LoweringResult<Option<StaticActionPermission>> {
    validate_static_permission(permission)
        .map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(Some(permission))
}

/// Return one source-verified `StaticActionPermission` for the 5 closed
/// static `action.permission` handler families, or `Ok(None)` for unrelated abilities
/// and `schema_version < 6`.
pub fn lower_static_action_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<StaticActionPermission>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }
    if let Some(permission) = top_library_land::lower_combined(ctx, ability)? {
        return wrap_static_action_permission(permission);
    }
    let matching: Vec<&Value> = ability
        .handlers
        .iter()
        .filter(|row| {
            row.get("handler_id")
                .and_then(Value::as_str)
                .is_some_and(|id| STATIC_ACTION_PERMISSION_HANDLERS.contains(&id))
        })
        .collect();
    if matching.is_empty() {
        return Ok(None);
    }
    let first_id = matching[0]
        .get("handler_id")
        .and_then(Value::as_str)
        .unwrap_or("");
    let (expected_zone, required_cap): (&str, &str) = match first_id {
        HANDLER_LIBRARY_TOP_VISIBILITY => ("battlefield", LIBRARY_TOP_VISIBILITY_CAPABILITY),
        HANDLER_ADDITIONAL_LAND_PLAY => ("battlefield", ADDITIONAL_LAND_PLAY_CAPABILITY),
        HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS => {
            ("battlefield", ADDITIONAL_LAND_PLAY_ALL_PLAYERS_CAPABILITY)
        }
        HANDLER_OPENING_HAND_BATTLEFIELD => ("hand", OPENING_HAND_BATTLEFIELD_CAPABILITY),
        HANDLER_LAND_PLAY_OWN_GRAVEYARD => ("battlefield", LAND_PLAY_OWN_GRAVEYARD_CAPABILITY),
        _ => return Ok(None),
    };
    let Some(checked) = closed_carrier(
        ability,
        STATIC_ACTION_PERMISSION_HANDLERS,
        Some(ACTION_PERMISSION_EVENT),
        Some(expected_zone),
        &[required_cap],
    )?
    else {
        return Ok(None);
    };
    let expected_keys: &[&str] = match first_id {
        HANDLER_LIBRARY_TOP_VISIBILITY => &[
            "event",
            "handler_id",
            "schema_version",
            "scope",
            "visibility",
        ],
        HANDLER_ADDITIONAL_LAND_PLAY | HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS => {
            &["amount", "event", "handler_id", "schema_version"]
        }
        HANDLER_OPENING_HAND_BATTLEFIELD => &[
            "event",
            "handler_id",
            "permission",
            "requires_complete_card_program",
            "schema_version",
        ],
        HANDLER_LAND_PLAY_OWN_GRAVEYARD => &["event", "handler_id", "permission", "schema_version"],
        _ => return Ok(None),
    };
    if !has_exact_keys(checked, expected_keys)
        || !is_version_one(&checked["schema_version"])
        || exact_str(&checked["event"], first_id)? != ACTION_PERMISSION_EVENT
        || exact_str(&checked["handler_id"], first_id)? != first_id
    {
        return Err(LoweringError::native(format!(
            "{first_id} requires a closed v1 action.permission carrier"
        )));
    }

    let permission = match first_id {
        HANDLER_LIBRARY_TOP_VISIBILITY => {
            let scope = match exact_str(&checked["scope"], "library-top-visibility scope")? {
                "controller" => LibraryTopScope::Controller,
                "all_players" => LibraryTopScope::AllPlayers,
                other => {
                    return Err(LoweringError::native(format!(
                        "library-top-visibility scope {other:?} is outside the closed family"
                    )));
                }
            };
            let visibility = match exact_str(
                &checked["visibility"],
                "library-top-visibility visibility",
            )? {
                "controller" => LibraryTopVisibility::Controller,
                "public" => LibraryTopVisibility::Public,
                other => {
                    return Err(LoweringError::native(format!(
                        "library-top-visibility visibility {other:?} is outside the closed family"
                    )));
                }
            };
            StaticActionPermission::LibraryTopVisibility { scope, visibility }
        }
        HANDLER_ADDITIONAL_LAND_PLAY | HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS => {
            let amount = exact_u32(&checked["amount"], "additional-land-play amount")?;
            let scope = if first_id == HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS {
                LandPlayScope::AllPlayers
            } else {
                LandPlayScope::Controller
            };
            StaticActionPermission::AdditionalLandPlay { scope, amount }
        }
        HANDLER_OPENING_HAND_BATTLEFIELD => {
            let perm_name = exact_str(
                &checked["permission"],
                "opening-hand-battlefield permission",
            )?;
            if perm_name != "opening_hand_battlefield" {
                return Err(LoweringError::native(format!(
                    "opening-hand-battlefield permission {perm_name:?} is outside the closed family"
                )));
            }
            let requires_complete_card_program = exact_bool(
                &checked["requires_complete_card_program"],
                "opening-hand-battlefield requires_complete_card_program",
            )?;
            StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program,
            }
        }
        HANDLER_LAND_PLAY_OWN_GRAVEYARD => {
            let perm_name =
                exact_str(&checked["permission"], "land-play-own-graveyard permission")?;
            if perm_name != "land_play_from_own_graveyard" {
                return Err(LoweringError::native(format!(
                    "land-play-own-graveyard permission {perm_name:?} is outside the closed family"
                )));
            }
            StaticActionPermission::LandPlayOwnGraveyard
        }
        _ => return Ok(None),
    };

    wrap_static_action_permission(permission)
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
    if !ctx.is_current_face(ability) {
        return Err(LoweringError::native(
            "Native cast permission requires a single closed face-local authority",
        ));
    }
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
        || ability.ability_id != format!("static:{}:n{line}:flash", face.face_id)
        || ability.template_id() != Some(FLASH_TEMPLATE_ID)
        || !has_exact_keys(perm, &["schema_version", "scope", "timing"])
    {
        return Err(LoweringError::native(
            "Printed Flash timing does not match the stock single-face source row",
        ));
    }
    wrap_permission(CastPermission::PrintedFlash)
}

fn lower_classic_flash_cleanup(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[CLASSIC_FLASH_CLEANUP_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[CLASSIC_FLASH_CLEANUP_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[CLASSIC_FLASH_CLEANUP_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Classic flash cleanup permission requires a closed v1 carrier",
        ));
    }
    let perm = checked["permission"].as_object().ok_or_else(|| {
        LoweringError::native("Classic flash cleanup permission payload must be an object")
    })?;
    if !has_exact_keys(perm, &["schema_version", "scope", "timing"])
        || !is_version_one(&perm["schema_version"])
        || perm.get("scope").and_then(Value::as_str) != Some("this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Classic flash cleanup permission payload is outside the closed envelope",
        ));
    }
    wrap_permission(CastPermission::ClassicFlashCleanup)
}

fn lower_mana_surcharge_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[MANA_SURCHARGE_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[MANA_SURCHARGE_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[MANA_SURCHARGE_FLASH_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "schema_version", "surcharge"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Mana surcharge flash permission requires a closed v1 carrier",
        ));
    }
    let surcharge = checked["surcharge"].as_object().ok_or_else(|| {
        LoweringError::native("Mana surcharge flash payload must be an object")
    })?;
    if !has_exact_keys(surcharge, &["generic", "schema_version"])
        || !is_version_one(&surcharge["schema_version"])
    {
        return Err(LoweringError::native(
            "Mana surcharge flash surcharge must specify only schema_version=1 and generic",
        ));
    }
    let generic = exact_u16(&surcharge["generic"], "mana surcharge flash generic")?;
    if generic == 0 {
        return Err(LoweringError::native(
            "Mana surcharge flash generic cost must be at least 1",
        ));
    }
    wrap_permission(CastPermission::ManaSurchargeFlash {
        mana: ManaCost {
            generic,
            colored: [0; 6],
        },
    })
}

fn lower_tap_permanents_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let expected_caps = [
        FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
        FLASH_CAPABILITY,
        TAP_PERMANENTS_FLASH_CAPABILITY,
    ];
    let Some(checked) = closed_carrier(
        ability,
        &[TAP_PERMANENTS_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &expected_caps,
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &expected_caps)
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "schema_version", "tap_cost"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Tap permanents flash permission requires a closed v1 carrier",
        ));
    }
    let tap_cost = checked["tap_cost"].as_object().ok_or_else(|| {
        LoweringError::native("Tap permanents flash tap_cost must be an object")
    })?;
    if !has_exact_keys(
        tap_cost,
        &["count", "keywords_all", "permanent_types", "schema_version"],
    ) || !is_version_one(&tap_cost["schema_version"])
    {
        return Err(LoweringError::native(
            "Tap permanents flash tap_cost is outside the closed v1 envelope",
        ));
    }
    let count = exact_u16(&tap_cost["count"], "tap permanents flash count")?;
    let raw_types = tap_cost["permanent_types"].as_array().ok_or_else(|| {
        LoweringError::native("Tap permanents flash permanent_types must be an array")
    })?;
    let mut permanent_types = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let name = exact_str(item, "tap permanents flash permanent_type")?;
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Tap permanents flash unsupported card type {name:?}"
            ))
        })?;
        if !permanent_types.contains(&card_type) {
            permanent_types.push(card_type);
        }
    }
    permanent_types.sort();
    let raw_keywords = tap_cost["keywords_all"].as_array().ok_or_else(|| {
        LoweringError::native("Tap permanents flash keywords_all must be an array")
    })?;
    let mut keywords_all = Vec::with_capacity(raw_keywords.len());
    for item in raw_keywords {
        let name = exact_str(item, "tap permanents flash keyword")?;
        let keyword = keyword_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Tap permanents flash unsupported keyword {name:?}"
            ))
        })?;
        if !keywords_all.contains(&keyword) {
            keywords_all.push(keyword);
        }
    }
    keywords_all.sort();
    wrap_permission(CastPermission::TapPermanentsFlash {
        count,
        permanent_types,
        keywords_all,
    })
}

fn lower_commander_target_flash(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[COMMANDER_TARGET_FLASH_HANDLER_ID],
        Some("cast.permission"),
        Some("playable"),
        &[COMMANDER_TARGET_FLASH_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !require_exact_capability_set(ability, &[COMMANDER_TARGET_FLASH_CAPABILITY])
        || !has_exact_keys(
            checked,
            &["event", "handler_id", "permission", "schema_version"],
        )
        || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.permission")
    {
        return Err(LoweringError::native(
            "Commander target flash permission requires a closed v1 carrier",
        ));
    }
    let perm = checked["permission"].as_object().ok_or_else(|| {
        LoweringError::native("Commander target flash permission payload must be an object")
    })?;
    if !has_exact_keys(perm, &["schema_version", "scope", "timing"])
        || perm.get("schema_version").and_then(Value::as_u64) != Some(2)
        || perm.get("scope").and_then(Value::as_str) != Some("commander_target_this_face")
        || perm.get("timing").and_then(Value::as_str) != Some("instant")
    {
        return Err(LoweringError::native(
            "Commander target flash permission payload is outside the closed v2 envelope",
        ));
    }
    wrap_permission(CastPermission::CommanderTargetFlash)
}

fn verified_cast_condition_line<'a>(
    ctx: &'a LoweringContext<'_>, ability: &AbilityIR, template: &str,
) -> LoweringResult<&'a str> {
    let invalid = || LoweringError::native("conditional casting needs the verified printed source");
    if ctx.schema_version < 6 || ability.template_id() != Some(template) {
        return Err(invalid());
    }
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let text = char_slice(&ctx.face.ok_or_else(invalid)?.oracle_text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, text, "conditional casting")?;
    Ok(text)
}

/// Bind the public predicate to the complete supported clause. This avoids
/// accepting a dropped rider just because its remaining query still parses.
fn verify_public_cast_threshold(
    text: &str,
    condition: &_np_rules_native::game::artifacts::quantity::PublicCondition,
    flash: bool,
) -> LoweringResult<()> {
    use _np_rules_native::game::artifacts::quantity::{PublicCondition, QueryDomain, TurnMetric};
    let invalid = || LoweringError::native("public cast predicate differs from its printed clause");
    let PublicCondition::QuantityAtLeast { quantity, minimum, .. } = condition else {
        return Err(invalid());
    };
    let line = without_parenthetical_reminder(text);
    let line = line.trim().to_lowercase();
    let line = line.strip_prefix("spell mastery \u{2014} ").unwrap_or(&line);
    let pred = &quantity.predicate;
    let color = |c: &ManaColor| match c {
        ManaColor::White => "white", ManaColor::Blue => "blue", ManaColor::Black => "black",
        ManaColor::Red => "red", ManaColor::Green => "green", ManaColor::Colorless => "colorless",
    };
    let agrees = match (&quantity.domain, flash, *minimum) {
        (QueryDomain::Battlefield, _, 1) if pred.colors_any.len() == 2 => {
            let left = color(&pred.colors_any[0]);
            let right = color(&pred.colors_any[1]);
            [(left, right), (right, left)].iter().any(|(a, b)| {
                let clause = format!("as long as you control a {a} or {b} permanent");
                if flash {
                    line == format!("{clause}, you may cast this spell as though it had flash.")
                } else {
                    line == format!("you may cast this card from your graveyard {clause}.")
                }
            })
        }
        (QueryDomain::Battlefield, true, 1) if pred.subtypes_all.len() == 1 =>
            line == format!("you may cast this spell as though it had flash if you control a {}.", pred.subtypes_all[0]),
        (QueryDomain::Battlefield, false, 3) if pred.subtypes_any.len() == 2 => {
            let left = &pred.subtypes_any[0];
            let right = &pred.subtypes_any[1];
            [(left, right), (right, left)].iter().any(|(a, b)| {
                line == format!("you may cast this card from your graveyard as long as you control three or more tapped {a}s and/or {b}s.")
            })
        }
        (QueryDomain::TurnHistory(TurnMetric::LifeGained { .. }), false, 1) =>
            line == "you may cast this card from your graveyard if you gained life this turn.",
        (QueryDomain::Graveyard { .. }, true, 2) =>
            line == "if there are two or more instant and/or sorcery cards in your graveyard, you may cast this spell as though it had flash.",
        (QueryDomain::Graveyard { .. }, true, 3) if pred.subtypes_all.len() == 1 =>
            line == format!("if there are three or more {} cards in your graveyard, you may cast this spell as though it had flash.", pred.subtypes_all[0]),
        _ => false,
    };
    agrees.then_some(()).ok_or_else(invalid)
}

fn lower_controlled_subtype_graveyard_cast(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::artifacts::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    let invalid = || LoweringError::native("graveyard cast subtype differs from its source clause");
    let Some(raw) = closed_carrier(
        ability,
        &[SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID],
        Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("graveyard"),
        &["casting.zone.self_graveyard.controlled_subtype"],
    )? else { return Ok(None); };
    if !has_exact_keys(raw, &["handler_id", "schema_version", "event", "source_zone", "controlled_subtypes_any"])
        || raw["source_zone"].as_str() != Some("graveyard")
        || raw["event"].as_str() != Some(SELF_PUBLIC_ZONE_CAST_EVENT)
        || !is_version_one(&raw["schema_version"])
    {
        return Err(invalid());
    }
    let raw_types = raw["controlled_subtypes_any"].as_array().ok_or_else(invalid)?;
    let [subtype] = raw_types.as_slice() else { return Err(invalid()); };
    let subtype = subtype.as_str().ok_or_else(invalid)?;
    if subtype.is_empty() || !subtype.bytes().all(|c| c.is_ascii_lowercase()) {
        return Err(invalid());
    }
    let printed = verified_cast_condition_line(ctx, ability, "self-graveyard-cast-controlled-subtype-v1")?;
    let article = if subtype.starts_with(['a', 'e', 'i', 'o', 'u']) { "an" } else { "a" };
    if !printed.eq_ignore_ascii_case(&format!("You may cast this card from your graveyard as long as you control {article} {subtype}.")) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::GraveyardIf {
        condition: Box::new(PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    subtypes_all: vec![subtype.into()],
                    ..ObjectPredicate::default()
                },
            },
            minimum: 1,
        }),
    })
}

fn lower_public_graveyard_cast(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(
        ability, &[SELF_ZONE_PUBLIC_STATE_HANDLER_ID], Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("graveyard"), &[
            "casting.zone.self_graveyard.controlled_subtype",
            "continuous.characteristics.fixed_public_state",
        ],
    )? else {
        return Ok(None);
    };
    let invalid = || LoweringError::native("unsupported public graveyard cast condition");
    let text = verified_cast_condition_line(ctx, ability, "self-graveyard-cast-public-state-v1")?;
    if !has_exact_keys(raw, &["event", "handler_id", "source_zone", "schema_version", "source_condition"])
        || raw["source_zone"].as_str() != Some("graveyard")
        || raw["schema_version"].as_u64() != Some(2)
        || !text.starts_with("You may cast this card from your graveyard ")
    {
        return Err(invalid());
    }
    let raw_condition = &raw["source_condition"];
    if raw_condition.get("kind").and_then(Value::as_str) == Some("history_count_at_least") {
        let name = &ctx.face.ok_or_else(invalid)?.name;
        let expected = serde_json::json!({
            "amount": 1, "counter_name": null, "kind": "history_count_at_least", "schema_version": 8,
            "history_query": {
                "creature_subtype": null, "event": "permanent_died", "excluded_name": name,
                "excluded_subtype": null, "excluded_types": [], "reduction": "count",
                "relation": "any_player", "schema_version": 5, "token": null,
                "types_all": ["creature"], "types_any": []
            }
        });
        if name.is_empty() || raw_condition != &expected
            || text != format!("You may cast this card from your graveyard if a creature not named {name} died this turn.")
            || !["condition.history.fixed_public_query", "condition.history.qualified_death_exclusion",
                 "zone.turn_history.permanent_death"].iter().all(|cap| ability.has_capability(cap))
        {
            return Err(invalid());
        }
        return wrap_permission(CastPermission::GraveyardAfterDifferentNameDeath);
    }
    if !matches!(
        (raw_condition.get("kind").and_then(Value::as_str),
         raw_condition.get("schema_version").and_then(Value::as_u64)),
        (Some("query_count_at_least"), Some(2)) | (Some("public_fact_at_least"), Some(4))
    ) {
        return Err(invalid());
    }
    let condition = super::quantities::lower_public_condition(raw_condition, ctx.schema_version)?;
    verify_public_cast_threshold(text, &condition, false)?;
    wrap_permission(CastPermission::GraveyardIf { condition: Box::new(condition) })
}

fn lower_conditional_flash(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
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
    if cond.get("schema_version").and_then(Value::as_u64) == Some(5)
        && cond.get("kind").and_then(Value::as_str) == Some("controller_creature_numeric_exists")
    {
        use super::predicates::public_state::{
            NumericCharacteristicKind, NumericComparison, parse_controller_creature_numeric_exists,
        };
        let parsed = parse_controller_creature_numeric_exists(6, cond)?;
        if ability.active_zone != "playable" || parsed.exclude_ref.is_some()
            || parsed.numeric_characteristic.characteristic != NumericCharacteristicKind::Power
            || parsed.numeric_characteristic.comparison != NumericComparison::AtLeast
            || parsed.numeric_characteristic.value != 4
            || !["condition.creature.fixed_numeric_exists", "continuous.characteristics.fixed_public_state",
                 "timing.cast.printed_flash"].iter().all(|c| has_capability(ability, c))
        {
            return Err(LoweringError::native("conditional Flash needs the exact controller power threshold"));
        }
        return wrap_permission(CastPermission::FlashWithCondition {
            condition: FlashCondition::ControllerPowerFour,
        });
    }
    let cond_ver = cond.get("schema_version").and_then(Value::as_u64);
    let cond_kind = cond.get("kind").and_then(Value::as_str);
    let amount = cond.get("amount").and_then(Value::as_u64);
    let counter_null = cond.get("counter_name").is_some_and(Value::is_null);

    if let Some(condition) = super::continuous::conditional_flash::lower_timing(ctx, ability)? {
        return wrap_permission(CastPermission::FlashIf { condition: Box::new(condition) });
    }
    if cond_ver == Some(2) && cond_kind == Some("query_count_at_least") {
        let line = verified_cast_condition_line(ctx, ability, "conditional-self-flash-v1")?;
        if ability.active_zone != "playable"
            || !ability.has_capability("timing.cast.printed_flash")
            || !ability.has_capability("continuous.characteristics.fixed_public_state")
            || !line.contains("as though it had flash")
        {
            return Err(LoweringError::native("invalid conditional Flash source"));
        }
        let condition = super::quantities::lower_public_condition(
            &checked["source_condition"], ctx.schema_version,
        )?;
        verify_public_cast_threshold(line, &condition, true)?;
        return wrap_permission(CastPermission::FlashIf { condition: Box::new(condition) });
    }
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

fn lower_commander_flashback(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(ability, &[COMMANDER_FLASHBACK_HANDLER_ID], Some("cast.cost"),
        Some("all"), &["casting.flashback.owned_commander_reduction"])? else { return Ok(None); };
    validate_complete_card_carrier(raw, &["event","handler_id","schema_version","flashback",REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        COMMANDER_FLASHBACK_HANDLER_ID, "cast.cost", "Commander Flashback")?;
    let invalid = || LoweringError::native("Commander Flashback differs from its verified source");
    let proof = raw["flashback"].as_object().ok_or_else(invalid)?;
    if !has_exact_keys(proof, &["schema_version","ability_id","line_index","oracle_line",
        "cost_text","mana_cost","life_payment","owned_commander_reduction"])
        || !is_version_one(&proof["schema_version"]) || !proof["life_payment"].is_null()
        || proof["owned_commander_reduction"].as_bool() != Some(true)
        || ability.template_id() != Some("owned-commander-reduced-flashback-v1")
        || !require_exact_capability_set(ability, &["casting.flashback.owned_commander_reduction"])
    { return Err(invalid()); }
    let (line, printed) = validate_ab_line(proof, "Commander Flashback")?;
    verify_front_source_line(ctx, ability, line, printed, "Commander Flashback")?;
    let cost = exact_str(&proof["cost_text"], "Commander Flashback cost_text")?;
    let mana = checked_mana_vector(&proof["mana_cost"], true, "Commander Flashback")?;
    require_matching_ordinary_cost_text(cost, mana, "Commander Flashback")?;
    let verified = format!("Flashback {cost}. This spell costs {{X}} less to cast this way, where X is the greatest mana value of a commander you own on the battlefield or in the command zone.");
    if without_parenthetical_reminder(printed).trim() != verified { return Err(invalid()); }
    wrap_permission(CastPermission::CommanderFlashback { mana })
}

fn lower_fixed_flashback(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "cast.cost"
        || ability.active_zone != "all"
        || ability.template_id() != Some(FLASHBACK_TEMPLATE_ID)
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
    {
        return Err(LoweringError::native(
            "Flashback is outside the bound fixed-mana-only source line",
        ));
    }
    let life_payment = if proof["life_payment"].is_null() {
        if !require_exact_capability_set(ability, &[FLASHBACK_CAPABILITY]) {
            return Err(LoweringError::native(
                "Flashback requires the trusted fixed-mana cast-cost carrier",
            ));
        }
        0
    } else if ctx.schema_version >= 6 {
        let amount = exact_u32(&proof["life_payment"], "Flashback life_payment")?;
        if amount == 0
            || !require_exact_capability_set(
                ability,
                &[FLASHBACK_CAPABILITY, FIXED_LIFE_PAYMENT_CAPABILITY],
            )
        {
            return Err(LoweringError::native(
                "Flashback life_payment requires a positive u32 and fixed_life_payment capability",
            ));
        }
        amount
    } else {
        return Err(LoweringError::native(
            "Flashback life_payment requires schema version 6 or newer",
        ));
    };
    let (line, oracle_line) = validate_ab_line(proof, "Flashback")?;
    let cost_text = exact_str(&proof["cost_text"], "Flashback cost_text")?;
    let mana = checked_mana_vector(&proof["mana_cost"], true, "Flashback")?;
    require_matching_ordinary_cost_text(cost_text, mana, "Flashback")?;

    let cleaned = without_parenthetical_reminder(oracle_line);
    let cleaned_lower = cleaned.trim().trim_end_matches('.').to_ascii_lowercase();
    if life_payment == 0 {
        if !cleaned_lower.starts_with("flashback ") {
            return Err(LoweringError::native(
                "Flashback Oracle line does not match fixed-mana Flashback grammar",
            ));
        }
    } else {
        let expected_suffix = format!(", pay {life_payment} life");
        if !(cleaned_lower.starts_with("flashback\u{2014}")
            || cleaned_lower.starts_with("flashback\u{2013}"))
            || !cleaned_lower.ends_with(&expected_suffix)
        {
            return Err(LoweringError::native(
                "Flashback Oracle line does not match fixed-mana life-payment Flashback grammar",
            ));
        }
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
    wrap_permission(CastPermission::Flashback { mana, life_payment })
}

fn parse_nonmana_morph_color(raw: &Value) -> LoweringResult<Option<ManaColor>> {
    if raw.is_null() {
        return Ok(None);
    }
    let code = exact_str(raw, "Nonmana Morph color")?;
    let color = match code {
        "W" => ManaColor::White,
        "U" => ManaColor::Blue,
        "B" => ManaColor::Black,
        "R" => ManaColor::Red,
        "G" => ManaColor::Green,
        _ => {
            return Err(LoweringError::native(format!(
                "Nonmana Morph color {code:?} is unsupported"
            )));
        }
    };
    Ok(Some(color))
}

fn parse_nonmana_morph_subtype(raw: &Value) -> LoweringResult<Option<String>> {
    if raw.is_null() {
        return Ok(None);
    }
    let subtype = exact_str(raw, "Nonmana Morph subtype")?;
    if subtype.is_empty() || subtype.trim() != subtype {
        return Err(LoweringError::native(
            "Nonmana Morph subtype must be a non-empty trimmed string",
        ));
    }
    Ok(Some(subtype.to_string()))
}

fn build_nonmana_morph_predicate(
    zone: Zone,
    color: Option<ManaColor>,
    subtype: Option<String>,
) -> Option<ObjectPredicate> {
    if color.is_none() && subtype.is_none() {
        return None;
    }
    Some(ObjectPredicate {
        zones: vec![zone],
        colors_any: color.into_iter().collect(),
        subtypes_all: subtype.into_iter().collect(),
        ..ObjectPredicate::default()
    })
}

fn lower_nonmana_morph(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[NONMANA_MORPH_HANDLER_ID],
        Some("morph.action"),
        None,
        &[],
    )?
    else {
        return Ok(None);
    };
    if !ability.has_capability(NONMANA_MORPH_CAPABILITY) {
        return Err(LoweringError::native(format!(
            "Nonmana Morph lacks required capability {NONMANA_MORPH_CAPABILITY:?}"
        )));
    }
    super::context::has_exact_keys(
        &Value::Object(checked.clone()),
        &[
            "event",
            "handler_id",
            "morph",
            "requires_complete_card_program",
            "schema_version",
        ],
        "Nonmana Morph handler",
    )?;
    if !is_version_one(&checked["schema_version"])
        || !exact_bool(&checked["requires_complete_card_program"], "Nonmana Morph")?
        || exact_str(&checked["event"], "Nonmana Morph")? != "morph.action"
    {
        return Err(LoweringError::native(
            "Nonmana Morph requires closed v1 morph.action handler envelope",
        ));
    }
    let morph = super::context::has_exact_keys(
        &checked["morph"],
        &["nonmana_cost", "requirements", "schema_version"],
        "Nonmana Morph descriptor",
    )?;
    if morph["schema_version"].as_u64() != Some(3) {
        return Err(LoweringError::native(
            "Nonmana Morph descriptor requires schema_version 3",
        ));
    }
    let mana = checked_mana_vector(&morph["requirements"], true, "Nonmana Morph")?;
    let cost_obj = super::context::has_exact_keys(
        &morph["nonmana_cost"],
        &["color", "count", "kind", "schema_version", "subtype"],
        "Nonmana Morph nonmana_cost",
    )?;
    if !is_version_one(&cost_obj["schema_version"]) {
        return Err(LoweringError::native(
            "Nonmana Morph nonmana_cost requires schema_version 1",
        ));
    }
    let kind = exact_str(&cost_obj["kind"], "Nonmana Morph kind")?;
    let count = exact_u16(&cost_obj["count"], "Nonmana Morph count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Nonmana Morph count must be at least 1",
        ));
    }
    let color = parse_nonmana_morph_color(&cost_obj["color"])?;
    let subtype = parse_nonmana_morph_subtype(&cost_obj["subtype"])?;
    let additional_cost = match kind {
        "discard" => MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: build_nonmana_morph_predicate(Zone::Hand, color, subtype),
            },
        },
        "return" => MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count,
                predicate: build_nonmana_morph_predicate(Zone::Battlefield, color, subtype),
            },
        },
        "reveal" => MorphAdditionalCost::RevealFromHand {
            count,
            predicate: build_nonmana_morph_predicate(Zone::Hand, color, subtype),
        },
        "life" => {
            if color.is_some() || subtype.is_some() {
                return Err(LoweringError::native(
                    "Nonmana Morph life cost does not accept color or subtype filters",
                ));
            }
            MorphAdditionalCost::LifePayment {
                amount: u32::from(count),
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "Nonmana Morph cost kind {other:?} is unsupported"
            )));
        }
    };
    let permission = CastPermission::Morph {
        mana,
        additional_costs: vec![additional_cost],
    };
    permission
        .validate()
        .map_err(|msg| LoweringError::native(msg.to_string()))?;
    wrap_permission(permission)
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
    if !has_exact_keys(
        spec,
        &["schema_version", "ability_id", "line_index", "oracle_line"],
    ) || !is_version_one(&spec["schema_version"])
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
    if !has_exact_keys(
        spec,
        &["schema_version", "ability_id", "line_index", "oracle_line"],
    ) || !is_version_one(&spec["schema_version"])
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

fn lower_graveyard_paid(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use serde_json::json;
    let mut caps = vec![
        "casting.zone.self_graveyard.fixed_payment",
        "casting.zone.self_public_repeatable",
    ];
    let Some(raw) = closed_carrier(
        ability, &[GRAVEYARD_PAID_HANDLER], Some(SELF_PUBLIC_ZONE_CAST_EVENT), Some("all"), &caps,
    )? else {
        return Ok(None);
    };
    let label = "Graveyard fixed payment";
    validate_complete_card_carrier(
        raw,
        &["handler_id", "event", "schema_version", "source_zone", "payment",
          REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        GRAVEYARD_PAID_HANDLER, SELF_PUBLIC_ZONE_CAST_EVENT, label,
    )?;
    let invalid = || LoweringError::native("Invalid graveyard fixed payment or printed source");
    if ability.template_id() != Some("self-graveyard-fixed-payment-v1") {
        return Err(invalid());
    }
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let text = verified_front_text(ctx, ability, label)?;
    let printed = char_slice(text, start, end).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, printed, label)?;
    if printed == "You may cast this creature from your graveyard if you pay {1} more to cast it for each other creature card in your graveyard." {
        caps.push("casting.zone.self_graveyard.creature_count_surcharge");
        if raw["source_zone"] != "graveyard"
            || !require_exact_capability_set(ability, &caps)
            || raw["payment"] != json!({
                "kind": "self_graveyard_fixed_payment", "schema_version": 2,
                "mana_cost": null, "additional_costs": [], "generic_per_other_creature_card": 1,
            })
        {
            return Err(invalid());
        }
        return wrap_permission(CastPermission::GraveyardPaid {
            mana: None, life: 0, selected: None, creature_surcharge: true,
        });
    }
    let action = printed.strip_prefix("Sarcophagus — ").unwrap_or(printed);
    let (is_creature, cost) = if let Some(cost) = action.strip_prefix(
        "You may cast this card from your graveyard by ",
    ) {
        (false, cost)
    } else if let Some(cost) = action.strip_prefix(
        "You may cast this creature from your graveyard by ",
    ) {
        (true, cost)
    } else {
        return Err(invalid());
    };
    let mut additional = Vec::new();
    let mut life = 0;
    let mut printed_mana = None;
    let mut selected = None;
    if let Some(terms) = cost.strip_suffix(" in addition to paying its other costs.") {
        let zone_terms = if let Some(terms) = terms.strip_prefix("paying ") {
            let (amount, rest) = terms.split_once(" life and ").ok_or_else(invalid)?;
            life = amount.parse::<u32>().map_err(|_| invalid())?;
            if life == 0 || life > i32::MAX as u32 || amount != life.to_string() {
                return Err(invalid());
            }
            caps.extend(["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone"]);
            additional.push(json!({"kind": "fixed_life_payment", "schema_version": 1, "amount": life}));
            rest
        } else {
            terms
        };
        selected = Some(match zone_terms {
            "discarding a card" => SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: None,
            },
            "exiling another creature card from your graveyard" => SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnGraveyard,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_all: vec![CardType::Creature],
                    ..Default::default()
                }),
            },
            "sacrificing an artifact or creature" => SelectedCost::sacrifice(
                1, SourceRelation::Another, Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact, CardType::Creature],
                    ..Default::default()
                }),
            ),
            _ => return Err(invalid()),
        });
    } else if let Some(terms) = cost.strip_prefix("paying ")
        .and_then(|text| text.strip_suffix(" rather than paying its mana cost."))
    {
        let (mana, sacrifice) = match terms.split_once(" and ") {
            None => (terms, false),
            Some((mana, "sacrificing two creatures")) if is_creature => (mana, true),
            Some(_) => return Err(invalid()),
        };
        printed_mana = Some(mana);
        if sacrifice {
            selected = Some(SelectedCost::sacrifice(
                2, SourceRelation::Another, Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                }),
            ));
        }
    } else {
        return Err(invalid());
    }
    if let Some(term) = &selected {
        let (operation, choice_field, zone, cap) = match term.operation {
            SelectedOperation::Discard => ("discard_one", "discard_cards", "hand",
                "casting.additional_cost.zone_change.fixed_discard"),
            SelectedOperation::Exile => ("exile_one_from_graveyard", "exile_cards", "graveyard",
                "casting.additional_cost.zone_change.fixed_exile"),
            SelectedOperation::Sacrifice => ("sacrifice_one", "sacrifice_cards", "battlefield",
                "casting.additional_cost.fixed_sacrifice"),
            _ => return Err(invalid()),
        };
        let controller = (term.access == PayerAccess::ControlledBattlefield).then_some("$actor");
        let owner = controller.is_none().then_some("$actor");
        let types_all = if matches!(term.operation, SelectedOperation::Exile) || term.count == 2 {
            vec!["creature"]
        } else { vec![] };
        let types_any = if term.operation == SelectedOperation::Sacrifice && term.count == 1 {
            vec!["artifact", "creature"]
        } else { vec![] };
        caps.push(cap);
        additional.push(json!({
            "kind": "zone_change", "schema_version": 1, "operation": operation,
            "choice_field": choice_field, "count": term.count,
            "predicate": {
                "colors_all": [], "colors_any": [], "controller": controller, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": true, "owner": owner, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": types_all, "types_any": types_any,
                "zones": [zone]
            }
        }));
    }
    if raw["source_zone"] != "graveyard"
        || !require_exact_capability_set(ability, &caps)
        || raw["payment"] != json!({
            "kind": "self_graveyard_fixed_payment", "schema_version": 1,
            "mana_cost": printed_mana, "additional_costs": additional,
        })
    {
        return Err(invalid());
    }
    let mana = if let Some(text) = printed_mana {
        let (mana, complex) = parse_printed_mana_cost(Some(text))?;
        if !complex.is_empty() { return Err(invalid()); }
        Some(mana)
    } else {
        None
    };
    wrap_permission(CastPermission::GraveyardPaid { mana, life, selected, creature_surcharge: false })
}

fn lower_graveyard_discard(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(raw) = closed_carrier(
        ability, &[GRAVEYARD_DISCARD_HANDLER], Some(SELF_PUBLIC_ZONE_CAST_EVENT),
        Some("all"), GRAVEYARD_DISCARD_CAPS,
    )? else {
        return Ok(None);
    };
    let label = "Graveyard discard";
    validate_complete_card_carrier(
        raw,
        &["handler_id", "event", "schema_version", "source_zone", "payment",
          REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
        GRAVEYARD_DISCARD_HANDLER, SELF_PUBLIC_ZONE_CAST_EVENT, label,
    )?;
    let invalid = || LoweringError::native("Invalid graveyard discard payment or printed source");
    let payment = raw["payment"].as_object().ok_or_else(invalid)?;
    if raw["source_zone"].as_str() != Some("graveyard")
        || !has_exact_keys(payment, &["schema_version", "discard_count"])
        || !is_version_one(&payment["schema_version"])
        || !require_exact_capability_set(ability, GRAVEYARD_DISCARD_CAPS)
        || ability.template_id() != Some("self-graveyard-fixed-discard-v1")
    {
        return Err(invalid());
    }
    let count = exact_u16(&payment["discard_count"], label)?;
    let quantity = match count {
        1 => "a card",
        2 => "two cards",
        _ => return Err(invalid()),
    };
    let text = format!("You may cast this card from your graveyard by discarding {quantity} in addition to paying its other costs.");
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    verify_front_source_line(ctx, ability, line, &text, label)?;
    if char_slice(&ctx.face.ok_or_else(invalid)?.oracle_text, start, end) != Some(text.as_str()) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::GraveyardDiscard { count })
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
        || !exact_bool(
            &descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            "self public cast",
        )?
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
    let (material, requires_max_speed) = slice.trim().strip_prefix("Max speed — ")
        .map_or((slice, false), |body| (body, true));
    if parse_self_public_zones_from_text(material).as_deref() != Some(zones.as_slice())
        || requires_max_speed && (ctx.schema_version != 6 || zones != [Zone::Graveyard]
            || face.type_line.split('—').next().is_some_and(|types|
                types.split_whitespace().any(|word| word.eq_ignore_ascii_case("land"))))
    {
        return Err(LoweringError::native(
            "Public-zone cast permission does not match its source line",
        ));
    }
    wrap_permission(CastPermission::PrintedPublicZones { zones, requires_max_speed })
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
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "filter"],
    ) || !is_version_one(&checked["schema_version"])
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

const LIBRARY_TOP_QUERY_KEYS: &[&str] = &[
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

fn empty_filtered_top_of_library() -> TopOfLibraryFilter {
    TopOfLibraryFilter::Filtered {
        types_all: Vec::new(),
        types_any: Vec::new(),
        subtypes_all: Vec::new(),
        subtypes_any: Vec::new(),
        supertypes_all: Vec::new(),
        keywords_all: Vec::new(),
        keywords_any: Vec::new(),
        allow_lands: false,
        exclude_lands: false,
        historic: false,
    }
}

fn parse_library_top_query_base(value: &Value) -> Option<&Map<String, Value>> {
    let query = value.as_object()?;
    if !has_exact_keys(query, LIBRARY_TOP_QUERY_KEYS) {
        return None;
    }
    let always_empty = ["colors_all", "colors_any", "zones"]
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
    if !always_empty || !null_fields || query["include_phased_out"].as_bool() != Some(false) {
        return None;
    }
    Some(query)
}

fn is_empty_array_field(query: &Map<String, Value>, key: &str) -> bool {
    query[key].as_array().is_some_and(Vec::is_empty)
}

fn has_only_string_array_field(query: &Map<String, Value>, key: &str, expected: &[&str]) -> bool {
    let Some(arr) = query[key].as_array() else {
        return false;
    };
    arr.len() == expected.len()
        && expected
            .iter()
            .zip(arr.iter())
            .all(|(want, got)| got.as_str() == Some(*want))
}

fn is_unqualified_land_query(value: &Value) -> bool {
    let Some(query) = parse_library_top_query_base(value) else {
        return false;
    };
    has_only_string_array_field(query, "types_all", &["land"])
        && [
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "supertypes_all",
            "types_any",
        ]
        .iter()
        .all(|key| is_empty_array_field(query, key))
}

fn is_snow_land_query(value: &Value) -> bool {
    let Some(query) = parse_library_top_query_base(value) else {
        return false;
    };
    has_only_string_array_field(query, "types_all", &["land"])
        && has_only_string_array_field(query, "supertypes_all", &["snow"])
        && [
            "excluded_types",
            "keywords_all",
            "subtypes_all",
            "types_any",
        ]
        .iter()
        .all(|key| is_empty_array_field(query, key))
}

#[derive(Debug, Eq, PartialEq)]
enum HistoricComponent {
    Artifact,
    Legendary,
    Saga,
}

fn parse_historic_land_component(value: &Value) -> Option<HistoricComponent> {
    let query = parse_library_top_query_base(value)?;
    if !is_empty_array_field(query, "excluded_types")
        || !is_empty_array_field(query, "keywords_all")
        || !is_empty_array_field(query, "types_any")
    {
        return None;
    }
    if has_only_string_array_field(query, "types_all", &["artifact", "land"])
        && is_empty_array_field(query, "supertypes_all")
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Artifact)
    } else if has_only_string_array_field(query, "types_all", &["land"])
        && has_only_string_array_field(query, "supertypes_all", &["legendary"])
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Legendary)
    } else if has_only_string_array_field(query, "types_all", &["land"])
        && is_empty_array_field(query, "supertypes_all")
        && has_only_string_array_field(query, "subtypes_all", &["saga"])
    {
        Some(HistoricComponent::Saga)
    } else {
        None
    }
}

fn parse_historic_spell_component(value: &Value) -> Option<HistoricComponent> {
    let query = parse_library_top_query_base(value)?;
    if !has_only_string_array_field(query, "excluded_types", &["land"])
        || !is_empty_array_field(query, "keywords_all")
        || !is_empty_array_field(query, "types_any")
    {
        return None;
    }
    if has_only_string_array_field(query, "types_all", &["artifact"])
        && is_empty_array_field(query, "supertypes_all")
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Artifact)
    } else if is_empty_array_field(query, "types_all")
        && has_only_string_array_field(query, "supertypes_all", &["legendary"])
        && is_empty_array_field(query, "subtypes_all")
    {
        Some(HistoricComponent::Legendary)
    } else if is_empty_array_field(query, "types_all")
        && is_empty_array_field(query, "supertypes_all")
        && has_only_string_array_field(query, "subtypes_all", &["saga"])
    {
        Some(HistoricComponent::Saga)
    } else {
        None
    }
}

fn has_all_historic_components<F>(queries: &[Value], parse: F) -> bool
where
    F: Fn(&Value) -> Option<HistoricComponent>,
{
    if queries.len() != 3 {
        return false;
    }
    let mut seen = [false; 3];
    for query in queries {
        let idx = match parse(query) {
            Some(HistoricComponent::Artifact) => 0,
            Some(HistoricComponent::Legendary) => 1,
            Some(HistoricComponent::Saga) => 2,
            None => return false,
        };
        if seen[idx] {
            return false;
        }
        seen[idx] = true;
    }
    seen.into_iter().all(|present| present)
}

#[derive(Debug, Eq, PartialEq)]
enum SpellQueryShape {
    Unqualified,
    SingleType(CardType),
    TypesAny(Vec<CardType>),
    SingleSubtype(String),
    SingleSupertype(String),
    SingleKeyword(Keyword),
}

fn parse_normalized_token(raw: &str) -> Option<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed != raw || raw.to_ascii_lowercase() != raw {
        return None;
    }
    Some(raw.to_string())
}

fn parse_spell_query_shape(value: &Value) -> Option<SpellQueryShape> {
    let query = parse_library_top_query_base(value)?;
    if !has_only_string_array_field(query, "excluded_types", &["land"]) {
        return None;
    }
    let types_all = query["types_all"].as_array()?;
    let types_any = query["types_any"].as_array()?;
    let subtypes_all = query["subtypes_all"].as_array()?;
    let supertypes_all = query["supertypes_all"].as_array()?;
    let keywords_all = query["keywords_all"].as_array()?;

    let non_empty_count = usize::from(!types_all.is_empty())
        + usize::from(!types_any.is_empty())
        + usize::from(!subtypes_all.is_empty())
        + usize::from(!supertypes_all.is_empty())
        + usize::from(!keywords_all.is_empty());

    match non_empty_count {
        0 => Some(SpellQueryShape::Unqualified),
        1 if types_all.len() == 1 => {
            let card_type = card_type_from_name(types_all[0].as_str()?)?;
            if card_type == CardType::Land {
                return None;
            }
            Some(SpellQueryShape::SingleType(card_type))
        }
        1 if !types_any.is_empty() => {
            let mut out = Vec::with_capacity(types_any.len());
            for item in types_any {
                let card_type = card_type_from_name(item.as_str()?)?;
                if card_type == CardType::Land || out.contains(&card_type) {
                    return None;
                }
                out.push(card_type);
            }
            Some(SpellQueryShape::TypesAny(out))
        }
        1 if subtypes_all.len() == 1 => {
            let token = parse_normalized_token(subtypes_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleSubtype(token))
        }
        1 if supertypes_all.len() == 1 => {
            let token = parse_normalized_token(supertypes_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleSupertype(token))
        }
        1 if keywords_all.len() == 1 => {
            let keyword = keyword_from_name(keywords_all[0].as_str()?)?;
            Some(SpellQueryShape::SingleKeyword(keyword))
        }
        _ => None,
    }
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
    let land_queries = checked["land_queries"]
        .as_array()
        .ok_or_else(|| LoweringError::native("library-top-action land_queries must be an array"))?;
    let unsupported = || {
        LoweringError::native(
            "library-top-action query shape is outside the closed TopOfLibraryFilter family",
        )
    };
    let filter = match (land_queries.as_slice(), spell_queries.as_slice()) {
        ([land], []) if is_unqualified_land_query(land) => TopOfLibraryFilter::Lands,
        (lands, spells)
            if has_all_historic_components(lands, parse_historic_land_component)
                && has_all_historic_components(spells, parse_historic_spell_component) =>
        {
            let mut filter = empty_filtered_top_of_library();
            if let TopOfLibraryFilter::Filtered {
                allow_lands,
                historic,
                ..
            } = &mut filter
            {
                *allow_lands = true;
                *historic = true;
            }
            filter
        }
        ([land], [spell]) if is_snow_land_query(land) => match parse_spell_query_shape(spell) {
            Some(SpellQueryShape::SingleSupertype(supertype)) if supertype == "snow" => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    supertypes_all,
                    allow_lands,
                    ..
                } = &mut filter
                {
                    supertypes_all.push(supertype);
                    *allow_lands = true;
                }
                filter
            }
            _ => return Err(unsupported()),
        },
        ([land], [spell]) if is_unqualified_land_query(land) => {
            match parse_spell_query_shape(spell) {
                Some(SpellQueryShape::Unqualified) => TopOfLibraryFilter::Any,
                Some(SpellQueryShape::SingleType(card_type)) => {
                    let mut filter = empty_filtered_top_of_library();
                    if let TopOfLibraryFilter::Filtered {
                        types_all,
                        allow_lands,
                        ..
                    } = &mut filter
                    {
                        types_all.push(card_type);
                        *allow_lands = true;
                    }
                    filter
                }
                Some(SpellQueryShape::SingleSubtype(subtype)) => {
                    let mut filter = empty_filtered_top_of_library();
                    if let TopOfLibraryFilter::Filtered {
                        subtypes_all,
                        allow_lands,
                        ..
                    } = &mut filter
                    {
                        subtypes_all.push(subtype);
                        *allow_lands = true;
                    }
                    filter
                }
                _ => return Err(unsupported()),
            }
        }
        ([], [spell]) => match parse_spell_query_shape(spell) {
            Some(SpellQueryShape::Unqualified) => TopOfLibraryFilter::Nonland,
            Some(SpellQueryShape::SingleType(card_type)) => {
                TopOfLibraryFilter::CardType { card_type }
            }
            Some(SpellQueryShape::TypesAny(types)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    types_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *types_any = types;
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleSubtype(subtype)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    subtypes_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    subtypes_all.push(subtype);
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleSupertype(supertype)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    supertypes_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    supertypes_all.push(supertype);
                    *exclude_lands = true;
                }
                filter
            }
            Some(SpellQueryShape::SingleKeyword(keyword)) => {
                let mut filter = empty_filtered_top_of_library();
                if let TopOfLibraryFilter::Filtered {
                    keywords_all,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    keywords_all.push(keyword);
                    *exclude_lands = true;
                }
                filter
            }
            None => return Err(unsupported()),
        },
        ([], [subtype, noncreature])
            if matches!(parse_spell_query_shape(subtype),
                Some(SpellQueryShape::SingleSubtype(s)) if s == "spider")
                && parse_library_top_query_base(noncreature).is_some_and(|q| {
                    has_only_string_array_field(q, "excluded_types", &["creature", "land"])
                        && ["types_all", "types_any", "subtypes_all", "supertypes_all", "keywords_all"]
                            .iter().all(|key| is_empty_array_field(q, key))
                }) => TopOfLibraryFilter::NoncreatureOrSpider,
        ([], spells) if spells.len() >= 2 => {
            let mut subtypes = Vec::with_capacity(spells.len());
            let mut keywords = Vec::with_capacity(spells.len());
            let mut all_subtypes = true;
            let mut all_keywords = true;
            for spell in spells {
                match parse_spell_query_shape(spell) {
                    Some(SpellQueryShape::SingleSubtype(s)) => {
                        all_keywords = false;
                        if subtypes.contains(&s) {
                            return Err(unsupported());
                        }
                        subtypes.push(s);
                    }
                    Some(SpellQueryShape::SingleKeyword(k)) => {
                        all_subtypes = false;
                        if keywords.contains(&k) {
                            return Err(unsupported());
                        }
                        keywords.push(k);
                    }
                    _ => return Err(unsupported()),
                }
            }
            let mut filter = empty_filtered_top_of_library();
            if all_subtypes {
                if let TopOfLibraryFilter::Filtered {
                    subtypes_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *subtypes_any = subtypes;
                    *exclude_lands = true;
                }
                filter
            } else if all_keywords {
                if let TopOfLibraryFilter::Filtered {
                    keywords_any,
                    exclude_lands,
                    ..
                } = &mut filter
                {
                    *keywords_any = keywords;
                    *exclude_lands = true;
                }
                filter
            } else {
                return Err(unsupported());
            }
        }
        _ => return Err(unsupported()),
    };
    wrap_permission(CastPermission::PlayFromTopOfLibrary { filter })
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
    if let Some(window) = static_rules::lower_extended_self_cast_restriction(
        &Value::Object(checked.clone()),
        cond,
        cond_kind,
        version,
    )? {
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
        &[
            "handler_id",
            "schema_version",
            "event",
            "timing",
            "mana_cost",
        ],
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
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || !is_version_one(&checked["schema_version"])
        || checked["event"].as_str() != Some("cast.cost")
    {
        return Err(LoweringError::native(format!(
            "{label} requires a closed v1 cast.cost handler"
        )));
    }
    let payment = checked["payment"].as_object().ok_or_else(|| {
        LoweringError::native(format!("{label} payment descriptor must be an object"))
    })?;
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
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || !is_version_one(&checked["schema_version"])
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
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "payment"],
    ) || checked["schema_version"].as_u64() != Some(2)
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
        .filter(|arr| !arr.is_empty() && arr.len() <= MAX_ANY_OF_BRANCHES)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "Typed Affinity lowering requires 1..={MAX_ANY_OF_BRANCHES} characteristic queries"
            ))
        })?;
    let predicate = if queries.len() == 1 {
        let query_val = fold_singleton_subtypes_all(&queries[0])?;
        lower_object_predicate(
            &query_val,
            &[Zone::Battlefield],
            ControllerRelation::ContextController,
            false,
            ctx.schema_version,
            false,
            false,
        )?
    } else {
        let mut branches = Vec::with_capacity(queries.len());
        for query in queries {
            let query_val = fold_singleton_subtypes_all(query)?;
            branches.push(lower_object_predicate(
                &query_val,
                &[Zone::Battlefield],
                ControllerRelation::ContextController,
                false,
                ctx.schema_version,
                false,
                false,
            )?);
        }
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: branches,
            ..ObjectPredicate::default()
        }
    };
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

fn lower_beam_me_up_permission(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[BEAM_ME_UP_HANDLER_ID],
        Some("cast.cost"),
        Some("graveyard"),
        &[BEAM_ME_UP_CAPABILITY],
    )?
    else {
        return Ok(None);
    };
    if !has_exact_keys(
        checked,
        &["handler_id", "schema_version", "event", "spec", "fingerprint"],
    ) || exact_str(&checked["handler_id"], "Native Beam me up")? != BEAM_ME_UP_HANDLER_ID
        || !is_version_one(&checked["schema_version"])
        || exact_str(&checked["event"], "Native Beam me up")? != "cast.cost"
    {
        return Err(LoweringError::native(
            "Native Beam me up requires a closed v1 cast.cost carrier",
        ));
    }
    let spec = checked["spec"].as_object().ok_or_else(|| {
        LoweringError::native("Native Beam me up spec must be an object")
    })?;
    if !has_exact_keys(spec, &["schema_version", "cost_text", "generic", "colored"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Beam me up spec fields are closed",
        ));
    }
    let generic = exact_u16(&spec["generic"], "Native Beam me up generic")?;
    let colored_entries = spec["colored"].as_array().ok_or_else(|| {
        LoweringError::native("Native Beam me up colored must be an array")
    })?;
    const COLOR_ORDER: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
    let mut colored = [0u16; 6];
    let mut last_idx: Option<usize> = None;
    for entry in colored_entries {
        let pair = entry.as_array().ok_or_else(|| {
            LoweringError::native("Native Beam me up colored entry must be a [color, count] pair")
        })?;
        if pair.len() != 2 {
            return Err(LoweringError::native(
                "Native Beam me up colored entry must be a [color, count] pair",
            ));
        }
        let color = exact_str(&pair[0], "Native Beam me up color")?;
        let idx = COLOR_ORDER
            .iter()
            .position(|&candidate| candidate == color)
            .ok_or_else(|| {
                LoweringError::native("Malformed colored mana entry in Native Beam me up spec")
            })?;
        if last_idx.is_some_and(|prev| idx <= prev) {
            return Err(LoweringError::native(
                "Native Beam me up colored entries must be unique and canonically ordered",
            ));
        }
        last_idx = Some(idx);
        let count = exact_u16(&pair[1], "Native Beam me up colored count")?;
        if count == 0 {
            return Err(LoweringError::native(
                "Native Beam me up colored mana counts must be positive",
            ));
        }
        colored[idx] = count;
    }
    let mut canonical_cost = String::new();
    if generic > 0 || colored == [0; 6] {
        let _ = write!(&mut canonical_cost, "{{{generic}}}");
    }
    for (idx, color) in COLOR_ORDER.iter().enumerate() {
        for _ in 0..colored[idx] {
            let _ = write!(&mut canonical_cost, "{{{color}}}");
        }
    }
    let cost_text = exact_str(&spec["cost_text"], "Native Beam me up cost_text")?;
    if cost_text != canonical_cost {
        return Err(LoweringError::native(
            "Native Beam me up spec fields do not match canonical cost_text",
        ));
    }
    let mut canonical_spec = String::new();
    write_canonical_json(&checked["spec"], &mut canonical_spec)?;
    let mut expected_fp = String::with_capacity(64);
    for byte in digest(&SHA256, canonical_spec.as_bytes()).as_ref() {
        let _ = write!(&mut expected_fp, "{byte:02x}");
    }
    let fingerprint = exact_str(&checked["fingerprint"], "Native Beam me up fingerprint")?;
    if fingerprint != expected_fp {
        return Err(LoweringError::native(
            "Native Beam me up fingerprint does not match spec",
        ));
    }
    wrap_permission(CastPermission::BeamMeUp {
        mana: ManaCost { generic, colored },
    })
}

fn lower_harmonize_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    announced_x: bool,
) -> LoweringResult<Option<AbilityKind>> {
    let (handler_id, required_caps, expected_version): (&str, &[&str], u64) = if announced_x {
        (
            HARMONIZE_ANNOUNCED_X_HANDLER_ID,
            &[
                HARMONIZE_ANNOUNCED_X_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_DECLARED_EFFECT_AMOUNT_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            1,
        )
    } else {
        (
            HARMONIZE_FIXED_MANA_HANDLER_ID,
            &[
                HARMONIZE_FIXED_MANA_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            2,
        )
    };
    let Some(checked) = closed_carrier(
        ability,
        &[handler_id],
        Some("cast.cost"),
        Some("all"),
        required_caps,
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
            "harmonize",
        ],
        handler_id,
        "cast.cost",
        "Native Harmonize",
    )?;
    let spec = checked["harmonize"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Harmonize descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "mana"]) {
        return Err(LoweringError::native(
            "Native Harmonize cost fields are closed",
        ));
    }
    let version = exact_u64(&spec["schema_version"], "Native Harmonize schema_version")?;
    if version != expected_version {
        return Err(LoweringError::native(
            "Unsupported Native Harmonize schema_version for handler",
        ));
    }
    let mana = checked_mana_vector(&spec["mana"], true, "Native Harmonize")?;
    let invalid = || LoweringError::native("Harmonize price differs from its verified printed face");
    let (start, end, line) = source_span(ability).ok_or_else(invalid)?;
    let face = ctx.face.ok_or_else(invalid)?;
    let printed = char_slice(&face.oracle_text, start, end).ok_or_else(invalid)?;
    let template = if announced_x { "fixed-announced-x-harmonize-v1" } else { "fixed-mana-harmonize-v1" };
    if ability.template_id() != Some(template) {
        return Err(invalid());
    }
    verify_front_source_line(ctx, ability, line, printed, "Native Harmonize")?;
    let clause = without_parenthetical_reminder(printed);
    let cost = clause.trim().strip_prefix("Harmonize ").ok_or_else(invalid)?;
    let ordinary = if announced_x { cost.strip_prefix("{X}").ok_or_else(invalid)? } else { cost };
    require_matching_ordinary_cost_text(ordinary, mana, "Native Harmonize")?;
    // The printed X and the Harmonize X are the same declared quantity.
    let printed_x = face.mana_cost.as_deref().map_or(0, |cost| cost.matches("{X}").count());
    if printed_x != usize::from(u8::from(announced_x)) {
        return Err(invalid());
    }
    wrap_permission(CastPermission::Harmonize { mana, announced_x })
}

fn lower_offering_permission(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(checked) = closed_carrier(
        ability,
        &[OFFERING_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[OFFERING_CAPABILITY],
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
            "offering",
        ],
        OFFERING_HANDLER_ID,
        "cast.cost",
        "Native Offering",
    )?;
    let spec = checked["offering"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Offering descriptor must be an object"))?;
    if !has_exact_keys(spec, &["schema_version", "subtype"])
        || !is_version_one(&spec["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Offering declaration fields are closed",
        ));
    }
    let subtype = exact_str(&spec["subtype"], "Native Offering subtype")?;
    if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != subtype {
        return Err(LoweringError::native(
            "Native Offering subtype must be a non-empty trimmed lowercase string",
        ));
    }
    let bad_source = || LoweringError::native(
        "Native Offering subtype must match its verified printed source line",
    );
    let line = ability.source_line().ok_or_else(bad_source)?;
    let printed = ctx.face.and_then(|face| {
        usize::try_from(line).ok().and_then(|index| index.checked_sub(1))
            .and_then(|index| face.oracle_text.lines().nth(index))
    }).ok_or_else(bad_source)?;
    verify_front_source_line(ctx, ability, u64::from(line), printed, "Native Offering")?;
    let material = without_parenthetical_reminder(printed);
    if !material.strip_suffix('.').unwrap_or(&material)
        .eq_ignore_ascii_case(&format!("{subtype} offering"))
    {
        return Err(bad_source());
    }
    wrap_permission(CastPermission::Offering {
        subtype: subtype.to_string(),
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
            return lower_buyback_nonmana_lifecycle(ctx, ability, raw, lifecycle);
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
        ("web-slinging", _) if ctx.schema_version < 6 => {
            return Err(LoweringError::native("Web-slinging requires schema version 6+"));
        }
        _ => {}
    }
    let expected_version: u64 = match kind {
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" => 3,
        "suspend" => 2,
        "mayhem" => 4,
        "madness" | "warp" | "sneak" | "buyback" | "dash" | "blitz" | "retrace" | "web-slinging" => 1,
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
        "escape" | "foretell" | "plot" | "jump-start" | "rebound" | "aftermath" | "sneak" | "web-slinging"
    ) {
        required_caps.push(FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID);
    }
    if matches!(kind, "sneak" | "web-slinging") {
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
        if ctx.face.is_some_and(|face| {
            face.type_line
                .to_ascii_lowercase()
                .split(|c: char| !c.is_ascii_alphabetic())
                .any(|tok| tok == "land")
        }) {
            if !lifecycle["cost_text"].is_null() || !lifecycle["mana_cost"].is_null() {
                return Err(LoweringError::native("land Mayhem cannot carry a spell price"));
            }
            return Ok(Some(AbilityKind::StaticActionPermission {
                permission: StaticActionPermission::MayhemOwnLand,
            }));
        }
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
        "web-slinging" => {
            let printed = format!("Web-slinging {cost_text}");
            let reminder = format!(
                "{printed} (You may cast this spell for {cost_text} if you also return a tapped creature you control to its owner's hand.)"
            );
            if oracle_line != printed && oracle_line != reminder {
                return Err(LoweringError::native("Web-slinging source line mismatch"));
            }
            CastPermission::AlternateCostWithObjectCost {
                mana,
                condition: AlternativeCastCondition::Always,
                object_cost: SelectedCost {
                    operation: SelectedOperation::ReturnToOwnerHand,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::Any,
                        types_all: vec![CardType::Creature],
                        tapped: Some(true),
                        ..ObjectPredicate::default()
                    }),
                },
            }
        }
        "buyback" => CastPermission::Buyback {
            mana,
            additional_costs: Vec::new(),
        },
        "dash" => CastPermission::Dash { mana },
        "blitz" => CastPermission::Blitz { mana },
        _ => return Ok(None),
    };
    wrap_permission(permission)
}

fn lower_buyback_additional_cost(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<(BuybackAdditionalCost, &'static str)> {
    let label = "Native Buyback additional_cost";
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native(format!("{label} missing required key `kind`")))?,
        &format!("{label}.kind"),
    )?;
    match kind {
        "fixed_life_payment" => {
            if !has_exact_keys(map, &["schema_version", "kind", "amount"]) {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment requires schema_version 1"
                )));
            }
            let amount = exact_u32(&map["amount"], &format!("{label}.amount"))?;
            if amount == 0 {
                return Err(LoweringError::native(format!(
                    "{label} fixed_life_payment.amount must be >= 1"
                )));
            }
            Ok((
                BuybackAdditionalCost::LifePayment { amount },
                FIXED_LIFE_PAYMENT_CAPABILITY,
            ))
        }
        "random_discard" => {
            if !has_exact_keys(map, &["schema_version", "kind", "count"]) {
                return Err(LoweringError::native(format!(
                    "{label} random_discard requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} random_discard requires schema_version 1"
                )));
            }
            let count = exact_u16(&map["count"], &format!("{label}.count"))?;
            if count == 0 {
                return Err(LoweringError::native(format!(
                    "{label} random_discard.count must be >= 1"
                )));
            }
            Ok((
                BuybackAdditionalCost::RandomDiscard { count },
                BUYBACK_RANDOM_DISCARD_CAPABILITY,
            ))
        }
        "zone_change" => {
            if !has_exact_keys(
                map,
                &[
                    "schema_version",
                    "kind",
                    "operation",
                    "choice_field",
                    "count",
                    "predicate",
                ],
            ) {
                return Err(LoweringError::native(format!(
                    "{label} zone_change requires closed keys"
                )));
            }
            if exact_u32(&map["schema_version"], &format!("{label}.schema_version"))? != 1 {
                return Err(LoweringError::native(format!(
                    "{label} zone_change requires schema_version 1"
                )));
            }
            let operation = exact_str(&map["operation"], &format!("{label}.operation"))?;
            let choice_field = exact_str(&map["choice_field"], &format!("{label}.choice_field"))?;
            let count = exact_u16(&map["count"], &format!("{label}.count"))?;
            if count == 0 {
                return Err(LoweringError::native(format!(
                    "{label} zone_change.count must be >= 1"
                )));
            }
            let raw_pred = map["predicate"]
                .as_object()
                .ok_or_else(|| LoweringError::native(format!("{label}.predicate must be an object")))?;
            match (operation, choice_field) {
                ("sacrifice_one", "sacrifice_cards") => {
                    let zones = raw_pred
                        .get("zones")
                        .and_then(Value::as_array)
                        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("battlefield"));
                    let controller = raw_pred.get("controller").and_then(Value::as_str);
                    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                    if zones.is_none() || controller != Some("$actor") || known != Some(true) {
                        return Err(LoweringError::native(format!(
                            "{label} sacrifice requires controlled permanents on the battlefield"
                        )));
                    }
                    let mut cleaned = raw_pred.clone();
                    cleaned.remove("known_to_actor");
                    cleaned.remove("controller");
                    let predicate = lower_object_predicate(
                        &Value::Object(cleaned),
                        &[Zone::Battlefield],
                        ControllerRelation::Any,
                        false,
                        schema_version,
                        false,
                        false,
                    )?;
                    let term = SelectedCost {
                        operation: SelectedOperation::Sacrifice,
                        access: PayerAccess::ControlledBattlefield,
                        source_relation: SourceRelation::Eligible,
                        count,
                        predicate: Some(predicate),
                    };
                    term.validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    Ok((
                        BuybackAdditionalCost::Selected { term },
                        BUYBACK_SACRIFICE_CAPABILITY,
                    ))
                }
                ("discard_one", "discard_cards") => {
                    let zones = raw_pred
                        .get("zones")
                        .and_then(Value::as_array)
                        .filter(|arr| arr.len() == 1 && arr[0].as_str() == Some("hand"));
                    let owner = raw_pred.get("owner").and_then(Value::as_str);
                    let known = raw_pred.get("known_to_actor").and_then(Value::as_bool);
                    if zones.is_none() || owner != Some("$actor") || known != Some(true) {
                        return Err(LoweringError::native(format!(
                            "{label} discard requires cards in the payer's hand"
                        )));
                    }
                    let is_default = other_query_fields_are_default(
                        raw_pred,
                        &["zones", "owner", "known_to_actor"],
                    );
                    let predicate = if is_default {
                        None
                    } else {
                        let mut cleaned = raw_pred.clone();
                        cleaned.remove("owner");
                        cleaned.remove("known_to_actor");
                        Some(lower_object_predicate(
                            &Value::Object(cleaned),
                            &[Zone::Hand],
                            ControllerRelation::Any,
                            false,
                            schema_version,
                            false,
                            false,
                        )?)
                    };
                    let term = SelectedCost {
                        operation: SelectedOperation::Discard,
                        access: PayerAccess::OwnHand,
                        source_relation: SourceRelation::Another,
                        count,
                        predicate,
                    };
                    term.validate()
                        .map_err(|err| LoweringError::native(err.to_string()))?;
                    Ok((
                        BuybackAdditionalCost::Selected { term },
                        RETRACE_DISCARD_CAPABILITY,
                    ))
                }
                _ => Err(LoweringError::native(format!(
                    "{label} unsupported zone_change operation/choice_field ({operation:?}, {choice_field:?})"
                ))),
            }
        }
        other => Err(LoweringError::native(format!(
            "{label} unsupported kind {other:?}"
        ))),
    }
}

fn lower_buyback_nonmana_lifecycle(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    _raw: &Map<String, Value>,
    lifecycle: &Map<String, Value>,
) -> LoweringResult<Option<AbilityKind>> {
    let label = "Native Buyback";
    let expected_keys: &[&str] = &[
        "schema_version",
        "ability_id",
        "line_index",
        "oracle_line",
        "kind",
        "cost_text",
        "mana_cost",
        "counter_count",
        "exile_count",
        "additional_costs",
    ];
    if !has_exact_keys(lifecycle, expected_keys) {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires closed schema_version 5 lifecycle fields",
        ));
    }
    if !lifecycle["counter_count"].is_null() || !lifecycle["exile_count"].is_null() {
        return Err(LoweringError::native(
            "Native nonmana Buyback cannot carry counter_count or exile_count",
        ));
    }
    let cost_text = exact_str(&lifecycle["cost_text"], label)?;
    if cost_text.trim().is_empty() {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires non-empty cost_text",
        ));
    }
    let mana = checked_mana_vector(&lifecycle["mana_cost"], true, label)?;
    let raw_costs = lifecycle["additional_costs"].as_array().ok_or_else(|| {
        LoweringError::native("Native nonmana Buyback additional_costs must be an array")
    })?;
    if raw_costs.is_empty() {
        return Err(LoweringError::native(
            "Native nonmana Buyback requires at least one additional cost",
        ));
    }

    let mut additional_costs = Vec::with_capacity(raw_costs.len());
    let mut required_caps = vec![
        FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
        FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        BUYBACK_NONMANA_CAPABILITY,
    ];
    for entry in raw_costs {
        let (cost, cap) = lower_buyback_additional_cost(entry, ctx.schema_version)?;
        cost.validate().map_err(LoweringError::native)?;
        if !required_caps.contains(&cap) {
            required_caps.push(cap);
        }
        additional_costs.push(cost);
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
        label,
    )?;
    let (line, oracle_line) = validate_ab_line(lifecycle, label)?;
    verify_front_source_line(ctx, ability, line, oracle_line, label)?;

    wrap_permission(CastPermission::Buyback {
        mana,
        additional_costs,
    })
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

pub(super) fn lower_alt_object_cost(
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
    let (operation, access, source_relation, payer_key, expected_zone) = match (
        operation_str,
        choice_field,
    ) {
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
        ("return_one_to_owner_hand", "return_cards") => (
            SelectedOperation::ReturnToOwnerHand,
            PayerAccess::ControlledBattlefield,
            SourceRelation::Eligible,
            "controller",
            "battlefield",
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

fn validate_alternative_cast_condition(
    raw_cond: &Map<String, Value>,
    condition: &AlternativeCastCondition,
) -> LoweringResult<()> {
    let version = raw_cond.get("schema_version").unwrap_or(&Value::Null);
    match condition {
        AlternativeCastCondition::ControlledCommander => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(2)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "opponent_basic_land_type",
                    ],
                )
                || !raw_cond["basic_land_type"].is_null()
                || !raw_cond["opponent_basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "controlled_commander condition requires schema_version 2 with null land fields",
                ));
            }
        }
        AlternativeCastCondition::ControlsBasicLandType { .. } => {
            if !is_version_one(version)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
            {
                return Err(LoweringError::native(
                    "controls_basic_land_type condition requires schema_version 1 with non-empty basic_land_type",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::LandPair { .. } => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(2)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "opponent_basic_land_type",
                    ],
                )
            {
                return Err(LoweringError::native(
                    "land_pair condition requires schema_version 2 with non-empty basic_land_type and opponent_basic_land_type",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::MinimumBattlefieldCreatures { .. } => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(7)
                || !has_exact_keys(
                    raw_cond,
                    &[
                        "schema_version",
                        "kind",
                        "basic_land_type",
                        "minimum_creature_count",
                    ],
                )
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "minimum_battlefield_creatures condition requires schema_version 7 with null basic_land_type and positive minimum_creature_count",
                ));
            }
            condition.validate().map_err(LoweringError::native)?;
        }
        AlternativeCastCondition::AtLeastFourAttackingCreatures
        | AlternativeCastCondition::AtLeastThreeAttackingCreatures
        | AlternativeCastCondition::ExactlyOneAttackingCreature => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(5)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Attacking-creature trap condition requires schema_version 5 with null basic_land_type",
                ));
            }
        }
        AlternativeCastCondition::OpponentCastBlueSpell
        | AlternativeCastCondition::OpponentGainedLife
        | AlternativeCastCondition::OpponentDrewThree
        | AlternativeCastCondition::OpponentCastThreeSpells
        | AlternativeCastCondition::OpponentCreatureArrivals
        | AlternativeCastCondition::OpponentGraveyardArrivals
        | AlternativeCastCondition::OpponentLandArrivals => {
            if exact_u64(version, "Alternative cast cost condition schema_version").ok() != Some(4)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Opponent-history trap condition requires schema_version 4 with null basic_land_type",
                ));
            }
        }
        AlternativeCastCondition::DamagedByTwoCreatures => {
            if version.as_u64() != Some(6)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native("creature damage trap requires a closed V6 condition"));
            }
        }
        AlternativeCastCondition::ProwlRogue
        |
        AlternativeCastCondition::Always
        | AlternativeCastCondition::OpponentLostLife
        | AlternativeCastCondition::ControllerCastAnotherSpell
        | AlternativeCastCondition::NotYourTurn
        | AlternativeCastCondition::YourTurn
        | AlternativeCastCondition::Freerunning => {
            if !is_version_one(version)
                || !has_exact_keys(raw_cond, &["schema_version", "kind", "basic_land_type"])
                || !raw_cond["basic_land_type"].is_null()
            {
                return Err(LoweringError::native(
                    "Native alternative cast cost requires a closed v1 condition with null basic_land_type",
                ));
            }
        }
    }
    Ok(())
}

fn lower_alt_fixed_tap_cost(ability: &AbilityIR, raw_cost: &Value) -> LoweringResult<SelectedCost> {
    if !has_capability(ability, FIXED_TAP_ADDITIONAL_COST_CAPABILITY) {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap cost requires casting.additional_cost.fixed_tap capability",
        ));
    }
    let desc = raw_cost.as_object().ok_or_else(|| {
        LoweringError::native("Alternative cast fixed_tap cost descriptor must be an object")
    })?;
    let version = desc
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native("Alternative cast fixed_tap cost requires integer schema_version")
        })?;
    let expected_keys: &[&str] = match version {
        1 => &["schema_version", "kind", "count", "permanent_types"],
        4 => &[
            "schema_version",
            "kind",
            "count",
            "permanent_types",
            "keywords_all",
        ],
        _ => {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap schema_version {version} is not yet represented on CastPermission"
            )));
        }
    };
    if !has_exact_keys(desc, expected_keys)
        || exact_str(&desc["kind"], "alternative cast fixed_tap kind")? != "fixed_tap"
    {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap descriptor fields are malformed",
        ));
    }
    let count = exact_u16(&desc["count"], "alternative cast fixed_tap count")?;
    if count == 0 {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap cost requires a positive count",
        ));
    }
    let raw_types = desc["permanent_types"].as_array().ok_or_else(|| {
        LoweringError::native("Alternative cast fixed_tap permanent_types must be an array")
    })?;
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap permanent_types must be non-empty",
        ));
    }
    let mut seen_types = BTreeSet::new();
    let mut parsed_types = Vec::with_capacity(raw_types.len());
    for raw_type in raw_types {
        let name = exact_str(raw_type, "alternative cast fixed_tap permanent_types entry")?;
        if name.trim() != name || name.to_ascii_lowercase() != name || !seen_types.insert(name) {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap permanent type {name:?} must be unique canonical lowercase"
            )));
        }
        let card_type = card_type_from_name(name).ok_or_else(|| {
            LoweringError::native(format!(
                "Unsupported alternative cast fixed_tap permanent type {name:?}"
            ))
        })?;
        if !matches!(
            card_type,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        ) {
            return Err(LoweringError::native(format!(
                "Alternative cast fixed_tap permanent type {name:?} is not a permanent card type"
            )));
        }
        parsed_types.push(card_type);
    }

    let mut keywords_all = Vec::new();
    if version == 4 {
        if !has_capability(ability, WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY) {
            return Err(LoweringError::native(
                "Flying tap alternative cost lacks casting.alternative_cost.white_and_four_flying_taps capability",
            ));
        }
        if count != 4 || parsed_types.as_slice() != [CardType::Creature] {
            return Err(LoweringError::native(
                "Flying tap alternative cost requires four controlled creatures with flying",
            ));
        }
        let raw_keywords = desc["keywords_all"].as_array().ok_or_else(|| {
            LoweringError::native("Alternative cast fixed_tap keywords_all must be an array")
        })?;
        if raw_keywords.len() != 1 || raw_keywords[0].as_str() != Some("flying") {
            return Err(LoweringError::native(
                "Flying tap alternative cost requires keywords_all ['flying']",
            ));
        }
        let kw = keyword_from_name("flying").ok_or_else(|| {
            LoweringError::native("Unsupported alternative cast fixed_tap keyword \"flying\"")
        })?;
        debug_assert_eq!(kw, Keyword::Flying);
        keywords_all.push(kw);
    }

    let (types_all, types_any) = if parsed_types.len() == 1 {
        (parsed_types, Vec::new())
    } else {
        (Vec::new(), parsed_types)
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Any,
        types_all,
        types_any,
        keywords_all,
        ..ObjectPredicate::default()
    };
    let term = SelectedCost {
        operation: SelectedOperation::Tap,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Eligible,
        count,
        predicate: Some(predicate),
    };
    term.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(term)
}

mod fixed_alternate;

fn lower_alternative_with_object_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw_alt: &Map<String, Value>,
    raw_cond: &Map<String, Value>,
    kind_str: Option<&str>,
    condition: AlternativeCastCondition,
    additional_costs: &[Value],
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(bound) = fixed_alternate::lower(ctx, ability, raw_alt, raw_cond, &condition, additional_costs)? {
        return Ok(Some(bound));
    }
    let alt_sv = raw_alt.get("schema_version").and_then(Value::as_u64);
    let cost_kind = additional_costs
        .first()
        .and_then(|item| item.get("kind"))
        .and_then(Value::as_str);
    let cost_sv = additional_costs
        .first()
        .and_then(|item| item.get("schema_version"))
        .and_then(Value::as_u64);
    let version_ok = matches!(
        (alt_sv, cost_kind, cost_sv),
        (Some(1), Some("zone_change"), Some(1))
            | (Some(4), Some("fixed_tap"), Some(4))
            | (Some(5), Some("fixed_tap"), Some(1))
    );
    if !version_ok
        || kind_str != Some("plain")
        || additional_costs.len() != 1
        || ctx.schema_version < 6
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
    ) {
        return Err(LoweringError::native(
            "Native alternative cast cost requires a closed v1 descriptor",
        ));
    }
    validate_alternative_cast_condition(raw_cond, &condition)?;
    if !matches!(
        condition,
        AlternativeCastCondition::Always
            | AlternativeCastCondition::NotYourTurn
            | AlternativeCastCondition::YourTurn
            | AlternativeCastCondition::ControlledCommander
            | AlternativeCastCondition::ControlsBasicLandType { .. }
            | AlternativeCastCondition::LandPair { .. }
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
    if alt_sv == Some(4)
        && (condition != AlternativeCastCondition::Always
            || mana
                != ManaCost {
                    generic: 0,
                    colored: [1, 0, 0, 0, 0, 0],
                })
    {
        return Err(LoweringError::native(
            "Flying tap alternative cost v4 requires always condition and {W} mana cost",
        ));
    }
    if alt_sv == Some(5)
        && (!raw_alt["cost_text"].is_null()
            || !matches!(
                condition,
                AlternativeCastCondition::ControlsBasicLandType { .. }
            ))
    {
        return Err(LoweringError::native(
            "Alternative cast fixed_tap v5 requires null cost_text and controls_basic_land_type condition",
        ));
    }
    let object_cost = match cost_kind {
        Some("zone_change") => lower_alt_object_cost(ctx, &additional_costs[0])?,
        Some("fixed_tap") => lower_alt_fixed_tap_cost(ability, &additional_costs[0])?,
        _ => {
            return Err(LoweringError::native(
                "Alternative cast cost with additional_costs is not yet represented on CastPermission",
            ));
        }
    };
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
        Some("controlled_commander") => AlternativeCastCondition::ControlledCommander,
        Some("controls_basic_land_type") => {
            let subtype = raw_cond
                .get("basic_land_type")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| {
                    LoweringError::native(
                        "controls_basic_land_type condition requires a non-empty basic_land_type string",
                    )
                })?
                .to_string();
            AlternativeCastCondition::ControlsBasicLandType { subtype }
        }
        Some("land_pair") => {
            let basic_land_type = raw_cond
                .get("basic_land_type")
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty() && s.trim() == *s)
                .ok_or_else(|| {
                    LoweringError::native(
                        "land_pair condition requires a non-empty trimmed basic_land_type string",
                    )
                })?
                .to_string();
            let opponent_basic_land_type = raw_cond
                .get("opponent_basic_land_type")
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty() && s.trim() == *s)
                .ok_or_else(|| {
                    LoweringError::native(
                        "land_pair condition requires a non-empty trimmed opponent_basic_land_type string",
                    )
                })?
                .to_string();
            AlternativeCastCondition::LandPair {
                basic_land_type,
                opponent_basic_land_type,
            }
        }
        Some("freerunning") => AlternativeCastCondition::Freerunning,
        Some("minimum_battlefield_creatures") => {
            let raw_count = raw_cond
                .get("minimum_creature_count")
                .unwrap_or(&Value::Null);
            let count = exact_u64(
                raw_count,
                "minimum_battlefield_creatures minimum_creature_count",
            )?;
            let minimum_creature_count = u32::try_from(count).map_err(|_| {
                LoweringError::native(
                    "minimum_battlefield_creatures minimum_creature_count exceeds u32",
                )
            })?;
            if minimum_creature_count == 0 {
                return Err(LoweringError::native(
                    "minimum_battlefield_creatures minimum_creature_count must be positive",
                ));
            }
            AlternativeCastCondition::MinimumBattlefieldCreatures {
                minimum_creature_count,
            }
        }
        Some("at_least_four_attacking_creatures") => {
            AlternativeCastCondition::AtLeastFourAttackingCreatures
        }
        Some("at_least_three_attacking_creatures") => {
            AlternativeCastCondition::AtLeastThreeAttackingCreatures
        }
        Some("exactly_one_attacking_creature") => {
            AlternativeCastCondition::ExactlyOneAttackingCreature
        }
        Some("opponent_gained_life") => AlternativeCastCondition::OpponentGainedLife,
        Some("opponent_drew_three") => AlternativeCastCondition::OpponentDrewThree,
        Some("opponent_cast_three_spells") => AlternativeCastCondition::OpponentCastThreeSpells,
        Some("opponent_blue_cast") => AlternativeCastCondition::OpponentCastBlueSpell,
        Some("opponent_creature_arrivals") => AlternativeCastCondition::OpponentCreatureArrivals,
        Some("opponent_graveyard_arrivals") => AlternativeCastCondition::OpponentGraveyardArrivals,
        Some("damaged_by_two_creatures") => AlternativeCastCondition::DamagedByTwoCreatures,
        Some("prowl") => AlternativeCastCondition::ProwlRogue,
        Some("opponent_land_arrivals") => AlternativeCastCondition::OpponentLandArrivals,
        other => {
            return Err(LoweringError::native(format!(
                "Alternative cast cost condition {other:?} is outside AlternativeCastCondition"
            )));
        }
    };
    if !matches!(
        kind_str,
        Some("spectacle" | "plain" | "surge" | "freerunning" | "prowl")
    ) {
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
    if matches!(raw_alt.get("cost_text"), None | Some(Value::Null)) {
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
    {
        return Err(LoweringError::native(
            "Native alternative cast cost requires fixed ordinary mana only",
        ));
    }
    validate_alternative_cast_condition(raw_cond, &condition)?;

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
    if kind_name == "freerunning" && condition != AlternativeCastCondition::Freerunning {
        return Err(LoweringError::native(
            "Freerunning alternative cost requires freerunning condition",
        ));
    }
    if kind_name == "plain"
        && !matches!(
            condition,
            AlternativeCastCondition::Always
                | AlternativeCastCondition::NotYourTurn
                | AlternativeCastCondition::YourTurn
                | AlternativeCastCondition::ControlledCommander
                | AlternativeCastCondition::ControlsBasicLandType { .. }
                | AlternativeCastCondition::LandPair { .. }
                | AlternativeCastCondition::MinimumBattlefieldCreatures { .. }
                | AlternativeCastCondition::AtLeastFourAttackingCreatures
                | AlternativeCastCondition::AtLeastThreeAttackingCreatures
                | AlternativeCastCondition::ExactlyOneAttackingCreature
                | AlternativeCastCondition::OpponentGainedLife
                | AlternativeCastCondition::OpponentDrewThree
                | AlternativeCastCondition::OpponentCastThreeSpells
                | AlternativeCastCondition::OpponentCastBlueSpell
                | AlternativeCastCondition::OpponentCreatureArrivals
                | AlternativeCastCondition::OpponentGraveyardArrivals
                | AlternativeCastCondition::DamagedByTwoCreatures
                | AlternativeCastCondition::OpponentLandArrivals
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
    match &condition {
        AlternativeCastCondition::ProwlRogue => {
            let line = format!("Prowl {cost_text} (You may cast this for its prowl cost if you dealt combat damage to a player this turn with a Rogue.)");
            if kind_name != "prowl" || oracle_line != line
                || !ctx.face.is_some_and(|face| face.type_line.split_whitespace().any(|s| s == "Rogue"))
            {
                return Err(LoweringError::native("Prowl requires an exact Rogue spell and cost"));
            }
        }
        AlternativeCastCondition::DamagedByTwoCreatures
        | AlternativeCastCondition::OpponentGraveyardArrivals
        | AlternativeCastCondition::OpponentCastBlueSpell => {
            let prefix = match condition {
                AlternativeCastCondition::DamagedByTwoCreatures =>
                    "If you've been dealt damage by two or more creatures this turn",
                AlternativeCastCondition::OpponentGraveyardArrivals =>
                    "If an opponent had three or more cards put into their graveyard from anywhere this turn",
                _ => "If an opponent cast a blue spell this turn",
            };
            if !has_capability(ability, "condition.history.fixed_public_query")
                || oracle_line != format!("{prefix}, you may pay {cost_text} rather than pay this spell's mana cost.")
            {
                return Err(LoweringError::native("alternative history price differs from printed condition"));
            }
        }
        _ if kind_name == "prowl" => return Err(LoweringError::native("Prowl condition mismatch")),
        _ => {}
    }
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

pub(super) fn overload_body_fingerprint(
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

/// Verify the shared Cleave price envelope and both actual authored spell bodies.
pub(crate) fn cleave_price(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    let Some(raw) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Ok(None);
    };
    if ctx.schema_version < 6 || !raw.contains_key("cleave") {
        return Ok(None);
    }
    let face = ctx.face.ok_or_else(|| {
        LoweringError::native("Cleave needs its exact fixed single-face price envelope")
    })?;
    if !has_exact_keys(raw, &["cleave"])
        || face.face_id != "front"
        || ctx.record.layout != "normal"
        || !ctx.record.faces.is_empty()
    {
        return Err(LoweringError::native(
            "Cleave needs its exact fixed single-face price envelope",
        ));
    }
    let proof = raw["cleave"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Cleave declaration fields are closed"))?;
    if !has_exact_keys(
        proof,
        &[
            "schema_version",
            "instance_id",
            "requirements",
            "normal_fingerprint",
            "cleaved_fingerprint",
        ],
    ) || !is_version_one(&proof["schema_version"])
    {
        return Err(LoweringError::native(
            "Cleave declaration fields are closed",
        ));
    }
    let instance_id = exact_str(&proof["instance_id"], "Cleave instance_id")?;
    let normal_fp = exact_str(&proof["normal_fingerprint"], "Cleave normal_fingerprint")?;
    let cleaved_fp = exact_str(&proof["cleaved_fingerprint"], "Cleave cleaved_fingerprint")?;
    if !is_valid_instance_id(instance_id)
        || !is_lower_hex_64(normal_fp)
        || !is_lower_hex_64(cleaved_fp)
        || normal_fp == cleaved_fp
    {
        return Err(LoweringError::native(
            "A paid text variant requires a fixed price and two distinct correlated spell bodies",
        ));
    }
    let mana = checked_mana_vector(&proof["requirements"], true, "Cleave")?;

    let normal_id = format!("spell:{}", face.face_id);
    let alternate_id = format!("{normal_id}:cleave");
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
            "Cleave lost its exact normal or alternate spell source slot",
        ));
    };
    if ability.ability_id != normal_id && ability.ability_id != alternate_id {
        return Err(LoweringError::native(
            "Cleave lost its exact normal or alternate spell source slot",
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
            || !candidate.has_capability(CLEAVE_CAPABILITY)
        {
            return Err(LoweringError::native(
                "Cleave source slots have different authored price or scope",
            ));
        }
    }

    let is_non_modal = |cand: &AbilityIR| {
        cand.target_schema
            .as_ref()
            .and_then(Value::as_object)
            .is_none_or(|obj| !obj.contains_key("modes"))
    };
    if !is_non_modal(normal)
        || !is_non_modal(alternate)
        || normal.target_schema.is_some() != alternate.target_schema.is_some()
        || overload_body_fingerprint(&normal.effects, normal.target_schema.as_ref())? != normal_fp
        || overload_body_fingerprint(&alternate.effects, alternate.target_schema.as_ref())?
            != cleaved_fp
    {
        return Err(LoweringError::native(
            "Cleave requires two correlated non-modal native bodies with matching targetedness",
        ));
    }
    Ok(Some(mana))
}

/// Return the verified Cleave alternate mana cost for a `:cleave` spell slot.
pub fn cleave_mana(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<ManaCost>> {
    if !ability.ability_id.ends_with(":cleave") {
        return Ok(None);
    }
    cleave_price(ctx, ability)
}

// ---------------------------------------------------------------------------
// W6M4Spec-CastCost strict typed parsers for v6 CastPermission variants
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq)]
struct ParsedDisturbSpec {
    front_face: String,
    back_face: String,
    instance_id: String,
    mana: ManaCost,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ParsedImpendingSpec {
    mana: ManaCost,
    time_counters: u16,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct ParsedEvokeHandExileSpec {
    #[cfg_attr(not(test), allow(dead_code))]
    ability_id: String,
    color: ManaColor,
    #[cfg_attr(not(test), allow(dead_code))]
    line_index: u64,
    #[cfg_attr(not(test), allow(dead_code))]
    source_line_hash: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct ParsedSourceOnceOwnTurnSpec {
    origins: Vec<SourceCastOrigin>,
    predicates_any: Vec<ObjectPredicate>,
    without_mana_cost: bool,
}

fn parse_disturb_spec(ability: &AbilityIR) -> LoweringResult<ParsedDisturbSpec> {
    let checked = closed_carrier(
        ability,
        &[DISTURB_HANDLER_ID],
        Some("cast.cost"),
        Some("all"),
        &[DISTURB_CAPABILITY_ID],
    )?
    .ok_or_else(|| LoweringError::native("Native Disturb requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "disturb",
            "event",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        DISTURB_HANDLER_ID,
        "cast.cost",
        "Native Disturb",
    )?;
    let disturb = checked["disturb"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Disturb payload must be an object"))?;
    if !has_exact_keys(
        disturb,
        &[
            "back_face",
            "front_face",
            "instance_id",
            "requirements",
            "schema_version",
        ],
    ) || !is_version_one(&disturb["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Disturb requires a closed v1 disturb payload",
        ));
    }
    let front_face = exact_str(&disturb["front_face"], "Native Disturb front_face")?;
    let back_face = exact_str(&disturb["back_face"], "Native Disturb back_face")?;
    if front_face.is_empty()
        || front_face.trim() != front_face
        || back_face.is_empty()
        || back_face.trim() != back_face
        || front_face == back_face
    {
        return Err(LoweringError::native(
            "Native Disturb requires distinct non-empty trimmed front_face and back_face names",
        ));
    }
    let instance_id = exact_str(&disturb["instance_id"], "Native Disturb instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "Native Disturb instance_id is invalid",
        ));
    }
    let mana = checked_mana_vector(&disturb["requirements"], true, "Native Disturb")?;
    Ok(ParsedDisturbSpec {
        front_face: front_face.to_string(),
        back_face: back_face.to_string(),
        instance_id: instance_id.to_string(),
        mana,
    })
}

fn parse_impending_spec(ability: &AbilityIR) -> LoweringResult<ParsedImpendingSpec> {
    let checked = closed_carrier(
        ability,
        &[IMPENDING_HANDLER_ID],
        Some("cast.cost"),
        Some("stack"),
        &[IMPENDING_CAPABILITY_ID],
    )?
    .ok_or_else(|| LoweringError::native("Native Impending requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "handler_id",
            "impending",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        IMPENDING_HANDLER_ID,
        "cast.cost",
        "Native Impending",
    )?;
    let impending = checked["impending"]
        .as_object()
        .ok_or_else(|| LoweringError::native("Native Impending payload must be an object"))?;
    if !has_exact_keys(impending, &["mana_cost", "schema_version", "time_counters"])
        || !is_version_one(&impending["schema_version"])
    {
        return Err(LoweringError::native(
            "Native Impending requires a closed v1 impending payload",
        ));
    }
    let mana_cost = exact_str(&impending["mana_cost"], "Native Impending mana_cost")?;
    if mana_cost.is_empty() || mana_cost.trim() != mana_cost {
        return Err(LoweringError::native(
            "Native Impending mana_cost must be a non-empty trimmed string",
        ));
    }
    let (mana, complex) = parse_printed_mana_cost(Some(mana_cost))?;
    if !complex.is_empty() {
        return Err(LoweringError::native(
            "Native Impending requires a fixed non-hybrid mana_cost",
        ));
    }
    let time_counters = exact_u16(&impending["time_counters"], "Native Impending time_counters")?;
    if time_counters == 0 {
        return Err(LoweringError::native(
            "Native Impending time_counters must be positive",
        ));
    }
    Ok(ParsedImpendingSpec {
        mana,
        time_counters,
    })
}

fn verify_evoke_hand_exile_source(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, spec: &ParsedEvokeHandExileSpec,
) -> LoweringResult<()> {
    let wrong_source = || LoweringError::native(
        "Native hand-exile Evoke price does not match its verified printed source line",
    );
    let line = spec.line_index.checked_add(1).ok_or_else(wrong_source)?;
    let index = usize::try_from(spec.line_index).map_err(|_| wrong_source())?;
    let printed = ctx.face.and_then(|face| face.oracle_text.lines().nth(index))
        .ok_or_else(wrong_source)?;
    verify_evoke_source_line(ctx, ability, line, printed)?;
    let mut hash = String::with_capacity(64);
    for byte in digest(&SHA256, printed.as_bytes()).as_ref() {
        use std::fmt::Write;
        write!(&mut hash, "{byte:02x}").expect("writing to String is infallible");
    }
    let material = without_parenthetical_reminder(printed);
    let (keyword, price) = material.split_once(['—', '–', '-']).ok_or_else(wrong_source)?;
    let color = match spec.color {
        ManaColor::White => "white",
        ManaColor::Blue => "blue",
        ManaColor::Black => "black",
        ManaColor::Red => "red",
        ManaColor::Green => "green",
        ManaColor::Colorless => return Err(wrong_source()),
    };
    let price = price.split_whitespace().collect::<Vec<_>>().join(" ");
    if hash != spec.source_line_hash || !keyword.trim().eq_ignore_ascii_case("evoke")
        || !price.trim_end_matches('.').eq_ignore_ascii_case(&format!("Exile a {color} card from your hand"))
    {
        return Err(wrong_source());
    }
    Ok(())
}

fn parse_evoke_hand_exile_spec(ability: &AbilityIR) -> LoweringResult<ParsedEvokeHandExileSpec> {
    let checked = closed_carrier(
        ability,
        &[EVOKE_HAND_EXILE_HANDLER_ID],
        Some("cast.cost"),
        Some("stack"),
        &[
            ESCAPE_EXILE_CAPABILITY,
            EVOKE_HAND_EXILE_CAPABILITY_ID,
            EVOKE_CAPABILITY_ID,
        ],
    )?
    .ok_or_else(|| LoweringError::native("Native hand-exile Evoke requires a closed carrier"))?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "evoke",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        EVOKE_HAND_EXILE_HANDLER_ID,
        "cast.cost",
        "Native hand-exile Evoke",
    )?;
    let evoke = checked["evoke"].as_object().ok_or_else(|| {
        LoweringError::native("Native hand-exile Evoke payload must be an object")
    })?;
    if !has_exact_keys(
        evoke,
        &[
            "ability_id",
            "color",
            "line_index",
            "schema_version",
            "source_line_hash",
        ],
    ) || !is_version_one(&evoke["schema_version"])
    {
        return Err(LoweringError::native(
            "Native hand-exile Evoke requires a closed v1 evoke payload",
        ));
    }
    let line_index = exact_u64(&evoke["line_index"], "Native hand-exile Evoke line_index")?;
    let line = line_index
        .checked_add(1)
        .ok_or_else(|| LoweringError::native("Native hand-exile Evoke line_index overflow"))?;
    let ability_id = exact_str(&evoke["ability_id"], "Native hand-exile Evoke ability_id")?;
    if ability_id != format!("ab{line}") {
        return Err(LoweringError::native(
            "Native hand-exile Evoke ability_id does not match line_index",
        ));
    }
    let color = match exact_str(&evoke["color"], "Native hand-exile Evoke color")? {
        "W" => ManaColor::White,
        "U" => ManaColor::Blue,
        "B" => ManaColor::Black,
        "R" => ManaColor::Red,
        "G" => ManaColor::Green,
        other => {
            return Err(LoweringError::native(format!(
                "Native hand-exile Evoke color {other:?} is outside W/U/B/R/G"
            )));
        }
    };
    let source_line_hash = exact_str(
        &evoke["source_line_hash"],
        "Native hand-exile Evoke source_line_hash",
    )?;
    if source_line_hash.len() != 64
        || !source_line_hash
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return Err(LoweringError::native(
            "Native hand-exile Evoke source_line_hash must be a 64-char lowercase sha256 hex digest",
        ));
    }
    Ok(ParsedEvokeHandExileSpec {
        ability_id: ability_id.to_string(),
        color,
        line_index,
        source_line_hash: source_line_hash.to_string(),
    })
}

fn parse_source_once_own_turn_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ParsedSourceOnceOwnTurnSpec> {
    let checked = closed_carrier(
        ability,
        &[SOURCE_ONCE_OWN_TURN_HANDLER_ID],
        Some("cast.cost"),
        Some("battlefield"),
        &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
    )?
    .ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant requires a closed carrier")
    })?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "grant",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        SOURCE_ONCE_OWN_TURN_HANDLER_ID,
        "cast.cost",
        "Native once-own-turn cast grant",
    )?;
    let grant = checked["grant"].as_object().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant payload must be an object")
    })?;
    if !has_exact_keys(
        grant,
        &[
            "origins",
            "predicates_any",
            "schema_version",
            "without_mana_cost",
        ],
    ) || !is_version_one(&grant["schema_version"])
    {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant requires a closed v1 grant payload",
        ));
    }
    let raw_origins = grant["origins"].as_array().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant origins must be an array")
    })?;
    if raw_origins.is_empty() {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant origins must be non-empty",
        ));
    }
    let mut origins = Vec::with_capacity(raw_origins.len());
    for raw_origin in raw_origins {
        let origin = match exact_str(raw_origin, "Native once-own-turn cast grant origin")? {
            "hand" => SourceCastOrigin::Hand,
            "library_top" => SourceCastOrigin::LibraryTop,
            "graveyard" => SourceCastOrigin::Graveyard,
            other => {
                return Err(LoweringError::native(format!(
                    "Native once-own-turn cast grant origin {other:?} is outside hand/library_top/graveyard"
                )));
            }
        };
        if origins.contains(&origin) {
            return Err(LoweringError::native(
                "Native once-own-turn cast grant origins must be unique",
            ));
        }
        origins.push(origin);
    }
    let raw_predicates = grant["predicates_any"].as_array().ok_or_else(|| {
        LoweringError::native("Native once-own-turn cast grant predicates_any must be an array")
    })?;
    if raw_predicates.is_empty() {
        return Err(LoweringError::native(
            "Native once-own-turn cast grant predicates_any must be non-empty",
        ));
    }
    let predicate_zones: Vec<Zone> = origins
        .iter()
        .map(|origin| match origin {
            SourceCastOrigin::Hand => Zone::Hand,
            SourceCastOrigin::LibraryTop => Zone::Library,
            SourceCastOrigin::Graveyard => Zone::Graveyard,
        })
        .collect();
    let mut predicates_any = Vec::with_capacity(raw_predicates.len());
    for raw_predicate in raw_predicates {
        predicates_any.push(lower_object_predicate(
            raw_predicate,
            &predicate_zones,
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            true,
            false,
        )?);
    }
    let without_mana_cost = exact_bool(
        &grant["without_mana_cost"],
        "Native once-own-turn cast grant without_mana_cost",
    )?;
    Ok(ParsedSourceOnceOwnTurnSpec {
        origins,
        predicates_any,
        without_mana_cost,
    })
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct ParsedBattlefieldAltCostGrantSpec {
    mana: ManaCost,
    origin: BattlefieldGrantOrigin,
    predicate: ObjectPredicate,
    without_mana_cost: bool,
    turn_limited_scope: Option<BattlefieldGrantTurnLimitedScope>,
}

fn parse_fixed_battlefield_grant_spec(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ParsedBattlefieldAltCostGrantSpec> {
    let checked = closed_carrier(
        ability,
        &[FIXED_BATTLEFIELD_GRANT_HANDLER_ID],
        Some("cast.cost"),
        Some("battlefield"),
        &[],
    )?
    .ok_or_else(|| {
        LoweringError::native(
            "Native battlefield alternative-cost grant requires a closed carrier",
        )
    })?;
    validate_complete_card_carrier(
        checked,
        &[
            "event",
            "grant",
            "handler_id",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            "schema_version",
        ],
        FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
        "cast.cost",
        "Native battlefield alternative-cost grant",
    )?;
    let grant = checked["grant"].as_object().ok_or_else(|| {
        LoweringError::native(
            "Native battlefield alternative-cost grant payload must be an object",
        )
    })?;
    let grant_schema = exact_u64(
        &grant["schema_version"],
        "Native battlefield alternative-cost grant schema_version",
    )?;
    let turn_limited_scope = match grant_schema {
        1 => {
            if !has_exact_keys(
                grant,
                &[
                    "mana",
                    "origin",
                    "predicate",
                    "schema_version",
                    "without_mana_cost",
                ],
            ) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v1 requires a closed grant payload",
                ));
            }
            if !has_capability(ability, FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v1 lacks fixed_battlefield_grant capability",
                ));
            }
            None
        }
        2 => {
            if !has_exact_keys(
                grant,
                &[
                    "mana",
                    "origin",
                    "predicate",
                    "schema_version",
                    "turn_limited_scope",
                    "without_mana_cost",
                ],
            ) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v2 requires a closed grant payload",
                ));
            }
            if !has_capability(ability, TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID) {
                return Err(LoweringError::native(
                    "Native battlefield alternative-cost grant v2 lacks turn_limited_battlefield_grant capability",
                ));
            }
            let scope = match exact_str(
                &grant["turn_limited_scope"],
                "Native battlefield alternative-cost grant turn_limited_scope",
            )? {
                "own_turn_hand_life" => BattlefieldGrantTurnLimitedScope::OwnTurnHandLife,
                "own_turn_enchantment_life" => {
                    BattlefieldGrantTurnLimitedScope::OwnTurnEnchantmentLife
                }
                "exiled_creature" => BattlefieldGrantTurnLimitedScope::ExiledCreature,
                "exiled_spell" => BattlefieldGrantTurnLimitedScope::ExiledSpell,
                "nonowned_mana_value_three" => {
                    BattlefieldGrantTurnLimitedScope::NonownedManaValueThree
                }
                "time_counter_limit" => BattlefieldGrantTurnLimitedScope::TimeCounterLimit,
                "colorless_from_hand" => BattlefieldGrantTurnLimitedScope::ColorlessFromHand,
                other => {
                    return Err(LoweringError::native(format!(
                        "Native battlefield alternative-cost grant turn_limited_scope {other:?} is outside the closed family"
                    )));
                }
            };
            Some(scope)
        }
        other => {
            return Err(LoweringError::native(format!(
                "Native battlefield alternative-cost grant schema_version {other} is outside 1/2"
            )));
        }
    };
    let origin = match exact_str(
        &grant["origin"],
        "Native battlefield alternative-cost grant origin",
    )? {
        "any" => BattlefieldGrantOrigin::Any,
        "hand" => BattlefieldGrantOrigin::Hand,
        "exile" => BattlefieldGrantOrigin::Exile,
        other => {
            return Err(LoweringError::native(format!(
                "Native battlefield alternative-cost grant origin {other:?} is outside any/hand/exile"
            )));
        }
    };
    let mana = checked_mana_vector(
        &grant["mana"],
        true,
        "Native battlefield alternative-cost grant",
    )?;
    let without_mana_cost = exact_bool(
        &grant["without_mana_cost"],
        "Native battlefield alternative-cost grant without_mana_cost",
    )?;
    if without_mana_cost && mana != ZERO_MANA {
        return Err(LoweringError::native(
            "Native battlefield alternative-cost grant cannot combine without_mana_cost with nonzero mana",
        ));
    }
    let predicate_zones: &[Zone] = match origin {
        BattlefieldGrantOrigin::Hand => &[Zone::Hand],
        BattlefieldGrantOrigin::Exile => &[Zone::Exile],
        BattlefieldGrantOrigin::Any => &[
            Zone::Hand,
            Zone::Library,
            Zone::Graveyard,
            Zone::Exile,
            Zone::Command,
        ],
    };
    let predicate = lower_object_predicate(
        &grant["predicate"],
        predicate_zones,
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        true,
        false,
    )?;
    Ok(ParsedBattlefieldAltCostGrantSpec {
        mana,
        origin,
        predicate,
        without_mana_cost,
        turn_limited_scope,
    })
}

// ---------------------------------------------------------------------------
// Cohesive unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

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
    fn conditional_public_casts_preserve_all_thresholds_and_reject_adjacent_carriers() {
        let controller_count = |zone: &str, minimum, extra: Value| {
            let mut query = json!({
                "zones": [zone], "types_all": [], "types_any": [], "excluded_types": [],
                "subtypes_all": [], "supertypes_all": [], "colors_all": [], "colors_any": [],
                "keywords_all": [], "token": null, "tapped": null, "owner": null,
                "controller": null, "exclude_ref": null, "known_to_actor": null,
                "include_phased_out": false
            });
            query.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
            let mut quantity = json!({
                "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
                "query": query, "schema_version": 1, "scope": "controller_zone"
            });
            if zone == "graveyard" {
                quantity["schema_version"] = json!(2);
                quantity["reduction"] = json!("object_count");
                quantity["mana_colors"] = json!([]);
                quantity["multiplier"] = json!(1);
                quantity["offset"] = json!(0);
            }
            json!({"amount": minimum, "counter_name": null, "kind": "query_count_at_least",
                "predicate": null, "quantity": quantity, "schema_version": 2})
        };
        let life = json!({"amount": 1, "counter_name": null, "fact": "controller_life_gained_this_turn",
            "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null,
            "quantity": null, "schema_version": 4});
        let death = json!({
            "amount": 1, "counter_name": null, "kind": "history_count_at_least", "schema_version": 8,
            "history_query": {
                "creature_subtype": null, "event": "permanent_died", "excluded_name": "Test Card",
                "excluded_subtype": null, "excluded_types": [], "reduction": "count",
                "relation": "any_player", "schema_version": 5, "token": null,
                "types_all": ["creature"], "types_any": []
            }
        });
        for (flash, line, condition) in [
            (true, "As long as you control a green or blue permanent, you may cast this spell as though it had flash.",
                controller_count("battlefield", 1, json!({"colors_any":["G","U"]}))),
            (true, "You may cast this spell as though it had flash if you control a Faerie.",
                controller_count("battlefield", 1, json!({"subtypes_all":["faerie"]}))),
            (true, "If there are two or more instant and/or sorcery cards in your graveyard, you may cast this spell as though it had flash.",
                controller_count("graveyard", 2, json!({"types_any":["instant","sorcery"], "token":false}))),
            (true, "If there are three or more Lesson cards in your graveyard, you may cast this spell as though it had flash.",
                controller_count("graveyard", 3, json!({"subtypes_all":["lesson"], "token":false}))),
            (false, "You may cast this card from your graveyard as long as you control a black or green permanent.",
                controller_count("battlefield", 1, json!({"colors_any":["B","G"]}))),
            (false, "You may cast this card from your graveyard as long as you control three or more tapped Pirates and/or Vehicles.",
                controller_count("battlefield", 3, json!({"subtypes_any":["pirate","vehicle"],
                    "excluded_subtypes":[], "colorless":null, "state_predicate":{
                        "entered_this_turn":false, "tapped":true, "counter_name":null, "minimum_counter_count":null
                    }}))),
            (false, "You may cast this card from your graveyard if you gained life this turn.", life),
            (false, "You may cast this card from your graveyard if a creature not named Test Card died this turn.", death),
        ] {
            let record = base_record("oid", line);
            let program = base_program("oid", line, vec![]);
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut caps = vec!["continuous.characteristics.fixed_public_state"];
            let (event, zone, template, handler) = if flash {
                caps.extend([CONDITIONAL_FLASH_CAPABILITY, "timing.cast.printed_flash"]);
                ("cast.permission", "playable", "conditional-self-flash-v1", json!({
                    "handler_id": CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
                    "event": "cast.permission", "schema_version": 1, "source_condition": condition
                }))
            } else {
                caps.push("casting.zone.self_graveyard.controlled_subtype");
                if condition.get("history_query").is_some() {
                    caps.extend(["condition.history.fixed_public_query", "condition.history.qualified_death_exclusion",
                        "zone.turn_history.permanent_death"]);
                }
                (SELF_PUBLIC_ZONE_CAST_EVENT, "graveyard", "self-graveyard-cast-public-state-v1", json!({
                    "handler_id": SELF_ZONE_PUBLIC_STATE_HANDLER_ID, "source_zone":"graveyard",
                    "event": SELF_PUBLIC_ZONE_CAST_EVENT, "schema_version": 2, "source_condition": condition
                }))
            };
            let mut ab = static_ability("static:front:n1",event,zone,Some(template),1,0,line.chars().count() as u64,&caps,handler);
            let Some(AbilityKind::CastPermission { permission }) = lower_cast_permission(&ctx, &ab).unwrap() else {
                panic!("no permission for {line}");
            };
            assert_eq!(matches!(permission, CastPermission::FlashIf { .. }), flash);
            assert_eq!(permission.is_graveyard_permission(), !flash);
            assert!(!permission.grants_flash_timing());
            assert!(permission.requires_v6());
            let encoded = serde_json::to_vec(&permission).unwrap();
            assert_eq!(serde_json::from_slice::<CastPermission>(&encoded).unwrap(), permission);
            assert_eq!(lower_cast_permission(&LoweringContext::new(&record,&program,5), &ab).unwrap(), None);
            let mut drift = ab.clone();
            drift.handlers[0]["source_condition"]["extra"] = json!(true);
            assert!(lower_cast_permission(&ctx, &drift).is_err());
            let mut drift = ab.clone();
            drift.handlers[0]["source_condition"]["amount"] = json!(0);
            assert!(lower_cast_permission(&ctx, &drift).is_err());
            let mut drift = ab.clone();
            drift.active_zone = "battlefield".into();
            assert!(lower_cast_permission(&ctx, &drift).is_err());
            ab.capability_dependencies.pop();
            assert!(lower_cast_permission(&ctx, &ab).is_err());
        }
    }

    #[test]
    fn controlled_subtype_graveyard_cast_binds_source_and_subtype() {
        let printed = "You may cast this card from your graveyard as long as you control a Zombie.";
        let record = base_record("00000000-0000-0000-0000-000000000001", printed);
        let program = base_program(&record.oracle_id, printed, vec![]);
        let mut ability = static_ability(
            "static:front:n1", SELF_PUBLIC_ZONE_CAST_EVENT, "graveyard",
            Some("self-graveyard-cast-controlled-subtype-v1"), 1, 0,
            printed.chars().count() as u64, &["casting.zone.self_graveyard.controlled_subtype"],
            json!({
                "handler_id": SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID,
                "schema_version":1, "event":SELF_PUBLIC_ZONE_CAST_EVENT,
                "source_zone":"graveyard", "controlled_subtypes_any":["zombie"]
            }),
        );
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(matches!(lower_cast_permission(&ctx, &ability).unwrap(), Some(
            AbilityKind::CastPermission { permission: CastPermission::GraveyardIf { .. } }
        )));
        for variant in [json!(["skeleton"]), json!(["zombie", "skeleton"]), json!([" Zombie "])] {
            ability.handlers[0]["controlled_subtypes_any"] = variant;
            assert!(lower_cast_permission(&ctx, &ability).is_err());
        }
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
    fn lowers_flash_envelope_families_and_rejects_drift() {
        let text = "You may cast this spell as though it had flash.";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);

        let classic = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[CLASSIC_FLASH_CLEANUP_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": CLASSIC_FLASH_CLEANUP_HANDLER_ID,
                "permission": {
                    "schema_version": 1,
                    "scope": "this_face",
                    "timing": "instant"
                },
                "schema_version": 1
            }),
        );
        assert_eq!(lower_cast_permission(&ctx_v5, &classic).unwrap(), None);
        assert_eq!(
            lower_cast_permission(&ctx_v6, &classic).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::ClassicFlashCleanup
            })
        );

        let surcharge = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[MANA_SURCHARGE_FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": MANA_SURCHARGE_FLASH_HANDLER_ID,
                "schema_version": 1,
                "surcharge": {
                    "generic": 2,
                    "schema_version": 1
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &surcharge).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::ManaSurchargeFlash {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6]
                    }
                }
            })
        );

        let zero_surcharge = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[MANA_SURCHARGE_FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": MANA_SURCHARGE_FLASH_HANDLER_ID,
                "schema_version": 1,
                "surcharge": {
                    "generic": 0,
                    "schema_version": 1
                }
            }),
        );
        assert!(lower_cast_permission(&ctx_v6, &zero_surcharge).is_err());

        let tap_flash = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                FLASH_CAPABILITY,
                TAP_PERMANENTS_FLASH_CAPABILITY,
            ],
            json!({
                "event": "cast.permission",
                "handler_id": TAP_PERMANENTS_FLASH_HANDLER_ID,
                "schema_version": 1,
                "tap_cost": {
                    "count": 3,
                    "keywords_all": ["flying"],
                    "permanent_types": ["creature"],
                    "schema_version": 1
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &tap_flash).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::TapPermanentsFlash {
                    count: 3,
                    permanent_types: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying]
                }
            })
        );

        let commander_flash = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[COMMANDER_TARGET_FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": COMMANDER_TARGET_FLASH_HANDLER_ID,
                "permission": {
                    "schema_version": 2,
                    "scope": "commander_target_this_face",
                    "timing": "instant"
                },
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &commander_flash).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::CommanderTargetFlash
            })
        );

        let bad_scope = static_ability(
            "static:front:n1",
            "cast.permission",
            "playable",
            None,
            1,
            0,
            text.chars().count() as u64,
            &[COMMANDER_TARGET_FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": COMMANDER_TARGET_FLASH_HANDLER_ID,
                "permission": {
                    "schema_version": 2,
                    "scope": "this_face",
                    "timing": "instant"
                },
                "schema_version": 1
            }),
        );
        assert!(lower_cast_permission(&ctx_v6, &bad_scope).is_err());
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

        let empty_q = || {
            json!({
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
                "types_all": [],
                "types_any": [],
                "zones": []
            })
        };
        let mut q_artifact = empty_q();
        q_artifact["types_all"] = json!(["artifact"]);
        let mut q_legendary = empty_q();
        q_legendary["supertypes_all"] = json!(["legendary"]);
        let mut q_saga = empty_q();
        q_saga["subtypes_all"] = json!(["saga"]);
        let aff_v2_multi = static_ability(
            "static:front:n1:affinity",
            "cast.cost",
            "stack",
            Some(AFFINITY_V2_TEMPLATE_ID),
            1,
            0,
            text.len() as u64,
            &[AFFINITY_V2_CAPABILITY],
            json!({
                "handler_id": AFFINITY_V2_HANDLER_ID,
                "schema_version": 2,
                "event": "cast.cost",
                "payment": {
                    "schema_version": 2,
                    "quality": "historic permanents",
                    "queries_any": [q_artifact, q_legendary, q_saga]
                }
            }),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::Affinity { quality, predicate },
        }) = lower_cast_permission(&ctx, &aff_v2_multi).unwrap()
        else {
            panic!("expected Affinity for multi-query typed Affinity v2");
        };
        assert_eq!(quality, "historic permanents");
        assert_eq!(predicate.zones, vec![Zone::Battlefield]);
        assert_eq!(predicate.controller, ControllerRelation::ContextController);
        assert_eq!(predicate.any_of.len(), 3);
        assert_eq!(predicate.any_of[0].types_all, vec![CardType::Artifact]);
        assert_eq!(predicate.any_of[1].legendary, Some(true));
        assert_eq!(predicate.any_of[2].subtypes_any, vec!["saga".to_string()]);

        let aff_v2_empty = static_ability(
            "static:front:n1:affinity",
            "cast.cost",
            "stack",
            Some(AFFINITY_V2_TEMPLATE_ID),
            1,
            0,
            text.len() as u64,
            &[AFFINITY_V2_CAPABILITY],
            json!({
                "handler_id": AFFINITY_V2_HANDLER_ID,
                "schema_version": 2,
                "event": "cast.cost",
                "payment": {
                    "schema_version": 2,
                    "quality": "historic permanents",
                    "queries_any": []
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &aff_v2_empty).is_err());

        let aff_v2_overflow = static_ability(
            "static:front:n1:affinity",
            "cast.cost",
            "stack",
            Some(AFFINITY_V2_TEMPLATE_ID),
            1,
            0,
            text.len() as u64,
            &[AFFINITY_V2_CAPABILITY],
            json!({
                "handler_id": AFFINITY_V2_HANDLER_ID,
                "schema_version": 2,
                "event": "cast.cost",
                "payment": {
                    "schema_version": 2,
                    "quality": "too many",
                    "queries_any": vec![empty_q(); MAX_ANY_OF_BRANCHES + 1]
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &aff_v2_overflow).is_err());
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
            &["casting.flashback.owned_commander_reduction"],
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
    fn commander_flashback_checks_exact_clause_cost_and_owner_scope() {
        let text = "Flashback {8}{G}{G}. This spell costs {X} less to cast this way, where X is the greatest mana value of a commander you own on the battlefield or in the command zone.";
        let record = base_record("oid", text);
        let program = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = static_ability(
            "static:front:n1","cast.cost","all",Some("owned-commander-reduced-flashback-v1"),
            1,0,text.len() as u64,&["casting.flashback.owned_commander_reduction"],
            json!({
                "event":"cast.cost","handler_id":COMMANDER_FLASHBACK_HANDLER_ID,"schema_version":1,
                "requires_complete_card_program":true,
                "flashback":{"ability_id":"ab1","line_index":0,"oracle_line":text,
                    "cost_text":"{8}{G}{G}","mana_cost":mana_json(8,0,0,0,0,2,0),
                    "life_payment":null,"owned_commander_reduction":true,"schema_version":1},
            }),
        );
        assert!(matches!(lower_cast_permission(&ctx,&ability).unwrap(),
            Some(AbilityKind::CastPermission { permission: CastPermission::CommanderFlashback {
                mana: ManaCost { generic: 8, colored:[0,0,0,0,2,0] },
            }})));
        ability.handlers[0]["flashback"]["owned_commander_reduction"] = json!(false);
        assert!(lower_cast_permission(&ctx,&ability).is_err());
    }

    #[test]
    fn captured_spell_grant_predicates_accept_only_neutral_subtype_defaults() {
        use _np_rules_native::game::artifacts::{
            cast_permissions::CascadeGrant, static_payment::StaticCastPaymentGrant,
        };
        use std::path::Path;

        let fixtures = [
            (
                r##"78b2b68d-6e27-49f3-8373-6e19faf6f679"##,
                r##"Inspiring Statuary"##,
                r##"Nonartifact spells you cast have improvise. (Your artifacts can help cast those spells. Each artifact you tap after you're done activating mana abilities pays for {1}.)"##,
                r##"1d805c8843e48a8d776a425e70aa8ed1b2614e6306c59a8338cb4e3d1c393a9b"##,
                r##"Artifact"##,
                (1, 0, 168),
                r##"improvise"##,
                r##"artifact"##,
            ),
            (
                r##"df3d5b86-7b75-4df9-8985-7159cde12261"##,
                r##"Ironheart, Clever Champion"##,
                r##"Improvise (Your artifacts can help cast this spell. Each artifact you tap after you're done activating mana abilities pays for {1}.)
Flying
Noncreature spells you cast have improvise."##,
                r##"9eb211fce1f9e709eb25d46ee4569134d7b6774e0bd4d5ac22486a065741dc9b"##,
                r##"Legendary Artifact Creature — Human Hero"##,
                (3, 140, 183),
                r##"improvise"##,
                r##"creature"##,
            ),
            (
                r##"ec726c54-987b-48ed-8ffa-ec73a5e35333"##,
                r##"Zhulodok, Void Gorger"##,
                r##"Colorless spells you cast from your hand with mana value 7 or greater have "Cascade, cascade." (When you cast one, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom in a random order. Then do it again.)"##,
                r##"e9c8e380b7f6ad86f551e5881e8317af8666da7febe74be5706e73ecdd252439"##,
                r##"Legendary Creature — Eldrazi"##,
                (1, 0, 322),
                r##"cascade"##,
                r##""##,
            ),
            (
                r##"f6cf359a-91cb-4b3c-8837-be53e4ed9c93"##,
                r##"Teval, Arbiter of Virtue"##,
                r##"Flying, lifelink
Spells you cast have delve. (Each card you exile from your graveyard while casting those spells pays for {1}.)
Whenever you cast a spell, you lose life equal to its mana value."##,
                r##"4f9f49b74da352547b51fc471b828beca1a369171929c3c3abc786679fb2e429"##,
                r##"Legendary Creature — Spirit Dragon"##,
                (2, 17, 127),
                r##"delve"##,
                r##""##,
            ),
        ];
        for (id, name, text, pin, type_line, (line, start, end), kind, excluded) in fixtures {
            let mut predicate = json!({
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],
                "known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],
                "tapped":null,"token":null,"types_all":[],"types_any":[],"zones":[]
            });
            let (event, handler_id, capabilities, grant, expected) = if kind == "cascade" {
                predicate["colorless"] = json!(true);
                predicate["excluded_subtypes"] = json!([]);
                predicate["state_predicate"] = Value::Null;
                predicate["subtypes_any"] = json!([]);
                (
                    "spell.cast.keyword.grant",
                    "rule.spell.cascade.battlefield-grant.v1".to_owned(),
                    vec!["continuous.ability.battlefield_cascade_grant", "trigger.keyword.cascade"],
                    json!({"instances":2,"minimum_mana_value":7,"origin":"hand","predicate":predicate}),
                    AbilityKind::CascadeGrant { rule: CascadeGrant::ColorlessHand { minimum: 7, instances: 2 } },
                )
            } else {
                if !excluded.is_empty() {
                    predicate["excluded_types"] = json!([excluded]);
                }
                let payment = match (kind, excluded) {
                    ("improvise", "artifact") => StaticCastPaymentGrant::ImproviseNonartifact,
                    ("improvise", "creature") => StaticCastPaymentGrant::ImproviseNoncreature,
                    ("delve", "") => StaticCastPaymentGrant::Delve,
                    _ => unreachable!("unknown payment fixture"),
                };
                (
                    "cast.payment.grant",
                    format!("casting.payment.grant.{kind}.v1"),
                    vec![if kind == "improvise" { "casting.payment.improvise" } else { "casting.payment.delve" },
                        "continuous.ability.spell_payment_grant"],
                    json!({"kind":kind,"origin":null,"predicate":predicate}),
                    AbilityKind::StaticCastPaymentGrant { grant: payment },
                )
            };
            let ability_id = format!("static:front:n{line}");
            let raw = json!({
                "oracle_id":id, "name":name, "oracle_text":text,
                "printed":{"layout":"normal","type_line":type_line,"faces":[]},
                "program":{
                    "oracle_id":id,"oracle_source_hash":pin,
                    "faces":[{"face_id":"front","name":name,"type_line":type_line,"oracle_text_hash":pin}],
                    "abilities":[{
                        "ability_id":ability_id,"semantic_key":format!("{id}:{ability_id}"),
                        "face_id":"front","active_zones":["battlefield"],"modes":[],
                        "timing_permissions":{"event":event},"capability_dependencies":capabilities,
                        "effect_nodes":[],"targets":null,"costs":null,
                        "runtime":{
                            "trust_level":"trusted","requires_arbiter":false,"event_condition":null,
                            "provenance":{"source_span":{"line":line,"start":start,"end":end}},
                            "handlers":[{
                                "event":event,"handler_id":handler_id,"schema_version":1,
                                "requires_complete_card_program":true,"grant":grant,
                            }],
                        },
                    }],
                },
            });
            let check = |capture| {
                let input = crate::lowering::project::decode_capture_value(capture, Path::new("spell_grants"), 1).unwrap();
                let ability = &input.program.abilities[0];
                let ctx = LoweringContext::new(&input.record, &input.program, 6).for_ability(ability).unwrap();
                if kind == "cascade" {
                    cascade_grants::lower(&ctx, ability)
                } else {
                    static_payment::lower(&ctx, ability).map(Some)
                }
            };
            assert_eq!(check(raw.clone()).unwrap(), Some(expected.clone()), "{name}");
            let mut equivalent = raw.clone();
            let predicate = equivalent.pointer_mut("/program/abilities/0/runtime/handlers/0/grant/predicate").unwrap();
            if kind == "cascade" {
                predicate.as_object_mut().unwrap().remove("subtypes_any");
            } else {
                predicate["subtypes_any"] = json!([]);
            }
            assert_eq!(check(equivalent).unwrap(), Some(expected), "{name}");

            for wrong_subtypes in [Value::Null, json!(["elf"])] {
                let mut invalid = raw.clone();
                invalid["program"]["abilities"][0]["runtime"]["handlers"][0]["grant"]["predicate"]["subtypes_any"] =
                    wrong_subtypes;
                assert!(check(invalid).is_err(), "{name} accepts a nonempty or malformed subtype disjunction");
            }
            let mut invalid = raw;
            invalid["program"]["abilities"][0]["runtime"]["handlers"][0]["grant"]["origin"] = json!("exile");
            assert!(check(invalid).is_err(), "{name} accepts a mismatched origin");
        }
    }

    #[test]
    fn cascade_colorless_hand_accepts_compact_carrier_and_rejects_missing_origin() {
        let text = r#"Colorless spells you cast from your hand with mana value 7 or greater have "Cascade, cascade." (Then do it again.)"#;
        let record = base_record("oid", text);
        let mut program = base_program("oid", text, vec![]);
        let digest = ring::digest::digest(&ring::digest::SHA256, text.as_bytes());
        let pin = digest.as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        program.oracle_source_hash = pin.clone();
        program.faces[0].oracle_text_hash = Some(pin);
        program.faces[0].oracle_text.clear();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = static_ability(
            "static:front:n1","spell.cast.keyword.grant","battlefield",None,1,0,text.len() as u64,
            &["continuous.ability.battlefield_cascade_grant","trigger.keyword.cascade"],
            json!({
                "event":"spell.cast.keyword.grant","handler_id":"rule.spell.cascade.battlefield-grant.v1",
                "schema_version":1,"requires_complete_card_program":true,
                "grant":{"instances":2,"minimum_mana_value":7,"origin":"hand",
                    "predicate":{"colorless":true,"colors_all":[],"colors_any":[],"controller":null,
                        "exclude_ref":null,"excluded_subtypes":[],"excluded_types":[],"include_phased_out":false,
                        "keywords_all":[],"known_to_actor":null,"owner":null,"state_predicate":null,
                        "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                        "types_all":[],"types_any":[],"zones":[]}},
            }),
        );
        assert!(matches!(cascade_grants::lower(&ctx, &ability).unwrap(),
            Some(AbilityKind::CascadeGrant { rule: _np_rules_native::game::artifacts::cast_permissions::CascadeGrant::ColorlessHand {
                minimum: 7, instances:2,
            }})));
        let mut bad = record.clone();
        bad.oracle_text.push(' ');
        let bad_ctx = LoweringContext::new(&bad, &program, 6);
        assert!(cascade_grants::lower(&bad_ctx, &ability).is_err());
        ability.handlers[0]["grant"]["origin"] = Value::Null;
        assert!(cascade_grants::lower(&ctx, &ability).is_err());
    }

    #[test]
    fn cascade_grant_binds_first_exile_cast_to_its_exact_source() {
        let text = "The first spell you cast from exile each turn has cascade.";
        let record = base_record("oid",text);
        let program = base_program("oid",text,vec![]);
        let ctx = LoweringContext::new(&record,&program,6);
        let mut ability = static_ability(
            "static:front:n1","spell.cast.keyword.grant","battlefield",None,1,0,text.len() as u64,
            &["continuous.ability.battlefield_cascade_grant","trigger.keyword.cascade"],
            json!({
                "event":"spell.cast.keyword.grant","handler_id":"rule.spell.cascade.battlefield-grant.v1",
                "schema_version":1,"requires_complete_card_program":true,
                "grant":{"first_exile_cast":true,"instances":1,"minimum_mana_value":null,"origin":"exile",
                    "predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                        "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                        "types_all":[],"types_any":[],"zones":[]}},
            }),
        );
        assert!(matches!(cascade_grants::lower(&ctx,&ability).unwrap(),
            Some(AbilityKind::CascadeGrant { rule: _np_rules_native::game::artifacts::cast_permissions::CascadeGrant::FirstFromExile })));
        ability.handlers[0]["grant"]["origin"] = json!("hand");
        assert!(cascade_grants::lower(&ctx,&ability).is_err());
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
                    },
                    additional_costs: Vec::new(),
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
    fn graveyard_fixed_payment_binds_pinned_terms_to_the_printed_source() {
        let witnesses: &[(&str, u64, u64, u64, &[&str], &str)] = &[
        (
            r#"Enchant creature
Enchanted creature gets +3/+1, has flying, and is a Demon in addition to its other types.
You may cast this card from your graveyard by paying 3 life and discarding a card in addition to paying its other costs."#, 3, 107, 227,
            &["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone", "casting.additional_cost.zone_change.fixed_discard", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"amount":3,"kind":"fixed_life_payment","schema_version":1},{"choice_field":"discard_cards","count":1,"kind":"zone_change","operation":"discard_one","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$actor","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        (
            r#"Haste
Sarcophagus — You may cast this card from your graveyard by exiling another creature card from your graveyard in addition to paying its other costs."#, 2, 6, 154,
            &["casting.additional_cost.zone_change.fixed_exile", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"choice_field":"exile_cards","count":1,"kind":"zone_change","operation":"exile_one_from_graveyard","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$actor","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["graveyard"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        (
            r#"Enchant creature
Enchanted creature gets +1/+1.
You may cast this card from your graveyard by paying {2}{W} rather than paying its mana cost."#, 3, 48, 141,
            &["casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[],"kind":"self_graveyard_fixed_payment","mana_cost":"{2}{W}","schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        (
            r#"This creature can't block.
Other Zombie creatures you control get +1/+1.
You may cast this creature from your graveyard if you pay {1} more to cast it for each other creature card in your graveyard."#, 3, 73, 198,
            &["casting.zone.self_graveyard.creature_count_surcharge", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[],"generic_per_other_creature_card":1,"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":2},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        (
            r#"Flying
You may cast this creature from your graveyard by paying {B}{B} and sacrificing two creatures rather than paying its mana cost."#, 2, 7, 134,
            &["casting.additional_cost.fixed_sacrifice", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"choice_field":"sacrifice_cards","count":2,"kind":"zone_change","operation":"sacrifice_one","predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":"{B}{B}","schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        (
            r#"You may cast this card from your graveyard by paying 2 life and sacrificing an artifact or creature in addition to paying its other costs."#, 1, 0, 138,
            &["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone", "casting.additional_cost.fixed_sacrifice", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
            r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"amount":2,"kind":"fixed_life_payment","schema_version":1},{"choice_field":"sacrifice_cards","count":1,"kind":"zone_change","operation":"sacrifice_one","predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":["artifact","creature"],"zones":["battlefield"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
        ),
        ];
        for &(text, line, start, end, caps, handler) in witnesses {
            let rec = base_record("oid", text);
            let prog = base_program("oid", text, vec![]);
            let ctx = LoweringContext::new(&rec, &prog, 6);
            let mut ability = static_ability(
                &format!("static:front:n{line}"), SELF_PUBLIC_ZONE_CAST_EVENT, "all",
                Some("self-graveyard-fixed-payment-v1"), line, start, end, caps, serde_json::from_str(handler).unwrap(),
            );
            assert!(matches!(lower_cast_permission(&ctx, &ability).unwrap(),
                Some(AbilityKind::CastPermission { permission: CastPermission::GraveyardPaid { .. } })));
            let prior = ability.handlers[0].clone();
            ability.handlers[0]["source_zone"] = json!("exile");
            assert!(lower_cast_permission(&ctx, &ability).is_err());
            ability.handlers[0] = prior;
            ability.handlers[0]["payment"]["mana_cost"] = json!("{7}");
            assert!(lower_cast_permission(&ctx, &ability).is_err());
            ability.handlers[0] = serde_json::from_str(handler).unwrap();
            ability.provenance["source_span"]["end"] = json!(end - 1);
            assert!(lower_cast_permission(&ctx, &ability).is_err());
        }
    }

    #[test]
    fn graveyard_discard_binds_printed_count_and_payment_schema() {
        for (count, quantity) in [(1u16, "a card"), (2, "two cards")] {
            let line = format!("You may cast this card from your graveyard by discarding {quantity} in addition to paying its other costs.");
            let rec = base_record("oid", &line);
            let prog = base_program("oid", &line, vec![]);
            let ctx = LoweringContext::new(&rec, &prog, 6);
            let mut ab = static_ability(
                "static:front:n1", SELF_PUBLIC_ZONE_CAST_EVENT, "all",
                Some("self-graveyard-fixed-discard-v1"), 1, 0, line.chars().count() as u64,
                GRAVEYARD_DISCARD_CAPS,
                json!({
                    "handler_id": GRAVEYARD_DISCARD_HANDLER, "event": SELF_PUBLIC_ZONE_CAST_EVENT,
                    "schema_version": 1, "requires_complete_card_program": true,
                    "source_zone": "graveyard",
                    "payment": { "schema_version": 1, "discard_count": count }
                }),
            );
            assert_eq!(lower_cast_permission(&ctx, &ab).unwrap(), Some(AbilityKind::CastPermission {
                permission: CastPermission::GraveyardDiscard { count }
            }));
            ab.handlers[0]["payment"]["discard_count"] = json!(3 - count);
            assert!(lower_cast_permission(&ctx, &ab).is_err());
            ab.handlers[0]["payment"]["discard_count"] = json!(count);
            ab.handlers[0]["payment"]["extra"] = json!(true);
            assert!(lower_cast_permission(&ctx, &ab).is_err());
        }
    }

    #[test]
    fn web_slinging_requires_a_tapped_controlled_creature_and_verified_mana() {
        let line = "Web-slinging {W} (You may cast this spell for {W} if you also return a tapped creature you control to its owner's hand.)";
        let rec = base_record("oid", line);
        let prog = base_program("oid", line, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-web-slinging-cast-lifecycle-v1"),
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
                    "oracle_line": line,
                    "kind": "web-slinging",
                    "cost_text": "{W}",
                    "mana_cost": mana_json(0, 1, 0, 0, 0, 0, 0)
                }
            }),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternateCostWithObjectCost {
                condition: AlternativeCastCondition::Always,
                object_cost,
                mana,
            },
        }) = lower_cast_permission(&ctx, &ab).unwrap() else {
            panic!("missing Web-slinging alternative");
        };
        assert_eq!(mana.colored, [1, 0, 0, 0, 0, 0]);
        assert_eq!(object_cost.count, 1);
        assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
        assert_eq!(object_cost.operation, SelectedOperation::ReturnToOwnerHand);
        let predicate = object_cost.predicate.unwrap();
        assert_eq!(predicate.tapped, Some(true));
        assert_eq!(predicate.types_all, [CardType::Creature]);
        let old = LoweringContext::new(&rec, &prog, 5);
        assert_eq!(lower_cast_permission(&old, &ab).unwrap(), None);
        ab.handlers[0]["lifecycle"]["cost_text"] = json!("{G}");
        assert!(lower_cast_permission(&ctx, &ab).is_err());
        ab.handlers[0]["lifecycle"]["cost_text"] = json!("{W}");
        ab.handlers[0]["lifecycle"]["extra"] = json!(true);
        assert!(lower_cast_permission(&ctx, &ab).is_err());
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
        let make_pred = |zone: &str,
                         payer_key: &str,
                         types_all: Value,
                         subtypes_all: Value,
                         colors_all: Value| {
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
        let make_alt = |line: &str,
                        alt_sv: u64,
                        cond_kind: &str,
                        cost_text: Value,
                        mana: Value,
                        additional_costs: Value| {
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

        // Tier A: return_one_to_owner_hand (Gush / Daze / Borderposts)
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
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for return_one_to_owner_hand");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(condition, AlternativeCastCondition::Always);
        assert_eq!(object_cost.operation, SelectedOperation::ReturnToOwnerHand);
        assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
        assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
        assert_eq!(object_cost.count, 1);
        let pred = object_cost.predicate.unwrap();
        assert_eq!(pred.zones, vec![Zone::Battlefield]);
        assert_eq!(pred.controller, ControllerRelation::Any);
        assert_eq!(pred.types_all, vec![CardType::Land]);
        assert_eq!(pred.subtypes_all, vec!["island".to_string()]);

        // Tier C fail-closed: Shoal (sv=2), FoW (sv=3/len=2), Sephara (sv=4), Foil (sv=11)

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

        let mut bad_pred = make_pred(
            "battlefield",
            "controller",
            json!(["land"]),
            json!(["mountain"]),
            json!([]),
        );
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

    #[test]
    fn lowers_static_action_permissions_and_fails_closed() {
        let text = "Static action permission test line.";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let len = text.len() as u64;

        let make = |zone: &str, caps: &[&str], handler: Value| {
            static_ability(
                "static:front:n1",
                ACTION_PERMISSION_EVENT,
                zone,
                None,
                1,
                0,
                len,
                caps,
                handler,
            )
        };

        // 1. library-top-visibility (all 3 admitted corpus shapes)
        for (scope_str, vis_str, expected_scope, expected_vis) in [
            (
                "controller",
                "controller",
                LibraryTopScope::Controller,
                LibraryTopVisibility::Controller,
            ),
            (
                "controller",
                "public",
                LibraryTopScope::Controller,
                LibraryTopVisibility::Public,
            ),
            (
                "all_players",
                "public",
                LibraryTopScope::AllPlayers,
                LibraryTopVisibility::Public,
            ),
        ] {
            let ab = make(
                "battlefield",
                &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
                json!({
                    "event": "action.permission",
                    "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
                    "schema_version": 1,
                    "scope": scope_str,
                    "visibility": vis_str
                }),
            );
            assert_eq!(
                lower_static_action_permission(&ctx_v6, &ab).unwrap(),
                Some(StaticActionPermission::LibraryTopVisibility {
                    scope: expected_scope,
                    visibility: expected_vis,
                })
            );
            // schema_version < 6 returns Ok(None)
            assert_eq!(lower_static_action_permission(&ctx_v5, &ab).unwrap(), None);
        }

        // 2. additional-land-play (amount 1 and amount 2)
        for amount in [1u32, 2u32] {
            let ab = make(
                "battlefield",
                &[ADDITIONAL_LAND_PLAY_CAPABILITY],
                json!({
                    "amount": amount,
                    "event": "action.permission",
                    "handler_id": HANDLER_ADDITIONAL_LAND_PLAY,
                    "schema_version": 1
                }),
            );
            assert_eq!(
                lower_static_action_permission(&ctx_v6, &ab).unwrap(),
                Some(StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount,
                })
            );
        }

        // 3. additional-land-play.all-players
        let all_lands_ab = make(
            "battlefield",
            &[ADDITIONAL_LAND_PLAY_ALL_PLAYERS_CAPABILITY],
            json!({
                "amount": 1,
                "event": "action.permission",
                "handler_id": HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &all_lands_ab).unwrap(),
            Some(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::AllPlayers,
                amount: 1,
            })
        );

        // 4. opening-hand-battlefield (active_zone = hand)
        let leyline_ab = make(
            "hand",
            &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
                "permission": "opening_hand_battlefield",
                "requires_complete_card_program": true,
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &leyline_ab).unwrap(),
            Some(StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: true,
            })
        );

        // 5. land-play-own-graveyard
        let crucible_ab = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard",
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &crucible_ab).unwrap(),
            Some(StaticActionPermission::LandPlayOwnGraveyard)
        );

        // Unrelated handler returns Ok(None)
        let unrelated = make(
            "battlefield",
            &["unrelated.cap"],
            json!({
                "event": "action.permission",
                "handler_id": "permission.action.other.v1",
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &unrelated).unwrap(),
            None
        );

        // Fail-closed rejections:
        // - validate_static_permission: all_players + controller visibility
        let bad_vis = make(
            "battlefield",
            &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
                "schema_version": 1,
                "scope": "all_players",
                "visibility": "controller"
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_vis).is_err());

        // - unknown scope / visibility
        let bad_scope = make(
            "battlefield",
            &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
                "schema_version": 1,
                "scope": "opponent",
                "visibility": "public"
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_scope).is_err());

        // - validate_static_permission: amount == 0, negative, string, overflow
        for bad_amount in [json!(0), json!(-1), json!("1"), json!(4294967296u64)] {
            let ab = make(
                "battlefield",
                &[ADDITIONAL_LAND_PLAY_CAPABILITY],
                json!({
                    "amount": bad_amount,
                    "event": "action.permission",
                    "handler_id": HANDLER_ADDITIONAL_LAND_PLAY,
                    "schema_version": 1
                }),
            );
            assert!(lower_static_action_permission(&ctx_v6, &ab).is_err());
        }

        // - validate_static_permission: requires_complete_card_program == false
        let bad_leyline_flag = make(
            "hand",
            &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
                "permission": "opening_hand_battlefield",
                "requires_complete_card_program": false,
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_flag).is_err());

        // - wrong active_zone for opening-hand-battlefield
        let bad_leyline_zone = make(
            "battlefield",
            &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
                "permission": "opening_hand_battlefield",
                "requires_complete_card_program": true,
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_zone).is_err());

        // - wrong permission string for opening-hand-battlefield and land-play-own-graveyard
        let bad_leyline_perm = make(
            "hand",
            &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
                "permission": "wrong_perm",
                "requires_complete_card_program": true,
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_perm).is_err());

        let bad_gy_perm = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_any_graveyard",
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_gy_perm).is_err());

        // - extra key, missing key, wrong descriptor schema_version, missing capability, wrong event
        let extra_key = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard",
                "schema_version": 1,
                "extra": true
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &extra_key).is_err());

        let missing_key = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard"
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &missing_key).is_err());

        let bad_ver = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard",
                "schema_version": 2
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_ver).is_err());

        let missing_cap = make(
            "battlefield",
            &[],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard",
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &missing_cap).is_err());

        let bad_event = make(
            "battlefield",
            &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
                "permission": "land_play_from_own_graveyard",
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &bad_event).is_err());

        // - multi-handler carrier (Radha, Heart of Keld) fails closed
        let mut multi_ab = make(
            "battlefield",
            &[
                LIBRARY_TOP_VISIBILITY_CAPABILITY,
                LIBRARY_TOP_ACTION_CAPABILITY,
            ],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
                "schema_version": 1,
                "scope": "controller",
                "visibility": "controller"
            }),
        );
        multi_ab.handlers.push(json!({
            "event": "action.permission",
            "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
            "schema_version": 1,
            "land_queries": [],
            "spell_queries": []
        }));
        assert!(lower_static_action_permission(&ctx_v6, &multi_ab).is_err());
    }

    #[test]
    fn lowers_controlled_commander_and_controls_basic_land_type_conditions() {
        let make_alt_cond = |line: &str, cond: Value, cost_text: Value, additional_costs: Value| {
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
                        "schema_version": 1,
                        "ability_id": "ab1",
                        "line_index": 0,
                        "oracle_line": line,
                        "kind": "plain",
                        "condition": cond,
                        "cost_text": cost_text,
                        "mana_requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                        "additional_costs": additional_costs
                    }
                }),
            );
            (rec, prog, ab)
        };

        // Deadly Rollick: controlled_commander (corpus v2 payload with null land fields)
        let (rec, prog, ab) = make_alt_cond(
            "If you control a commander, you may cast this spell without paying its mana cost.",
            json!({
                "schema_version": 2,
                "kind": "controlled_commander",
                "basic_land_type": null,
                "opponent_basic_land_type": null
            }),
            json!("{0}"),
            json!([]),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { mana, condition },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for Deadly Rollick");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(condition, AlternativeCastCondition::ControlledCommander);

        // controlled_commander with wrong schema_version (v1) fails closed
        let (rec, prog, ab) = make_alt_cond(
            "If you control a commander, you may cast this spell without paying its mana cost.",
            json!({
                "schema_version": 1,
                "kind": "controlled_commander",
                "basic_land_type": null
            }),
            json!("{0}"),
            json!([]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        // Snuff Out condition: controls_basic_land_type: "Swamp" (fixed mana path)
        let (rec, prog, ab) = make_alt_cond(
            "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost.",
            json!({
                "schema_version": 1,
                "kind": "controls_basic_land_type",
                "basic_land_type": "Swamp"
            }),
            json!("{0}"),
            json!([]),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { mana, condition },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for controls_basic_land_type");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(
            condition,
            AlternativeCastCondition::ControlsBasicLandType {
                subtype: "Swamp".to_string(),
            }
        );

        // controls_basic_land_type on lower_alternative_with_object_cost path
        let (rec, prog, ab) = make_alt_cond(
            "If you control a Swamp, you may sacrifice a creature rather than pay this spell's mana cost.",
            json!({
                "schema_version": 1,
                "kind": "controls_basic_land_type",
                "basic_land_type": "swamp"
            }),
            Value::Null,
            json!([{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "count": 1,
                "choice_field": "sacrifice_cards",
                "predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": "$actor",
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            }]),
        );
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for controls_basic_land_type");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(object_cost.operation, SelectedOperation::Sacrifice);
        assert_eq!(
            condition,
            AlternativeCastCondition::ControlsBasicLandType {
                subtype: "swamp".to_string(),
            }
        );

        // Empty / whitespace-only basic_land_type rejected
        for bad_land in ["", "   "] {
            let (rec, prog, ab) = make_alt_cond(
                "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost.",
                json!({
                    "schema_version": 1,
                    "kind": "controls_basic_land_type",
                    "basic_land_type": bad_land
                }),
                json!("{0}"),
                json!([]),
            );
            assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
        }

        // Mogg Salvage condition: land_pair (mountain / island)
        let (rec, prog, ab) = make_alt_cond(
            "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
            json!({
                "schema_version": 2,
                "kind": "land_pair",
                "basic_land_type": "mountain",
                "opponent_basic_land_type": "island"
            }),
            json!("{0}"),
            json!([]),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { mana, condition },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for Mogg Salvage land_pair");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(
            condition,
            AlternativeCastCondition::LandPair {
                basic_land_type: "mountain".to_string(),
                opponent_basic_land_type: "island".to_string(),
            }
        );

        // land_pair with wrong schema_version (v1) rejected
        let (rec, prog, ab) = make_alt_cond(
            "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
            json!({
                "schema_version": 1,
                "kind": "land_pair",
                "basic_land_type": "mountain",
                "opponent_basic_land_type": "island"
            }),
            json!("{0}"),
            json!([]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        // land_pair with empty / whitespace-only / untrimmed land types rejected
        for (basic, opponent) in [
            ("", "island"),
            ("   ", "island"),
            (" mountain ", "island"),
            ("mountain", ""),
            ("mountain", "   "),
            ("mountain", " island "),
        ] {
            let (rec, prog, ab) = make_alt_cond(
                "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
                json!({
                    "schema_version": 2,
                    "kind": "land_pair",
                    "basic_land_type": basic,
                    "opponent_basic_land_type": opponent
                }),
                json!("{0}"),
                json!([]),
            );
            assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
        }
    }

    #[test]
    fn lowers_aurelias_vindicator_disguise_variable_x_and_keeps_morph_fail_closed() {
        let text = "Disguise {X}{3}{W}";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let disguise_var_x = static_ability(
            "static:front:n1",
            "disguise.action",
            "all",
            None,
            1,
            0,
            text.chars().count() as u64,
            &["casting.disguise.variable_x"],
            json!({
                "handler_id": VARIABLE_X_DISGUISE_HANDLER_ID,
                "schema_version": 1,
                "event": "disguise.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 4,
                    "method": "disguise",
                    "requirements": mana_json(3, 1, 0, 0, 0, 0, 0),
                    "x_symbols": 1
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &disguise_var_x).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Disguise {
                    mana: ManaCost {
                        generic: 3,
                        colored: [1, 0, 0, 0, 0, 0],
                    },
                    extended_mana: Some(ExtendedManaCost {
                        symbols: vec![],
                        x_count: 1,
                    }),
                },
            })
        );

        let morph_var_x = static_ability(
            "static:front:n1",
            "morph.action",
            "all",
            None,
            1,
            0,
            text.chars().count() as u64,
            &["casting.morph.variable_x"],
            json!({
                "handler_id": VARIABLE_X_MORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 4,
                    "requirements": mana_json(0, 0, 0, 0, 1, 0, 0),
                    "x_symbols": 1
                }
            }),
        );
        assert!(
            lower_cast_permission(&ctx, &morph_var_x)
                .unwrap_err()
                .message
                .contains("Variable-X")
        );

        let megamorph_var_x = static_ability(
            "static:front:n1",
            "megamorph.action",
            "all",
            None,
            1,
            0,
            text.chars().count() as u64,
            &["casting.megamorph.variable_x"],
            json!({
                "handler_id": VARIABLE_X_MEGAMORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "megamorph.action",
                "requires_complete_card_program": true,
                "face_down_method": {
                    "schema_version": 4,
                    "method": "megamorph",
                    "requirements": mana_json(0, 0, 0, 0, 1, 0, 0),
                    "x_symbols": 1
                }
            }),
        );
        assert!(
            lower_cast_permission(&ctx, &megamorph_var_x)
                .unwrap_err()
                .message
                .contains("Variable-X")
        );

        let zero_mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let mk_nonmana_morph = |kind: &str, count: u64, color: Value, subtype: Value| {
            static_ability(
                "static:front:n1",
                "morph.action",
                "all",
                None,
                1,
                0,
                text.chars().count() as u64,
                &["casting.morph.fixed_nonmana"],
                json!({
                    "handler_id": NONMANA_MORPH_HANDLER_ID,
                    "schema_version": 1,
                    "event": "morph.action",
                    "requires_complete_card_program": true,
                    "morph": {
                        "schema_version": 3,
                        "requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                        "nonmana_cost": {
                            "schema_version": 1,
                            "kind": kind,
                            "count": count,
                            "color": color,
                            "subtype": subtype
                        }
                    }
                }),
            )
        };

        // Putrid Raptor: Discard a Zombie card.
        let putrid = mk_nonmana_morph("discard", 1, Value::Null, json!("zombie"));
        assert_eq!(
            lower_cast_permission(&ctx, &putrid).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: zero_mana,
                    additional_costs: vec![MorphAdditionalCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::Discard,
                            access: PayerAccess::OwnHand,
                            source_relation: SourceRelation::Eligible,
                            count: 1,
                            predicate: Some(ObjectPredicate {
                                zones: vec![Zone::Hand],
                                subtypes_all: vec!["zombie".into()],
                                ..ObjectPredicate::default()
                            }),
                        },
                    }],
                },
            })
        );

        // Gathan Raiders: Discard a card.
        let raiders = mk_nonmana_morph("discard", 1, Value::Null, Value::Null);
        assert_eq!(
            lower_cast_permission(&ctx, &raiders).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: zero_mana,
                    additional_costs: vec![MorphAdditionalCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::Discard,
                            access: PayerAccess::OwnHand,
                            source_relation: SourceRelation::Eligible,
                            count: 1,
                            predicate: None,
                        },
                    }],
                },
            })
        );

        // Fathom Seer: Return two Islands you control to their owner's hand.
        let fathom = mk_nonmana_morph("return", 2, Value::Null, json!("island"));
        assert_eq!(
            lower_cast_permission(&ctx, &fathom).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: zero_mana,
                    additional_costs: vec![MorphAdditionalCost::Selected {
                        term: SelectedCost {
                            operation: SelectedOperation::ReturnToOwnerHand,
                            access: PayerAccess::ControlledBattlefield,
                            source_relation: SourceRelation::Eligible,
                            count: 2,
                            predicate: Some(ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                subtypes_all: vec!["island".into()],
                                ..ObjectPredicate::default()
                            }),
                        },
                    }],
                },
            })
        );

        // Watcher of the Roost: Reveal a white card in your hand.
        let watcher = mk_nonmana_morph("reveal", 1, json!("W"), Value::Null);
        assert_eq!(
            lower_cast_permission(&ctx, &watcher).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: zero_mana,
                    additional_costs: vec![MorphAdditionalCost::RevealFromHand {
                        count: 1,
                        predicate: Some(ObjectPredicate {
                            zones: vec![Zone::Hand],
                            colors_any: vec![ManaColor::White],
                            ..ObjectPredicate::default()
                        }),
                    }],
                },
            })
        );

        // Zombie Cutthroat: Pay 5 life.
        let cutthroat = mk_nonmana_morph("life", 5, Value::Null, Value::Null);
        assert_eq!(
            lower_cast_permission(&ctx, &cutthroat).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Morph {
                    mana: zero_mana,
                    additional_costs: vec![MorphAdditionalCost::LifePayment { amount: 5 }],
                },
            })
        );

        // Reject missing nonmana_cost, zero count, bad kind, color filter on life, and colorless reveal.
        let missing_nonmana = static_ability(
            "static:front:n1",
            "morph.action",
            "all",
            None,
            1,
            0,
            text.chars().count() as u64,
            &["casting.morph.fixed_nonmana"],
            json!({
                "handler_id": NONMANA_MORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 3,
                    "requirements": mana_json(0, 0, 0, 0, 0, 0, 0)
                }
            }),
        );
        assert!(lower_cast_permission(&ctx, &missing_nonmana).is_err());
        assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("discard", 0, Value::Null, Value::Null)).is_err());
        assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("sacrifice", 1, Value::Null, Value::Null)).is_err());
        assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("life", 5, json!("B"), Value::Null)).is_err());
        assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("reveal", 1, json!("C"), Value::Null)).is_err());
    }

    #[test]
    fn lowers_unqualified_library_top_spell_queries_and_rejects_qualified() {
        let text = "You may play lands and cast spells from the top of your library.";
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);

        let mk_query =
            |types_all: Value, excluded_types: Value, subtypes_all: Value, keywords_all: Value| {
                json!({
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": excluded_types,
                    "include_phased_out": false,
                    "keywords_all": keywords_all,
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": subtypes_all,
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": types_all,
                    "types_any": [],
                    "zones": []
                })
            };
        let land_q = mk_query(json!(["land"]), json!([]), json!([]), json!([]));
        let nonland_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
        let creature_q = mk_query(json!(["creature"]), json!(["land"]), json!([]), json!([]));
        let artifact_q = mk_query(json!(["artifact"]), json!(["land"]), json!([]), json!([]));

        let mk_ab = |land_queries: Value, spell_queries: Value| {
            static_ability(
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
                    "land_queries": land_queries,
                    "schema_version": 1,
                    "spell_queries": spell_queries
                }),
            )
        };

        assert_eq!(
            lower_cast_permission(
                &ctx,
                &mk_ab(json!([land_q.clone()]), json!([nonland_q.clone()]))
            )
            .unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::Any
                }
            })
        );
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([nonland_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::Nonland
                }
            })
        );
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([creature_q.clone()]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::CardType {
                        card_type: CardType::Creature
                    }
                }
            })
        );
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([artifact_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::CardType {
                        card_type: CardType::Artifact
                    }
                }
            })
        );

        // Wave 8 widened: land + creature combo, subtype filter, keyword filter, instant/sorcery
        // now lower to TopOfLibraryFilter::Filtered.
        let mut land_creature_filter = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            types_all,
            allow_lands,
            ..
        } = &mut land_creature_filter
        {
            *types_all = vec![CardType::Creature];
            *allow_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([land_q]), json!([creature_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: land_creature_filter
                }
            })
        );

        let dragon_q = mk_query(json!([]), json!(["land"]), json!(["dragon"]), json!([]));
        let mut dragon_filter = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            subtypes_all,
            exclude_lands,
            ..
        } = &mut dragon_filter
        {
            *subtypes_all = vec!["dragon".to_string()];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([dragon_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: dragon_filter
                }
            })
        );

        let flash_q = mk_query(json!([]), json!(["land"]), json!([]), json!(["flash"]));
        let mut flash_filter = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            keywords_all,
            exclude_lands,
            ..
        } = &mut flash_filter
        {
            *keywords_all = vec![Keyword::Flash];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([flash_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: flash_filter
                }
            })
        );

        let mut inst_sorc_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
        inst_sorc_q["types_any"] = json!(["instant", "sorcery"]);
        let mut inst_sorc_filter = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            types_any,
            exclude_lands,
            ..
        } = &mut inst_sorc_filter
        {
            *types_any = vec![CardType::Instant, CardType::Sorcery];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx, &mk_ab(json!([]), json!([inst_sorc_q]))).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: inst_sorc_filter
                }
            })
        );

        // Fail-closed: color-qualified spell query remains outside the closed family.
        let mut green_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
        green_q["colors_all"] = json!(["green"]);
        assert!(lower_cast_permission(&ctx, &mk_ab(json!([]), json!([green_q]))).is_err());
    }

    #[test]
    fn lowers_alternative_cost_fixed_tap_v1_and_v4_and_rejects_malformed() {
        let rally_line = "If you control a Plains, you may tap an untapped creature you control rather than pay this spell's mana cost.";
        let rec = base_record("oid", rally_line);
        let prog = base_program("oid", rally_line, vec![]);
        let rally_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            rally_line.chars().count() as u64,
            &[
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                FIXED_PUBLIC_ALT_COST_CAPABILITY,
            ],
            json!({
                "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "alternative_cost": {
                    "schema_version": 5,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": rally_line,
                    "kind": "plain",
                    "condition": {
                        "schema_version": 1,
                        "kind": "controls_basic_land_type",
                        "basic_land_type": "plains"
                    },
                    "cost_text": null,
                    "mana_requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "additional_costs": [{
                        "schema_version": 1,
                        "kind": "fixed_tap",
                        "count": 1,
                        "permanent_types": ["creature"]
                    }]
                }
            }),
        );
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &rally_ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for Ramosian Rally");
        };
        assert_eq!(mana, ZERO_MANA);
        assert_eq!(
            condition,
            AlternativeCastCondition::ControlsBasicLandType {
                subtype: "plains".to_string(),
            }
        );
        assert_eq!(object_cost.operation, SelectedOperation::Tap);
        assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
        assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
        assert_eq!(object_cost.count, 1);
        let pred = object_cost.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert!(pred.keywords_all.is_empty());

        let sephara_line = "You may pay {W} and tap four untapped creatures you control with flying rather than pay this spell's mana cost.";
        let rec = base_record("oid", sephara_line);
        let prog = base_program("oid", sephara_line, vec![]);
        let sephara_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            sephara_line.chars().count() as u64,
            &[
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                FIXED_PUBLIC_ALT_COST_CAPABILITY,
                WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY,
            ],
            json!({
                "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "alternative_cost": {
                    "schema_version": 4,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": sephara_line,
                    "kind": "plain",
                    "condition": {
                        "schema_version": 1,
                        "kind": "always",
                        "basic_land_type": null
                    },
                    "cost_text": "{W}",
                    "mana_requirements": mana_json(0, 1, 0, 0, 0, 0, 0),
                    "additional_costs": [{
                        "schema_version": 4,
                        "kind": "fixed_tap",
                        "count": 4,
                        "permanent_types": ["creature"],
                        "keywords_all": ["flying"]
                    }]
                }
            }),
        );
        let Some(AbilityKind::CastPermission {
            permission:
                CastPermission::AlternateCostWithObjectCost {
                    mana,
                    object_cost,
                    condition,
                },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &sephara_ab).unwrap()
        else {
            panic!("expected AlternateCostWithObjectCost for Sephara");
        };
        assert_eq!(
            mana,
            ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }
        );
        assert_eq!(condition, AlternativeCastCondition::Always);
        assert_eq!(object_cost.operation, SelectedOperation::Tap);
        assert_eq!(object_cost.count, 4);
        let pred = object_cost.predicate.unwrap();
        assert_eq!(pred.types_all, vec![CardType::Creature]);
        assert_eq!(pred.keywords_all, vec![Keyword::Flying]);

        // Missing white_and_four_flying_taps capability fails closed
        let mut no_cap_sephara = sephara_ab;
        no_cap_sephara.capability_dependencies = vec![
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY.to_string(),
            FIXED_PUBLIC_ALT_COST_CAPABILITY.to_string(),
        ];
        assert!(
            lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &no_cap_sephara).is_err()
        );
    }

    #[test]
    fn lowers_w7ab_alternative_cast_conditions() {
        let make_alt =
            |line: &str, ac_kind: &str, cond: Value, cost_text: &str, mana_req: Value| {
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
                            "schema_version": 1,
                            "ability_id": "ab1",
                            "line_index": 0,
                            "oracle_line": line,
                            "kind": ac_kind,
                            "condition": cond,
                            "cost_text": cost_text,
                            "mana_requirements": mana_req,
                            "additional_costs": []
                        }
                    }),
                );
                (rec, prog, ab)
            };

        for (line, condition, version, expected, kind, price, mana) in [
            ("If an opponent cast a blue spell this turn, you may pay {R} rather than pay this spell's mana cost.",
             "opponent_blue_cast", 4, AlternativeCastCondition::OpponentCastBlueSpell,
             "plain", "{R}", mana_json(0,0,0,0,1,0,0)),
            ("If you've been dealt damage by two or more creatures this turn, you may pay {R} rather than pay this spell's mana cost.",
             "damaged_by_two_creatures", 6, AlternativeCastCondition::DamagedByTwoCreatures,
             "plain", "{R}", mana_json(0,0,0,0,1,0,0)),
            ("If an opponent had three or more cards put into their graveyard from anywhere this turn, you may pay {0} rather than pay this spell's mana cost.",
             "opponent_graveyard_arrivals", 4, AlternativeCastCondition::OpponentGraveyardArrivals,
             "plain", "{0}", mana_json(0,0,0,0,0,0,0)),
            ("Prowl {U} (You may cast this for its prowl cost if you dealt combat damage to a player this turn with a Rogue.)",
             "prowl", 1, AlternativeCastCondition::ProwlRogue,
             "prowl", "{U}", mana_json(0,0,1,0,0,0,0)),
        ] {
            let (rec, mut prog, mut ab) = make_alt(line, kind, json!({
                "kind":condition, "schema_version":version, "basic_land_type":null
            }), price, mana);
            if kind == "prowl" {
                prog.faces[0].type_line = "Kindred Instant — Rogue".into();
            } else {
                ab.capability_dependencies.push("condition.history.fixed_public_query".into());
            }
            let ctx = LoweringContext::new(&rec, &prog, 6);
            assert!(matches!(lower_cast_permission(&ctx, &ab).unwrap(),
                Some(AbilityKind::CastPermission {
                    permission: CastPermission::AlternativeFixedMana { condition, .. }
                }) if condition == expected));
            ab.handlers[0]["alternative_cost"]["condition"]["schema_version"] = json!(9);
            assert!(lower_cast_permission(&ctx, &ab).is_err());
        }
        // Blasphemous Edict: minimum_battlefield_creatures (v7)
        let (rec, prog, ab) = make_alt(
            "You may pay {B} rather than pay this spell's mana cost if there are thirteen or more creatures on the battlefield.",
            "plain",
            json!({
                "schema_version": 7,
                "kind": "minimum_battlefield_creatures",
                "basic_land_type": null,
                "minimum_creature_count": 13
            }),
            "{B}",
            mana_json(0, 0, 0, 1, 0, 0, 0),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { mana, condition },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for Blasphemous Edict");
        };
        assert_eq!(
            mana,
            ManaCost {
                generic: 0,
                colored: [0, 0, 1, 0, 0, 0],
            }
        );
        assert_eq!(
            condition,
            AlternativeCastCondition::MinimumBattlefieldCreatures {
                minimum_creature_count: 13,
            }
        );

        // Adjacent rejects for minimum_battlefield_creatures
        for bad_cond in [
            json!({
                "schema_version": 6,
                "kind": "minimum_battlefield_creatures",
                "basic_land_type": null,
                "minimum_creature_count": 13
            }),
            json!({
                "schema_version": 7,
                "kind": "minimum_battlefield_creatures",
                "basic_land_type": null,
                "minimum_creature_count": 0
            }),
            json!({
                "schema_version": 7,
                "kind": "minimum_battlefield_creatures",
                "basic_land_type": "Swamp",
                "minimum_creature_count": 13
            }),
        ] {
            let (rec, prog, ab) = make_alt(
                "You may pay {B} rather than pay this spell's mana cost if there are thirteen or more creatures on the battlefield.",
                "plain",
                bad_cond,
                "{B}",
                mana_json(0, 0, 0, 1, 0, 0, 0),
            );
            assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
        }

        // Merciless Harlequin: freerunning (v1, kind == "freerunning")
        let (rec, prog, ab) = make_alt(
            "Freerunning {1}{B} (You may cast this spell for its freerunning cost if you dealt combat damage to a player this turn with an Assassin or commander.)",
            "freerunning",
            json!({
                "schema_version": 1,
                "kind": "freerunning",
                "basic_land_type": null
            }),
            "{1}{B}",
            mana_json(1, 0, 0, 1, 0, 0, 0),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { mana, condition },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for Freerunning");
        };
        assert_eq!(
            mana,
            ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }
        );
        assert_eq!(condition, AlternativeCastCondition::Freerunning);

        // Freerunning under kind == "plain" fails closed; Prowl stays honest fail-closed.
        let (rec, prog, ab) = make_alt(
            "Freerunning {1}{B}",
            "plain",
            json!({"schema_version": 1, "kind": "freerunning", "basic_land_type": null}),
            "{1}{B}",
            mana_json(1, 0, 0, 1, 0, 0, 0),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
        let (rec, prog, ab) = make_alt(
            "Prowl {3}{U}",
            "prowl",
            json!({"schema_version": 1, "kind": "prowl", "basic_land_type": null}),
            "{3}{U}",
            mana_json(3, 0, 1, 0, 0, 0, 0),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

        // Live Trap conditions (v5 attacking, v4 opponent-history)
        for (cond_kind, sv, expected) in [
            (
                "at_least_four_attacking_creatures",
                5,
                AlternativeCastCondition::AtLeastFourAttackingCreatures,
            ),
            (
                "at_least_three_attacking_creatures",
                5,
                AlternativeCastCondition::AtLeastThreeAttackingCreatures,
            ),
            (
                "exactly_one_attacking_creature",
                5,
                AlternativeCastCondition::ExactlyOneAttackingCreature,
            ),
            (
                "opponent_gained_life",
                4,
                AlternativeCastCondition::OpponentGainedLife,
            ),
            (
                "opponent_drew_three",
                4,
                AlternativeCastCondition::OpponentDrewThree,
            ),
            (
                "opponent_cast_three_spells",
                4,
                AlternativeCastCondition::OpponentCastThreeSpells,
            ),
            (
                "opponent_creature_arrivals",
                4,
                AlternativeCastCondition::OpponentCreatureArrivals,
            ),
            (
                "opponent_land_arrivals",
                4,
                AlternativeCastCondition::OpponentLandArrivals,
            ),
        ] {
            let (rec, prog, ab) = make_alt(
                "Trap alternate cost line.",
                "plain",
                json!({
                    "schema_version": sv,
                    "kind": cond_kind,
                    "basic_land_type": null
                }),
                "{0}",
                mana_json(0, 0, 0, 0, 0, 0, 0),
            );
            let Some(AbilityKind::CastPermission {
                permission: CastPermission::AlternativeFixedMana { condition, .. },
            }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
            else {
                panic!("expected AlternativeFixedMana for {cond_kind}");
            };
            assert_eq!(condition, expected);

            // Wrong schema_version fails closed.
            let (rec, prog, ab) = make_alt(
                "Trap alternate cost line.",
                "plain",
                json!({
                    "schema_version": sv - 1,
                    "kind": cond_kind,
                    "basic_land_type": null
                }),
                "{0}",
                mana_json(0, 0, 0, 0, 0, 0, 0),
            );
            assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
        }
    }

    #[test]
    fn flashback_life_payment_lowers_v6_and_gates_prev6() {
        let fb_line = "Flashback\u{2014}{1}{U}, Pay 3 life. (You may cast this card from your graveyard for its flashback cost. Then exile it.)";
        let text = format!("Target player draws two cards.\n{fb_line}");
        let rec = base_record("deep-analysis", &text);
        let prog = base_program("deep-analysis", &text, vec![]);
        let make_fb = |line: &str, life: Value, caps: &[&str]| {
            let start = "Target player draws two cards.\n".len() as u64;
            static_ability(
                "static:front:n2",
                "cast.cost",
                "all",
                Some(FLASHBACK_TEMPLATE_ID),
                2,
                start,
                start + line.len() as u64,
                caps,
                json!({
                    "event": "cast.cost",
                    "handler_id": FLASHBACK_HANDLER_ID,
                    "schema_version": 1,
                    "requires_complete_card_program": true,
                    "flashback": {
                        "schema_version": 1,
                        "ability_id": "ab2",
                        "line_index": 1,
                        "oracle_line": line,
                        "cost_text": "{1}{U}",
                        "mana_cost": mana_json(1, 0, 1, 0, 0, 0, 0),
                        "life_payment": life
                    }
                }),
            )
        };
        let both_caps = [FLASHBACK_CAPABILITY, FIXED_LIFE_PAYMENT_CAPABILITY];
        let ab = make_fb(fb_line, json!(3), &both_caps);

        // Positive (v6): lowers mana and life_payment
        assert_eq!(
            lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Flashback {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    },
                    life_payment: 3,
                }
            })
        );

        // Pre-v6 gate: rejects life_payment > 0 on schema v5
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 5), &ab).is_err());

        // Adjacent rejects: missing capability, zero life_payment, mismatched oracle line
        let missing_cap = make_fb(fb_line, json!(3), &[FLASHBACK_CAPABILITY]);
        assert!(
            lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &missing_cap).is_err()
        );
        let zero_life = make_fb(fb_line, json!(0), &both_caps);
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &zero_life).is_err());
        let wrong_amount = make_fb(fb_line, json!(2), &both_caps);
        assert!(
            lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &wrong_amount).is_err()
        );
    }

    #[test]
    fn library_top_action_lowers_filtered_shapes_and_rejects_adjacent() {
        let text = "You may look at the top card of your library any time.";
        let rec = base_record("top-filtered", text);
        let prog = base_program("top-filtered", text, vec![]);
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let q = |types_all: Vec<&str>,
                 types_any: Vec<&str>,
                 subtypes_all: Vec<&str>,
                 supertypes_all: Vec<&str>,
                 keywords_all: Vec<&str>,
                 excluded_types: Vec<&str>| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": excluded_types,
                "include_phased_out": false,
                "keywords_all": keywords_all,
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": subtypes_all,
                "supertypes_all": supertypes_all,
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": types_any,
                "zones": []
            })
        };
        let make_top = |lands: Vec<Value>, spells: Vec<Value>| {
            static_ability(
                "static:front:n1",
                "action.permission",
                "battlefield",
                Some("cast-library-top-public-query-v1"),
                1,
                0,
                text.len() as u64,
                &[LIBRARY_TOP_ACTION_CAPABILITY],
                json!({
                    "event": "action.permission",
                    "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                    "land_queries": lands,
                    "schema_version": 1,
                    "spell_queries": spells
                }),
            )
        };

        // Errant and Giada: keywords_any [Flash, Flying]
        let errant = make_top(
            vec![],
            vec![
                q(vec![], vec![], vec![], vec![], vec!["flash"], vec!["land"]),
                q(vec![], vec![], vec![], vec![], vec!["flying"], vec!["land"]),
            ],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            keywords_any,
            exclude_lands,
            ..
        } = &mut expected
        {
            *keywords_any = vec![Keyword::Flash, Keyword::Flying];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &errant).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );
        // Pre-v6 gate
        assert_eq!(lower_cast_permission(&ctx_v5, &errant).unwrap(), None);

        // Nalia de'Arnise: subtypes_any [cleric, rogue, warrior, wizard]
        let nalia = make_top(
            vec![],
            vec![
                q(vec![], vec![], vec!["cleric"], vec![], vec![], vec!["land"]),
                q(vec![], vec![], vec!["rogue"], vec![], vec![], vec!["land"]),
                q(
                    vec![],
                    vec![],
                    vec!["warrior"],
                    vec![],
                    vec![],
                    vec!["land"],
                ),
                q(vec![], vec![], vec!["wizard"], vec![], vec![], vec!["land"]),
            ],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            subtypes_any,
            exclude_lands,
            ..
        } = &mut expected
        {
            *subtypes_any = vec![
                "cleric".to_string(),
                "rogue".to_string(),
                "warrior".to_string(),
                "wizard".to_string(),
            ];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &nalia).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );

        // Isu the Abominable: snow lands + snow spells
        let isu = make_top(
            vec![q(
                vec!["land"],
                vec![],
                vec![],
                vec!["snow"],
                vec![],
                vec![],
            )],
            vec![q(
                vec![],
                vec![],
                vec![],
                vec!["snow"],
                vec![],
                vec!["land"],
            )],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            supertypes_all,
            allow_lands,
            ..
        } = &mut expected
        {
            *supertypes_all = vec!["snow".to_string()];
            *allow_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &isu).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );

        // Crystal Skull, Isu Spyglass: historic lands + historic spells
        let skull = make_top(
            vec![
                q(
                    vec!["artifact", "land"],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                ),
                q(
                    vec!["land"],
                    vec![],
                    vec![],
                    vec!["legendary"],
                    vec![],
                    vec![],
                ),
                q(vec!["land"], vec![], vec!["saga"], vec![], vec![], vec![]),
            ],
            vec![
                q(
                    vec!["artifact"],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec!["land"],
                ),
                q(
                    vec![],
                    vec![],
                    vec![],
                    vec!["legendary"],
                    vec![],
                    vec!["land"],
                ),
                q(vec![], vec![], vec!["saga"], vec![], vec![], vec!["land"]),
            ],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            allow_lands,
            historic,
            ..
        } = &mut expected
        {
            *allow_lands = true;
            *historic = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &skull).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );

        // Melek / Precognition Field: types_any [Instant, Sorcery]
        let melek = make_top(
            vec![],
            vec![q(
                vec![],
                vec!["instant", "sorcery"],
                vec![],
                vec![],
                vec![],
                vec!["land"],
            )],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            types_any,
            exclude_lands,
            ..
        } = &mut expected
        {
            *types_any = vec![CardType::Instant, CardType::Sorcery];
            *exclude_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &melek).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );

        // Traveling Chocobo: lands + Bird spells
        let chocobo = make_top(
            vec![q(vec!["land"], vec![], vec![], vec![], vec![], vec![])],
            vec![q(
                vec![],
                vec![],
                vec!["bird"],
                vec![],
                vec![],
                vec!["land"],
            )],
        );
        let mut expected = empty_filtered_top_of_library();
        if let TopOfLibraryFilter::Filtered {
            subtypes_all,
            allow_lands,
            ..
        } = &mut expected
        {
            *subtypes_all = vec!["bird".to_string()];
            *allow_lands = true;
        }
        assert_eq!(
            lower_cast_permission(&ctx_v6, &chocobo).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
            })
        );

        // Madame Web, Clairvoyant's captured Spider and noncreature spell queries.
        let madame_web = make_top(
            vec![],
            vec![
                q(vec![], vec![], vec!["spider"], vec![], vec![], vec!["land"]),
                q(
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec!["creature", "land"],
                ),
            ],
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &madame_web).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::NoncreatureOrSpider,
                },
            })
        );
        let mut wrong_subtype = madame_web;
        wrong_subtype.handlers[0]["spell_queries"][0]["subtypes_all"] = json!(["insect"]);
        assert!(lower_cast_permission(&ctx_v6, &wrong_subtype).is_err());

        let dup_subtype = make_top(
            vec![],
            vec![
                q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
                q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
            ],
        );
        assert!(lower_cast_permission(&ctx_v6, &dup_subtype).is_err());

        let mixed = make_top(
            vec![],
            vec![
                q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
                q(vec![], vec![], vec![], vec![], vec!["flying"], vec!["land"]),
            ],
        );
        assert!(lower_cast_permission(&ctx_v6, &mixed).is_err());

        let incomplete_historic = make_top(
            vec![
                q(
                    vec!["artifact", "land"],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                ),
                q(
                    vec!["land"],
                    vec![],
                    vec![],
                    vec!["legendary"],
                    vec![],
                    vec![],
                ),
            ],
            vec![
                q(
                    vec!["artifact"],
                    vec![],
                    vec![],
                    vec![],
                    vec![],
                    vec!["land"],
                ),
                q(
                    vec![],
                    vec![],
                    vec![],
                    vec!["legendary"],
                    vec![],
                    vec!["land"],
                ),
            ],
        );
        assert!(lower_cast_permission(&ctx_v6, &incomplete_historic).is_err());
    }

    #[test]
    fn lowers_beam_me_up_harmonize_and_offering_with_v6_gate_and_closed_keys() {
        let record = base_record("oid", "Beam me up {2}{U}");
        let program = base_program("oid", "Beam me up {2}{U}", vec![]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let beam_spec = json!({
            "schema_version": 1,
            "cost_text": "{2}{U}",
            "generic": 2,
            "colored": [["U", 1]]
        });
        let mut beam_canonical = String::new();
        write_canonical_json(&beam_spec, &mut beam_canonical).unwrap();
        let mut beam_fp = String::with_capacity(64);
        for byte in digest(&SHA256, beam_canonical.as_bytes()).as_ref() {
            let _ = write!(&mut beam_fp, "{byte:02x}");
        }
        let beam_ability = static_ability(
            "static:front:n1",
            "cast.cost",
            "graveyard",
            Some(BEAM_ME_UP_HANDLER_ID),
            1,
            0,
            18,
            &[BEAM_ME_UP_CAPABILITY],
            json!({
                "handler_id": BEAM_ME_UP_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "spec": beam_spec,
                "fingerprint": beam_fp
            }),
        );
        assert_eq!(lower_cast_permission(&ctx_v5, &beam_ability).unwrap(), None);
        assert_eq!(
            lower_cast_permission(&ctx_v6, &beam_ability).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::BeamMeUp {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    }
                }
            })
        );
        let bad_beam_fp = static_ability(
            "static:front:n1",
            "cast.cost",
            "graveyard",
            Some(BEAM_ME_UP_HANDLER_ID),
            1,
            0,
            18,
            &[BEAM_ME_UP_CAPABILITY],
            json!({
                "handler_id": BEAM_ME_UP_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "spec": beam_spec,
                "fingerprint": "0".repeat(64)
            }),
        );
        assert!(lower_cast_permission(&ctx_v6, &bad_beam_fp).is_err());

        let fixed_record = base_record("oid", "Harmonize {3}{G}");
        let fixed_program = base_program("oid", "Harmonize {3}{G}", vec![]);
        let fixed_ctx = LoweringContext::new(&fixed_record, &fixed_program, 6);
        let harmonize_fixed = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-mana-harmonize-v1"),
            1,
            0,
            16,
            &[
                HARMONIZE_FIXED_MANA_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            json!({
                "handler_id": HARMONIZE_FIXED_MANA_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "harmonize": {
                    "schema_version": 2,
                    "mana": mana_json(3, 0, 0, 0, 0, 1, 0)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx_v5, &harmonize_fixed).unwrap(),
            None
        );
        assert_eq!(
            lower_cast_permission(&fixed_ctx, &harmonize_fixed).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Harmonize {
                    mana: ManaCost {
                        generic: 3,
                        colored: [0, 0, 0, 0, 1, 0],
                    },
                    announced_x: false,
                }
            })
        );

        let x_record = base_record("oid", "Harmonize {X}{G}{G}");
        let mut x_program = base_program("oid", "Harmonize {X}{G}{G}", vec![]);
        x_program.faces[0].mana_cost = Some("{X}{G}".into());
        let x_ctx = LoweringContext::new(&x_record, &x_program, 6);
        let harmonize_x = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-announced-x-harmonize-v1"),
            1,
            0,
            19,
            &[
                HARMONIZE_ANNOUNCED_X_CAPABILITY,
                FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
                HARMONIZE_DECLARED_EFFECT_AMOUNT_CAPABILITY,
                HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
            ],
            json!({
                "handler_id": HARMONIZE_ANNOUNCED_X_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "harmonize": {
                    "schema_version": 1,
                    "mana": mana_json(0, 0, 0, 0, 0, 2, 0)
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&x_ctx, &harmonize_x).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Harmonize {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0, 0, 0, 0, 2, 0],
                    },
                    announced_x: true,
                }
            })
        );

        let mut mismatched_x = harmonize_x.clone();
        mismatched_x.handlers[0]["harmonize"]["mana"]["G"] = json!(1);
        assert!(lower_cast_permission(&x_ctx, &mismatched_x).is_err());
        assert!(lower_cast_permission(&fixed_ctx, &harmonize_x).is_err());

        let offering = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            15,
            &[OFFERING_CAPABILITY],
            json!({
                "handler_id": OFFERING_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "offering": {
                    "schema_version": 1,
                    "subtype": "goblin"
                }
            }),
        );
        assert_eq!(lower_cast_permission(&ctx_v5, &offering).unwrap(), None);
        let offering_program = base_program(&record.oracle_id, "Goblin offering", vec![offering.clone()]);
        let offering_context = LoweringContext::new(&record, &offering_program, 6)
            .with_face(&offering_program.faces[0]);
        assert!(lower_cast_permission(&ctx_v6, &offering).is_err());
        assert_eq!(
            lower_cast_permission(&offering_context, &offering).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Offering {
                    subtype: "goblin".to_string(),
                }
            })
        );
        let bad_offering = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            15,
            &[OFFERING_CAPABILITY],
            json!({
                "handler_id": OFFERING_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "offering": {
                    "schema_version": 1,
                    "subtype": "Goblin"
                }
            }),
        );
        assert!(lower_cast_permission(&ctx_v6, &bad_offering).is_err());
    }

    #[test]
    fn w6m4_disturb_parser_accepts_closed_v1_and_rejects_malformed() {
        let ab = static_ability(
            "static:Lunarch Veteran:n2",
            "cast.cost",
            "all",
            None,
            2,
            0,
            20,
            &[DISTURB_CAPABILITY_ID],
            json!({
                "handler_id": DISTURB_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "disturb": {
                    "schema_version": 1,
                    "front_face": "Lunarch Veteran",
                    "back_face": "Luminous Phantom",
                    "instance_id": "front:disturb:line:2",
                    "requirements": mana_json(1, 1, 0, 0, 0, 0, 0)
                }
            }),
        );
        let parsed = parse_disturb_spec(&ab).unwrap();
        assert_eq!(parsed.front_face, "Lunarch Veteran");
        assert_eq!(parsed.back_face, "Luminous Phantom");
        assert_eq!(parsed.instance_id, "front:disturb:line:2");
        assert_eq!(parsed.mana.generic, 1);
        assert_eq!(parsed.mana.colored, [1, 0, 0, 0, 0, 0]);

        let bad = static_ability(
            "static:Lunarch Veteran:n2",
            "cast.cost",
            "all",
            None,
            2,
            0,
            20,
            &[DISTURB_CAPABILITY_ID],
            json!({
                "handler_id": DISTURB_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "disturb": {
                    "schema_version": 1,
                    "front_face": "Lunarch Veteran",
                    "back_face": "Lunarch Veteran",
                    "instance_id": "front:disturb:line:2",
                    "requirements": mana_json(1, 1, 0, 0, 0, 0, 0)
                }
            }),
        );
        assert!(parse_disturb_spec(&bad).is_err());

        let record = base_record("0761a0e7-d443-4bab-bb15-307c83d4a6a1", "");
        let program = base_program("0761a0e7-d443-4bab-bb15-307c83d4a6a1", "", vec![]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
        assert_eq!(
            lower_cast_permission(&ctx_v6, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Disturb {
                    mana: ManaCost {
                        generic: 1,
                        colored: [1, 0, 0, 0, 0, 0],
                    },
                    front_face: "Lunarch Veteran".to_string(),
                    back_face: "Luminous Phantom".to_string(),
                    instance_id: "front:disturb:line:2".to_string(),
                },
            })
        );
    }

    #[test]
    fn w6m4_impending_parser_accepts_closed_v1_and_rejects_zero_counters() {
        let ab = static_ability(
            "static:front:n1:impending-price",
            "cast.cost",
            "stack",
            None,
            1,
            0,
            25,
            &[IMPENDING_CAPABILITY_ID],
            json!({
                "handler_id": IMPENDING_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "impending": {
                    "schema_version": 1,
                    "mana_cost": "{1}{U}{U}",
                    "time_counters": 4
                }
            }),
        );
        let parsed = parse_impending_spec(&ab).unwrap();
        assert_eq!(parsed.time_counters, 4);
        assert_eq!(parsed.mana.generic, 1);
        assert_eq!(parsed.mana.colored, [0, 2, 0, 0, 0, 0]);

        let zero = static_ability(
            "static:front:n1:impending-price",
            "cast.cost",
            "stack",
            None,
            1,
            0,
            25,
            &[IMPENDING_CAPABILITY_ID],
            json!({
                "handler_id": IMPENDING_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "impending": {
                    "schema_version": 1,
                    "mana_cost": "{1}{U}{U}",
                    "time_counters": 0
                }
            }),
        );
        assert!(parse_impending_spec(&zero).is_err());

        let record = base_record("31196f0b-33ee-4981-ac97-24226e8b405f", "");
        let program = base_program("31196f0b-33ee-4981-ac97-24226e8b405f", "", vec![]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
        assert_eq!(
            lower_cast_permission(&ctx_v6, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::Impending {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0, 2, 0, 0, 0, 0],
                    },
                    time_counters: 4,
                },
            })
        );
    }

    #[test]
    fn w6m4_evoke_hand_exile_parser_accepts_closed_v1_and_rejects_bad_hash() {
        let ab = static_ability(
            "static:front:n3",
            "cast.cost",
            "stack",
            None,
            3,
            0,
            30,
            &[
                ESCAPE_EXILE_CAPABILITY,
                EVOKE_HAND_EXILE_CAPABILITY_ID,
                EVOKE_CAPABILITY_ID,
            ],
            json!({
                "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "evoke": {
                    "schema_version": 1,
                    "ability_id": "ab3",
                    "line_index": 2,
                    "color": "B",
                    "source_line_hash": "190c253b5d786986ed6f2418680d1fa193bfca9e0f88b286fac0095819694163"
                }
            }),
        );
        let parsed = parse_evoke_hand_exile_spec(&ab).unwrap();
        assert_eq!(parsed.ability_id, "ab3");
        assert_eq!(parsed.line_index, 2);
        assert_eq!(parsed.color, ManaColor::Black);

        let bad_hash = static_ability(
            "static:front:n3",
            "cast.cost",
            "stack",
            None,
            3,
            0,
            30,
            &[
                ESCAPE_EXILE_CAPABILITY,
                EVOKE_HAND_EXILE_CAPABILITY_ID,
                EVOKE_CAPABILITY_ID,
            ],
            json!({
                "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "evoke": {
                    "schema_version": 1,
                    "ability_id": "ab3",
                    "line_index": 2,
                    "color": "B",
                    "source_line_hash": "not-a-sha256"
                }
            }),
        );
        assert!(parse_evoke_hand_exile_spec(&bad_hash).is_err());

        let bad_color = static_ability(
            "static:front:n3",
            "cast.cost",
            "stack",
            None,
            3,
            0,
            30,
            &[
                ESCAPE_EXILE_CAPABILITY,
                EVOKE_HAND_EXILE_CAPABILITY_ID,
                EVOKE_CAPABILITY_ID,
            ],
            json!({
                "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "evoke": {
                    "schema_version": 1,
                    "ability_id": "ab3",
                    "line_index": 2,
                    "color": "C",
                    "source_line_hash": "190c253b5d786986ed6f2418680d1fa193bfca9e0f88b286fac0095819694163"
                }
            }),
        );
        assert!(parse_evoke_hand_exile_spec(&bad_color).is_err());

        let id = "22222222-2222-4222-8222-222222222222";
        let oracle = "Flying\nHaste\nEvoke—Exile a black card from your hand.";
        let record = base_record(id, oracle);
        let program = base_program(id, oracle, vec![ab.clone()]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5).with_face(&program.faces[0]);
        let ctx_v6 = LoweringContext::new(&record, &program, 6).with_face(&program.faces[0]);
        let forged = ParsedEvokeHandExileSpec { color: ManaColor::Red, ..parsed };
        assert!(verify_evoke_hand_exile_source(&ctx_v6, &ab, &forged).is_err());
        assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
        assert_eq!(
            lower_cast_permission(&ctx_v6, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::EvokeHandExile {
                    mana: ZERO_MANA,
                    exile_hand_color: ManaColor::Black,
                },
            })
        );
    }

    #[test]
    fn w6m4_source_once_own_turn_parser_accepts_closed_v1_and_rejects_dup_origin() {
        let record = base_record("06bb4272-25d1-46db-8585-15f919267e1e", "");
        let program = base_program("06bb4272-25d1-46db-8585-15f919267e1e", "", vec![]);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ab = static_ability(
            "static:front:n3",
            "cast.cost",
            "battlefield",
            None,
            3,
            0,
            40,
            &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
            json!({
                "handler_id": SOURCE_ONCE_OWN_TURN_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 1,
                    "origins": ["hand", "library_top"],
                    "predicates_any": [{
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
                        "types_all": [],
                        "types_any": [],
                        "zones": []
                    }],
                    "without_mana_cost": true
                }
            }),
        );
        let parsed = parse_source_once_own_turn_spec(&ctx_v6, &ab).unwrap();
        assert_eq!(
            parsed.origins,
            vec![SourceCastOrigin::Hand, SourceCastOrigin::LibraryTop]
        );
        assert_eq!(parsed.predicates_any.len(), 1);
        assert!(parsed.without_mana_cost);

        let dup = static_ability(
            "static:front:n3",
            "cast.cost",
            "battlefield",
            None,
            3,
            0,
            40,
            &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
            json!({
                "handler_id": SOURCE_ONCE_OWN_TURN_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 1,
                    "origins": ["hand", "hand"],
                    "predicates_any": [],
                    "without_mana_cost": true
                }
            }),
        );
        assert!(parse_source_once_own_turn_spec(&ctx_v6, &dup).is_err());

        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
        assert_eq!(
            lower_cast_permission(&ctx_v6, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::SourceOnceOwnTurn {
                    origins: vec![SourceCastOrigin::Hand, SourceCastOrigin::LibraryTop],
                    predicates_any: parsed.predicates_any,
                    without_mana_cost: true,
                },
            })
        );
    }

    #[test]
    fn w6m4_fixed_battlefield_grant_parser_accepts_v1_and_v2_and_rejects_malformed() {
        let record = base_record("0b4a9a8b-5c8b-4e92-a3e8-1d0b5a4d9f11", "");
        let program = base_program("0b4a9a8b-5c8b-4e92-a3e8-1d0b5a4d9f11", "", vec![]);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v6 = LoweringContext::new(&record, &program, 6);

        let empty_pred = json!({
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
            "types_all": [],
            "types_any": [],
            "zones": []
        });

        let v1_wubrg = static_ability(
            "static:front:n1",
            "cast.cost",
            "battlefield",
            None,
            1,
            0,
            40,
            &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 1,
                    "origin": "any",
                    "mana": mana_json(0, 1, 1, 1, 1, 1, 0),
                    "predicate": empty_pred,
                    "without_mana_cost": false
                }
            }),
        );
        let parsed_v1 = parse_fixed_battlefield_grant_spec(&ctx_v6, &v1_wubrg).unwrap();
        assert_eq!(parsed_v1.origin, BattlefieldGrantOrigin::Any);
        assert_eq!(parsed_v1.mana.generic, 0);
        assert_eq!(parsed_v1.mana.colored, [1, 1, 1, 1, 1, 0]);
        assert!(!parsed_v1.without_mana_cost);
        assert_eq!(parsed_v1.turn_limited_scope, None);

        assert!(lower_cast_permission(&ctx_v5, &v1_wubrg).unwrap().is_none());
        assert_eq!(
            lower_cast_permission(&ctx_v6, &v1_wubrg).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::BattlefieldAltCostGrant {
                    mana: ManaCost {
                        generic: 0,
                        colored: [1, 1, 1, 1, 1, 0],
                    },
                    origin: BattlefieldGrantOrigin::Any,
                    predicate: parsed_v1.predicate,
                    without_mana_cost: false,
                    turn_limited_scope: None,
                },
            })
        );

        let v2_exile = static_ability(
            "static:Tlincalli Hunter:n2",
            "cast.cost",
            "battlefield",
            None,
            2,
            0,
            40,
            &[TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 2,
                    "origin": "exile",
                    "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "predicate": {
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
                        "types_all": ["creature"],
                        "types_any": [],
                        "zones": []
                    },
                    "without_mana_cost": true,
                    "turn_limited_scope": "exiled_creature"
                }
            }),
        );
        let parsed_v2 = parse_fixed_battlefield_grant_spec(&ctx_v6, &v2_exile).unwrap();
        assert_eq!(parsed_v2.origin, BattlefieldGrantOrigin::Exile);
        assert!(parsed_v2.without_mana_cost);
        assert_eq!(
            parsed_v2.turn_limited_scope,
            Some(BattlefieldGrantTurnLimitedScope::ExiledCreature)
        );
        assert_eq!(
            lower_cast_permission(&ctx_v6, &v2_exile).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::BattlefieldAltCostGrant {
                    mana: ZERO_MANA,
                    origin: BattlefieldGrantOrigin::Exile,
                    predicate: parsed_v2.predicate,
                    without_mana_cost: true,
                    turn_limited_scope: Some(BattlefieldGrantTurnLimitedScope::ExiledCreature),
                },
            })
        );

        let bad_cap = static_ability(
            "static:front:n1",
            "cast.cost",
            "battlefield",
            None,
            1,
            0,
            40,
            &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 2,
                    "origin": "exile",
                    "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "predicate": empty_pred,
                    "without_mana_cost": true,
                    "turn_limited_scope": "exiled_spell"
                }
            }),
        );
        assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_cap).is_err());

        let bad_free_nonzero = static_ability(
            "static:front:n1",
            "cast.cost",
            "battlefield",
            None,
            1,
            0,
            40,
            &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 1,
                    "origin": "hand",
                    "mana": mana_json(1, 0, 0, 0, 0, 0, 0),
                    "predicate": empty_pred,
                    "without_mana_cost": true
                }
            }),
        );
        assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_free_nonzero).is_err());

        let bad_scope = static_ability(
            "static:front:n1",
            "cast.cost",
            "battlefield",
            None,
            1,
            0,
            40,
            &[TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID],
            json!({
                "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "grant": {
                    "schema_version": 2,
                    "origin": "any",
                    "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "predicate": empty_pred,
                    "without_mana_cost": true,
                    "turn_limited_scope": "unknown_scope"
                }
            }),
        );
        assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_scope).is_err());
    }

    #[test]
    fn lowers_nonmana_buyback_schema_v5_all_cost_kinds() {
        let sac_line = "Buyback—Sacrifice three Islands. (You may sacrifice three Islands in addition to any other costs as you cast this spell. If you do, put this card into your hand as it resolves.)";
        let mut rec = base_record("0ec36301-6282-49d4-85ea-6a46708e2f60", sac_line);
        rec.name = "Walk the Aeons".to_string();
        let prog = base_program("0ec36301-6282-49d4-85ea-6a46708e2f60", sac_line, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let sac_handler = json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 5,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": sac_line,
                "kind": "buyback",
                "cost_text": "Sacrifice three Islands",
                "mana_cost": mana_json(0, 0, 0, 0, 0, 0, 0),
                "counter_count": null,
                "exile_count": null,
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "zone_change",
                    "operation": "sacrifice_one",
                    "choice_field": "sacrifice_cards",
                    "count": 3,
                    "predicate": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": "$actor",
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": true,
                        "owner": null,
                        "subtypes_all": ["island"],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    }
                }]
            }
        });
        let sac_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            sac_line.chars().count() as u64,
            &[
                BUYBACK_SACRIFICE_CAPABILITY,
                BUYBACK_NONMANA_CAPABILITY,
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            ],
            sac_handler.clone(),
        );
        let lowered = lower_cast_permission(&ctx, &sac_ab)
            .expect("Walk the Aeons buyback lowers")
            .expect("returns CastPermission");
        assert!(matches!(
            lowered,
            AbilityKind::CastPermission {
                permission: CastPermission::Buyback { mana, additional_costs }
            } if mana == ManaCost { generic: 0, colored: [0; 6] }
                && additional_costs.len() == 1
                && matches!(
                    &additional_costs[0],
                    BuybackAdditionalCost::Selected { term }
                    if term.operation == SelectedOperation::Sacrifice && term.count == 3
                )
        ));

        let missing_cap_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            sac_line.chars().count() as u64,
            &[
                BUYBACK_NONMANA_CAPABILITY,
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            ],
            sac_handler,
        );
        assert!(lower_cast_permission(&ctx, &missing_cap_ab).is_err());

        // Flowstone Flood shape: life payment + random discard
        let flood_line = "Buyback—Pay 3 life, Discard a card at random.";
        let mut flood_rec = base_record("7f77de5d-1088-42d0-8f68-5633aeab0d74", flood_line);
        flood_rec.name = "Flowstone Flood".to_string();
        let flood_prog = base_program("7f77de5d-1088-42d0-8f68-5633aeab0d74", flood_line, vec![]);
        let flood_ctx = LoweringContext::new(&flood_rec, &flood_prog, 6);
        let flood_ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            Some("fixed-public-cast-lifecycle-v1"),
            1,
            0,
            flood_line.chars().count() as u64,
            &[
                FIXED_LIFE_PAYMENT_CAPABILITY,
                BUYBACK_RANDOM_DISCARD_CAPABILITY,
                RETRACE_DISCARD_CAPABILITY,
                BUYBACK_NONMANA_CAPABILITY,
                FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            ],
            json!({
                "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 5,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": flood_line,
                    "kind": "buyback",
                    "cost_text": "Pay 3 life, Discard a card at random",
                    "mana_cost": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "counter_count": null,
                    "exile_count": null,
                    "additional_costs": [
                        { "schema_version": 1, "kind": "fixed_life_payment", "amount": 3 },
                        { "schema_version": 1, "kind": "random_discard", "count": 1 }
                    ]
                }
            }),
        );
        let flood_lowered = lower_cast_permission(&flood_ctx, &flood_ab)
            .expect("Flowstone Flood buyback lowers")
            .expect("returns CastPermission");
        assert!(matches!(
            flood_lowered,
            AbilityKind::CastPermission {
                permission: CastPermission::Buyback { additional_costs, .. }
            } if additional_costs == vec![
                BuybackAdditionalCost::LifePayment { amount: 3 },
                BuybackAdditionalCost::RandomDiscard { count: 1 },
            ]
        ));
    }

    #[test]
    fn cleave_price_accepts_targeted_and_untargeted_pairs_and_rejects_mismatches() {
        let oid = "83094dd2-b8e9-4753-a8a0-657b446def60";
        let normal_effects = vec![json!({ "op": "destroy", "card": "$target.0" })];
        let normal_target = Some(json!({
            "categories": ["permanent"],
            "combat_state": "attacking",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }));
        let cleaved_target = Some(json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"],
        }));
        let normal_fp = overload_body_fingerprint(&normal_effects, normal_target.as_ref()).unwrap();
        let cleaved_fp =
            overload_body_fingerprint(&normal_effects, cleaved_target.as_ref()).unwrap();
        let cost_schema = Some(json!({
            "cleave": {
                "schema_version": 1,
                "instance_id": "front:cleave:line:1",
                "requirements": mana_json(5, 1, 0, 0, 0, 0, 0),
                "normal_fingerprint": normal_fp,
                "cleaved_fingerprint": cleaved_fp,
            }
        }));
        let make_spell = |id: &str, effects: Vec<Value>, target_schema: Option<Value>, cs: Option<Value>| {
            AbilityIR {
                key: format!("{oid}:{id}"),
                ability_id: id.to_string(),
                face_id: Some("front".to_string()),
                event: "resolve".to_string(),
                active_zone: "stack".to_string(),
                destination: Some("graveyard".to_string()),
                trust_level: "trusted".to_string(),
                requires_arbiter: false,
                coverage: vec![],
                capability_dependencies: vec![CLEAVE_CAPABILITY.to_string()],
                effects,
                modes: vec![],
                handlers: vec![],
                target_schema,
                cost_schema: cs,
                event_condition: None,
                trigger_limit: None,
                provenance: json!({}),
            }
        };
        let n_ab = make_spell("spell:front", normal_effects.clone(), normal_target, cost_schema.clone());
        let c_ab = make_spell("spell:front:cleave", normal_effects.clone(), cleaved_target, cost_schema);
        let rec = base_record(oid, "Cleave {5}{W}");
        let prog = base_program(oid, "Cleave {5}{W}", vec![n_ab.clone(), c_ab.clone()]);
        let face = prog.faces[0].clone();
        let ctx = LoweringContext::new(&rec, &prog, 6).with_face(&face);
        let expected = ManaCost { generic: 5, colored: [1, 0, 0, 0, 0, 0] };
        assert_eq!(cleave_price(&ctx, &n_ab).unwrap(), Some(expected));
        assert_eq!(cleave_mana(&ctx, &n_ab).unwrap(), None);
        assert_eq!(cleave_mana(&ctx, &c_ab).unwrap(), Some(expected));

        // Reject pre-v6 schema.
        let v5_ctx = LoweringContext::new(&rec, &prog, 5).with_face(&face);
        assert_eq!(cleave_price(&v5_ctx, &n_ab).unwrap(), None);

        // Reject mismatched targetedness.
        let bad_c_ab = make_spell(
            "spell:front:cleave",
            normal_effects,
            None,
            c_ab.cost_schema.clone(),
        );
        let bad_prog = base_program(oid, "Cleave {5}{W}", vec![n_ab.clone(), bad_c_ab]);
        let bad_face = bad_prog.faces[0].clone();
        let bad_ctx = LoweringContext::new(&rec, &bad_prog, 6).with_face(&bad_face);
        assert!(cleave_price(&bad_ctx, &n_ab).is_err());

        // Accept untargeted pair (Path of Peril / Winged Portent / Dig Up shape).
        let u_normal = vec![json!({ "op": "draw", "count": 1, "player": "$controller" })];
        let u_cleaved = vec![json!({ "op": "draw", "count": 2, "player": "$controller" })];
        let u_nfp = overload_body_fingerprint(&u_normal, None).unwrap();
        let u_cfp = overload_body_fingerprint(&u_cleaved, None).unwrap();
        let u_cs = Some(json!({
            "cleave": {
                "schema_version": 1,
                "instance_id": "front:cleave:line:1",
                "requirements": mana_json(4, 0, 1, 0, 0, 1, 0),
                "normal_fingerprint": u_nfp,
                "cleaved_fingerprint": u_cfp,
            }
        }));
        let u_n = make_spell("spell:front", u_normal, None, u_cs.clone());
        let u_c = make_spell("spell:front:cleave", u_cleaved, None, u_cs);
        let u_prog = base_program(oid, "Cleave {4}{G}{U}", vec![u_n.clone(), u_c.clone()]);
        let u_face = u_prog.faces[0].clone();
        let u_ctx = LoweringContext::new(&rec, &u_prog, 6).with_face(&u_face);
        assert_eq!(
            cleave_mana(&u_ctx, &u_c).unwrap(),
            Some(ManaCost { generic: 4, colored: [0, 1, 0, 0, 1, 0] })
        );
    }
}
