//! Lower exact additional casting operands, printed mana prices, kicker,
//! repeatable multikicker add-ons, Escape lifecycles, and spell cost reductions.
//!
//! Directly reuses `np_card_program::artifacts::*` with zero mirror structs.
//! Ported from `scripts/native_pack/costs.py` and the cost-modifier path in
//! `scripts/native_pack/cast_permissions.py`.


#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub use np_lower_costs::costs::{
    additional, alternative, announced_x, energy, multikicker, reductions, sacrifice, splice,
    MULTIKICKER_COST_HANDLER, other_query_fields_are_default, parse_extended_mana_cost,
    require_matching_ordinary_cost_text,
};
pub use np_lower_costs::costs::{checked_mana_vector, parse_printed_mana_cost};

mod declared_targets;
mod opponent_limits;
pub mod optional_life_color;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_lower_cast_perms::cast_permissions::{
    ConditionalFlashTimingFn, REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, cleave_price, closed_carrier,
    has_exact_keys, is_valid_instance_id, overload_price, validate_ab_line,
    validate_complete_card_carrier, verify_front_source_line,
};
use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32,
    exact_str, exact_u16, exact_u32, is_version_one, keyword_from_name, mana_color_from_symbol,
};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::{lower_object_predicate, lower_object_predicate_ext, parse_color};
use np_lower_queries::quantities::{lower_counter_kind, lower_public_condition};

/// Callback wrapping `np-lowering`'s `awaken::verify`.
pub type VerifyAwakenFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<()>;

/// Callback wrapping `np-lowering`'s `instructions::give_control::has_paid_x_control_cohort`.
pub type PaidXControlCohortFn<'a> = &'a dyn Fn(&AbilityIR) -> bool;

/// Callback wrapping `np-lowering`'s `instructions::counters_tokens::time_travel::has_announced_time_counter_modes`.
pub type AnnouncedTimeCounterModesFn<'a> = &'a dyn Fn(&AbilityIR) -> bool;

/// Callback wrapping `np-lower-cast-perms`'s `cast_permissions::lower_alt_object_cost`.
pub type AltObjectCostFn<'a> =
    &'a dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<SelectedCost>;

/// Callback wrapping `np-lowering`'s `targets::lower_targets`.
pub type LowerTargetsFn<'a> = &'a dyn Fn(
    &LoweringContext<'_>,
    &Value,
) -> LoweringResult<Vec<np_card_program::artifacts::action_targets::TargetRequirement>>;
use np_card_program::artifacts::action_targets::{AffectedSpellController, CastPriceRule};
use np_card_program::artifacts::cost::{
    BargainCostSpec, CasualtyCostSpec, ConspireCostSpec, CostSlotId, CostSpec, EntwineCostSpec,
    EscalateCostSpec,
    EscalateKind, ExtendedManaCost, GiftCostSpec, GiftKind, KickerEntryCounterSpec,
    KickerEntryKeyword, ModeId, ModeManaPriceSpec, ObjectCost, PaidEntryCopyCostSpec,
    PaidEntryCopyKeyword, RepeatableAddon, RepeatableModeSpec, ReplicateCostSpec,
};
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, DamageHistoryFilter, MAX_ANY_OF_BRANCHES,
    ManaValueFilter, ObjectPredicate, PowerBound,
};
use np_card_program::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    TurnMetric, ZoneScope,
};
use np_card_program::artifacts::selected_cost::{
    PayerAccess, SelectedCost, SelectedOperation, SourceRelation,
};
use np_card_program::artifacts::{
    AbilityKind, CardType, CastCostModifier, Keyword, ManaColor, ManaCost,
};
use np_game_types::object::Zone;

const SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_sacrifice";
const DISCARD_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_discard";
const FIXED_DISCARD_SACRIFICE_CAPABILITY: &str = "casting.additional_cost.fixed_discard_sacrifice";
const AUTO_WHOLE_DISCARD_SACRIFICE_CAPABILITY: &str =
    "casting.additional_cost.automatic_whole_discard_sacrifice";
const EXILE_CAPABILITY: &str = "casting.additional_cost.zone_change.fixed_exile";
const RETURN_TO_OWNER_HAND_CAPABILITY: &str =
    "casting.additional_cost.zone_change.fixed_return_to_owner_hand";
const TAP_CAPABILITY: &str = "casting.additional_cost.fixed_tap";
const COLOR_TAP_CAPABILITY: &str = "casting.additional_cost.fixed_color_tap";
const FOUR_FLYING_TAP_CAPABILITY: &str = "casting.alternative_cost.white_and_four_flying_taps";
const LIFE_PAYMENT_CAPABILITY: &str = "casting.additional_cost.fixed_life_payment";
const ANNOUNCED_X_LIFE_CAPABILITY: &str = "casting.additional_cost.announced_x_life";

const SACRIFICE_COST_KIND: &str = "sacrifice";
const ZONE_CHANGE_COST_KIND: &str = "zone_change";
const TAP_COST_KIND: &str = "tap";
const TAP_ADDITIONAL_COST_KIND: &str = "fixed_tap";
const LIFE_PAYMENT_COST_KIND: &str = "fixed_life_payment";
const ANNOUNCED_X_LIFE_COST_KIND: &str = "announced_x_life";
const COUNTER_PLACEMENT_COST_KIND: &str = "counter_placement";
const FIXED_MANA_PAYMENT_COST_KIND: &str = "fixed_mana_payment";
const SACRIFICE_ONE_COST: &str = "sacrifice_one";
const DISCARD_ONE_COST: &str = "discard_one";
const EXILE_ONE_FROM_GRAVEYARD_COST: &str = "exile_one_from_graveyard";
const EXILE_ONE_FROM_HAND_COST: &str = "exile_one_from_hand";
const EXILE_ONE_FROM_BATTLEFIELD_COST: &str = "exile_one_from_battlefield";
const RETURN_ONE_TO_OWNER_HAND_COST: &str = "return_one_to_owner_hand";

const KICKER_CAPABILITY_ID: &str = "casting.kicker.fixed_mana";
const KICKER_COST_HANDLER_ID: &str = "casting.kicker.fixed-mana.v1";
mod kicker;
pub use kicker::selected_kicker;

const NONMANA_KICKER_HANDLER_ID: &str = "casting.kicker.fixed-nonmana.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";

const MULTIKICKER_CAPABILITY: &str = "casting.multikicker.fixed_mana";
const REPLICATE_CAPABILITY: &str = "casting.additional_cost.replicate_fixed_mana";
const PAID_ENTRY_COPY_CAPABILITY: &str = "casting.additional.paid_entry_copy";

const FIXED_CAST_LIFECYCLE_HANDLER_ID: &str = "casting.lifecycle.fixed-public.v1";
const FIXED_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_public";
const FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID: &str = "casting.lifecycle.fixed_zone_cast";

const FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.modifier.fixed_query";
const FIXED_SPELL_COST_REDUCTION_EVENT: &str = "cast.cost.modify";
const FIXED_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.fixed-query.v1";
const CONDITIONAL_SPELL_COST_HANDLER_ID: &str = "modification.cast-cost.public-state.v1";
const FIXED_PUBLIC_STATE_CAPABILITY: &str = "continuous.characteristics.fixed_public_state";
const CHOSEN_TYPE_CAST_COST_HANDLER_ID: &str = "modification.cast-cost.chosen-creature-type.v1";
const MINIMUM_SPELL_POWER_CAPABILITY: &str = "casting.cost.modifier.minimum_spell_power";
const CONTROLLER_EXPERIENCE_COST_CAPABILITY: &str = "casting.cost.modifier.controller_experience";

const SPELL_MANA_FLOOR_HANDLER_ID: &str = "modification.cast-cost.untapped-mana-floor.v1";
const SPELL_MANA_FLOOR_CAPABILITY: &str = "casting.cost.minimum_mana.untapped_source";

const SELF_SPELL_COST_REDUCTION_CAPABILITY_ID: &str = "casting.cost.self_public_reduction";
const SELF_SPELL_COST_REDUCTION_HANDLER_ID: &str = "modification.cast-cost.self-public.v1";
const TARGETED_SELF_REDUCTION_CAPABILITY: &str = "casting.cost.self_target_generic_reduction";
const TARGETED_FIXED_GENERIC_CAPABILITY: &str = "casting.cost.targeted_fixed_generic";
const SELF_DISTINCT_GRAVEYARD_CARD_TYPES_CAPABILITY: &str =
    "casting.cost.self_distinct_graveyard_card_types";
const PUBLIC_AGGREGATE_CAPABILITY: &str = "quantity_expression.public_characteristic_aggregate";
const DEVOTION_CAPABILITY: &str = "state_query.devotion.current";

const DECLARED_AMOUNT_CAPABILITY: &str = "quantity_expression.declared_effect_amount";


// ---------------------------------------------------------------------------
// Shared mana-cost and query helpers (reused by `cast_permissions.rs`)
// ---------------------------------------------------------------------------







pub fn is_empty_value_or_array(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => true,
        Some(Value::Array(items)) => items.is_empty(),
        _ => false,
    }
}

pub fn fold_singleton_subtypes_all(raw: &Value) -> LoweringResult<Value> {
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


mod addons;
mod modifiers;
mod modifiers_self;
mod object_costs;
mod spell_cost;

pub use addons::{
    VerifiedPaidEntryCopy, VerifiedReplicate, fixed_life_kicker, lower_escape_lifecycle,
    lower_kicker_entry, ordinary_kicker, paid_entry_copy_binding, repeatable_addon,
    replicate_addon, verified_replicate_addon,
};
#[allow(unused_imports)]
use addons::{
    VerifiedAddon, verified_repeatable_addon, verified_repeatable_addons,
    verified_repeatable_paid_entry_copy, verified_repeatable_replicate,
};
#[allow(unused_imports)]
use object_costs::{
    lower_announced_x_life_cost, lower_discard_cost, lower_exile_cost, lower_fixed_tap_cost,
    lower_life_payment_cost, lower_return_to_owner_hand_cost, lower_sacrifice_cost,
    lower_tap_cost, parse_canonical_str_list,
};
pub use spell_cost::{lower_spell_cost, per_target_mana_cost, permanent_printed_x_units};
#[allow(unused_imports)]
use modifiers_self::{
    METRIC_KEYS_PUBLIC_STATE, METRIC_KEYS_V1, METRIC_KEYS_WITH_COUNTER,
    SELF_PUBLIC_STATE_CONDITION_CAPABILITY, is_creature_only_stack_query,
    lower_cast_cost_metric, lower_self_price_rule, lower_self_public_condition,
    lower_self_public_reduction, lower_self_public_threshold_query, lower_sum_stat_reduction,
    parse_mana_value_filter, validate_mana_floor_modifier,
};
pub use modifiers::{
    bargain_cost_spec, bargain_generic_reduction, casualty_cost_spec, conspire_cost_spec,
    lower_cost_modifier, lower_first_face_down_creature_reduction,
};

#[cfg(test)]
mod tests;
