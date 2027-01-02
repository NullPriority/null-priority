//! Authenticated single-face cast timing, lifecycle permissions, payment
//! keywords, face-down routes, intrinsic counter prohibitions, and Overload
//! alternate spell prices.
//!
//! Directly reuses `np_card_program::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/cast_permissions.py` and the closed
//! casting-keyword / lifecycle / face-down specifications in `quorune/`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
mod top_library_land;
pub mod cascade_grants;
pub mod cipher;
pub mod destination;
pub mod graveyard_graveyard_hand_ext;
pub mod impulse;
pub mod impulse_exile_phase;
pub mod next_spell;
pub mod restrictions;
pub mod static_rules;

pub mod graveyard;
pub mod targeted_graveyard;

mod fixed_alternate;
mod flash_and_flashback;
mod zones_and_exile;
mod payments_and_lifecycles;
mod alternate_costs;
mod overload_and_w6m4;

use self::flash_and_flashback::*;
use self::zones_and_exile::*;
use self::payments_and_lifecycles::*;
use self::alternate_costs::*;
use self::overload_and_w6m4::*;
pub use self::alternate_costs::lower_alt_object_cost;
pub use self::overload_and_w6m4::{cleave_mana, cleave_price, overload_body_fingerprint, overload_mana, overload_price};
use std::collections::BTreeSet;
use std::fmt::Write as _;

use crate::sha256::sha256;
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_str,
    exact_u16, exact_u32, exact_u64, is_version_one, keyword_from_name,
};
use np_lower_costs::costs::{
    checked_mana_vector, other_query_fields_are_default,
    parse_printed_mana_cost, require_matching_ordinary_cost_text,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate;
use np_card_program::artifacts::quantity::PublicCondition;

/// Callback type wrapping `continuous::conditional_flash::lower_timing`.
pub type ConditionalFlashTimingFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<PublicCondition>>;

/// Fold a singleton `subtypes_all` array into `subtypes_any` for typed Affinity queries.
/// Mirrors `np-lowering`'s `costs::fold_singleton_subtypes_all`.
fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Value> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("quantity requires a canonical object query"))?;
    let Some(subtypes_all) = map.get("subtypes_all").and_then(Value::as_array) else {
        return Ok(raw.clone());
    };
    if subtypes_all.is_empty() {
        return Ok(raw.clone());
    }
    let has_subtypes_any = map
        .get("subtypes_any")
        .and_then(Value::as_array)
        .is_some_and(|values| !values.is_empty());
    if subtypes_all.len() != 1 || has_subtypes_any {
        return Err(LoweringError::native(
            "public quantity supports a singleton required subtype or a subtype union",
        ));
    }
    let mut owned = map.clone();
    owned.insert(
        "subtypes_any".to_string(),
        Value::Array(subtypes_all.clone()),
    );
    owned.insert("subtypes_all".to_string(), Value::Array(Vec::new()));
    Ok(Value::Object(owned))
}
use np_card_program::artifacts::cast_permissions::{
    AlternativeCastCondition, BattlefieldGrantOrigin, BattlefieldGrantTurnLimitedScope,
    BuybackAdditionalCost, CastPermission, CastRestriction, ExileCastTiming, FlashCondition,
    MorphAdditionalCost, SourceCastOrigin, TopOfLibraryFilter,
};
use np_card_program::artifacts::cost::{
    ExtendedManaCost, SpecialManaSymbol, parse_special_mana_symbol,
};
use np_card_program::artifacts::object_predicate::{
    ControllerRelation, MAX_ANY_OF_BRANCHES, ObjectPredicate,
};
use np_card_program::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use np_card_program::artifacts::{AbilityKind, CardType, Keyword, ManaColor, ManaCost};
use np_card_program::permission_spec::static_permissions::{
    HANDLER_ADDITIONAL_LAND_PLAY, HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
    HANDLER_LAND_PLAY_OWN_GRAVEYARD, HANDLER_LIBRARY_TOP_VISIBILITY,
    HANDLER_OPENING_HAND_BATTLEFIELD, LandPlayScope, LibraryTopScope, LibraryTopVisibility,
    StaticActionPermission, validate_static_permission,
};
use np_game_types::object::Zone;

pub const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";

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

pub use np_lowering_input::context::exact_keys as has_exact_keys;
pub use np_lowering_input::context::is_valid_instance_id;


fn has_capability(ability: &AbilityIR, cap: &str) -> bool {
    ability.has_capability(cap)
}

/// Return the unique handler descriptor on a closed, trusted, side-effect-free ability.
pub fn closed_carrier<'a>(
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

pub fn validate_complete_card_carrier(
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
pub fn validate_ab_line<'a>(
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
pub fn verified_front_text<'a>(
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
    let digest=crate::sha256::sha256(text.as_bytes());
    let actual=digest.as_ref().iter().map(|byte|format!("{byte:02x}")).collect::<String>();
    if text.is_empty() || face.oracle_text_hash.as_deref()!=Some(actual.as_str())
        || ctx.program.oracle_source_hash!=actual
    { return Err(invalid()); }
    Ok(text)
}

pub fn verify_front_source_line(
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

pub fn char_slice(text: &str, start: usize, end: usize) -> Option<&str> {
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

pub fn source_span(ability: &AbilityIR) -> Option<(usize, usize, u64)> {
    let span = ability.provenance.get("source_span")?.as_object()?;
    let start = usize::try_from(span.get("start")?.as_u64()?).ok()?;
    let end = usize::try_from(span.get("end")?.as_u64()?).ok()?;
    let line = span.get("line")?.as_u64()?;
    Some((start, end, line))
}

/// Remove parenthetical reminder clauses and normalize surrounding whitespace.
pub fn without_parenthetical_reminder(text: &str) -> String {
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

pub use static_payment::lower as lower_static_cast_payment;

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
    lower_conditional_flash_timing: ConditionalFlashTimingFn<'_>,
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
        CONDITIONAL_FLASH_PERMISSION_HANDLER_ID => {
            lower_conditional_flash(ctx, ability, lower_conditional_flash_timing)
        }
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
                    np_lower_layouts::layouts_extra::validate_split_faces(ctx.record, ctx.program, ctx.schema_version),
                    Ok(split) if split.subfamily == np_lower_layouts::layouts_extra::SplitSubfamily::Room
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
        VARIABLE_X_DISGUISE_HANDLER_ID => crate::face_down::lower_disguise(ability),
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
            crate::face_down::lower_any_face_down_permission(ability)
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
// Cohesive unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests_core;
#[cfg(test)]
mod tests_alt_and_static;
#[cfg(test)]
mod tests_v6_and_cleave;
