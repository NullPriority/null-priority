//! Closed V3â€“V6 self-entry replacement, counter-replacement, and intrinsic card-form counter lowering.
//!
//! Faithfully mirrors `scripts/native_pack/entry.py`, `entry_extensions.py`, and
//! `quorune/` entry descriptors directly into `np_card_program::artifacts::entry::EntryRule`.

#[allow(unused_imports)]
use np_card_program::artifacts::entry::{
    CounterReplacementConditionExt, DrawReplacementRuleExt, EntryCounterMeasureExt, EntryRuleExt,
    IntrinsicCounterTypeExt, LandCountMetricExt,
};
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
mod external_tap_state;
pub mod paid_copy;

use serde_json::{Map, Value};

use np_lowering_input::context::is_valid_instance_id;
use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_bool, exact_i32, exact_str,
    exact_u32, is_version_one, require_keys,
};
use np_lower_costs::costs::checked_mana_vector;
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_queries::quantities::{lower_counter_kind, lower_public_query};

/// Callback wrapping `np-lowering`'s `instructions::counters_tokens::placement::validate_fixed_if_below_self_entry`.
pub type ValidateFixedIfBelowFn<'a> = &'a dyn Fn(&Value, u16) -> LoweringResult<EntryRule>;

/// Callback wrapping `np-lowering`'s `instructions::counters_tokens::placement::validate_fixed_if_at_least_self_entry`.
pub type ValidateFixedIfAtLeastFn<'a> = &'a dyn Fn(&Value, u16) -> LoweringResult<EntryRule>;
use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::cost::{KickerEntryCounterSpec, KickerEntryKeyword};
use np_card_program::artifacts::entry::{
    BasicLandType, CounterReplacementCondition, DevourMultiplier, DevourQuality,
    EntryCounterEffectScope, EntryCounterRelation, EntryCounterTargetKind, EntryRule,
    ExternalEntryCounterAmount, ExternalEntryRelation, ExternalEntrySubjectQuery,
    GraveyardExileScope, IntrinsicCounterType, LandCountMetric,
};
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use np_card_program::artifacts::{ManaColor, ObjectPredicate};

const MAX_NATIVE_INT: u32 = i32::MAX as u32;
const MAX_DYNAMIC_COEFFICIENT: u32 = 10;
const MAX_DYNAMIC_OFFSET: u32 = 10;

const ENTRY_STATE_HANDLER_ID: &str = "replacement.zone.entry-state.v1";
const ENTRY_STATE_FIXED_CONDITION_HANDLER_ID: &str =
    "replacement.zone.entry-state-fixed-condition.v1";
const ENTRY_STATE_FIXED_CONDITION_CAPABILITY: &str = "zone.entry.tapped_state.fixed_condition";
const ENTRY_REVEAL_HAND_HANDLER_ID: &str = "replacement.zone.entry-reveal-hand.v1";
const ENTRY_REVEAL_HAND_CAPABILITY: &str = "zone.entry.reveal_hand_or_tapped";
const ENTRY_DESIGNATION_HANDLER_ID: &str = "replacement.zone.entry-designation.v1";
const ENTRY_COLOR_EXCLUSION_HANDLER_ID: &str = "replacement.zone.entry-color-exclusion.v2";
const ENTRY_DESIGNATION_CAPABILITY: &str = "zone.entry.public_designation";
const ENTRY_COLOR_DESIGNATION_COMPOSITION_CAPABILITY: &str =
    "zone.entry.color_designation_composition";
const ENTRY_FACTION_CAPABILITY: &str = "zone.entry.faction_designation";
const DEVOUR_ENTRY_HANDLER_ID: &str = "replacement.zone.devour-entry.v1";
const DEVOUR_ENTRY_CAPABILITY: &str = "zone.entry.devour";
const DEVOUR_ENTRY_COVERAGE: &[&str] = &["typed_devour_entry"];
const AMPLIFY_ENTRY_HANDLER_ID: &str = "replacement.zone.amplify-entry.v1";
const AMPLIFY_ENTRY_CAPABILITY: &str = "zone.entry.amplify";
const AMPLIFY_ENTRY_COVERAGE: &[&str] = &["typed_amplify_entry"];
const ENTRY_CREATURE_TYPE_OPTIONS_HANDLER_ID: &str =
    "replacement.zone.entry-creature-type-options.v3";
const ENTRY_CREATURE_TYPE_OPTIONS_CAPABILITY: &str = "zone.entry.limited_creature_type_designation";
const ENTRY_CREATURE_TYPE_COUNTER_HANDLER_ID: &str =
    "replacement.zone.entry-creature-type-counter.v4";
const ENTRY_CREATURE_TYPE_COUNTER_CAPABILITY: &str = "zone.entry.chosen_creature_type_counter";
const ENTRY_PLAYER_HANDLER_ID: &str = "replacement.zone.linked-entry-player.v2";
const ENTRY_PAIR_HANDLER_ID: &str = "replacement.zone.linked-entry-pair.v4";
const ENTRY_OPPONENT_HANDLER_ID: &str = "replacement.zone.linked-entry-opponent.v1";
const ENTRY_CONTROL_OPPONENT_HANDLER_ID: &str = "replacement.zone.entry-control-opponent.v3";
const ENTRY_CONTROL_OPPONENT_CAPABILITY: &str = "zone.entry.opponent_controller_choice";
const COUNTED_ENTRY_OPPONENT_HANDLER_ID: &str = "replacement.zone.chosen-opponent-entry-counter.v1";
const ENTRY_COPY_CAPABILITY: &str = "zone.entry.fixed_copy";
const KICKED_ENTRY_HANDLER_ID: &str = "replacement.zone.kicked-entry.v1";
const KICKED_ENTRY_CAPABILITY_ID: &str = "replacement.kicker.fixed_entry";
const KICKED_ENTRY_COVERAGE: &[&str] = &[
    "kicked_cast_fact",
    "replacement_aware_entry_counters",
    "zone_object_entry_keyword",
    "kicker",
];
const SELF_ENTRY_COUNTER_HANDLER_ID: &str = "replacement.zone.self-entry-counter.v1";
const SELF_TAPPED_COUNTER_ENTRY_V2_HANDLER_ID: &str =
    "replacement.zone.self-tapped-counter-entry.v2";
const MODULAR_COVERAGE: &[&str] = &["replacement_aware_self_entry_counter", "modular"];
const VANISHING_COVERAGE: &[&str] = &["fixed_keyword_self_entry_counter", "vanishing"];
const FADING_COVERAGE: &[&str] = &["fixed_keyword_self_entry_counter", "fading"];
const GRAFT_COVERAGE: &[&str] = &["fixed_keyword_self_entry_counter", "graft"];
const UNLEASH_COVERAGE: &[&str] = &["optional_entry_counter", "unleash"];
const COUNTER_PRODUCER_MODULAR_CAPABILITY: &str = "counter.producer.modular";
const COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY: &str =
    "counter.producer.fixed_keyword_entry";
const COUNTER_PRODUCER_OPTIONAL_SELF_ENTRY_CAPABILITY: &str =
    "counter.producer.optional_self_entry";
const BLOODTHIRST_HANDLER_ID: &str = "replacement.zone.conditional-self-entry-counter.v1";
const BLOODTHIRST_CAPABILITY_ID: &str = "counter.producer.bloodthirst";
const BLOODTHIRST_COVERAGE: &[&str] = &["conditional_self_entry_counter", "bloodthirst"];
const BLOODTHIRST_CONDITION: &str = "opponent_was_dealt_damage_this_turn";
const SUNBURST_HANDLER_ID: &str = "replacement.zone.sunburst.v1";
const SUNBURST_CAPABILITY_ID: &str = "counter.producer.sunburst";
const SUNBURST_COVERAGE: &[&str] = &["cast_mana_color_entry_counter", "sunburst"];
const MODULAR_SUNBURST_COVERAGE: &[&str] = &["replacement_aware_self_entry_counter", "modular"];
const MODULAR_SUNBURST_CAPABILITY_ID: &str = "counter.producer.modular_sunburst";
const MULTIKICKER_ENTRY_HANDLER_ID: &str = "replacement.zone.multikicker-counters.v1";
const MULTIKICKER_ENTRY_CAPABILITY_ID: &str = "replacement.multikicker.named_entry_counters";
const MULTIKICKER_ENTRY_COVERAGE: &[&str] = &["multikicker_linked_count"];
const RIOT_ENTRY_HANDLER_ID: &str = "replacement.zone.riot-entry-choice.v1";
const RIOT_CAPABILITY_ID: &str = "counter.producer.riot";
const RIOT_COVERAGE: &[&str] = &["linked_entry_counter_or_haste", "riot"];
const TRIBUTE_HANDLER_ID: &str = "replacement.zone.tribute-entry.v1";
const TRIBUTE_CAPABILITY_ID: &str = "counter.producer.tribute_entry";
const TRIBUTE_COVERAGE: &[&str] = &["tribute"];
const DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID: &str =
    "replacement.zone.dynamic-self-entry-counter.v1";
const DYNAMIC_SELF_ENTRY_CAPABILITY_ID: &str = "counter.producer.dynamic_self_entry";
const RAVENOUS_COVERAGE: &[&str] = &["ravenous"];
const RAVENOUS_CAPABILITY_ID: &str = "keyword.ravenous.entry_x_and_draw";
const OPPONENT_DISCARD_ENTRY_HANDLER: &str = "replacement.zone.opponent-discard-entry.v1";
const OPPONENT_DISCARD_ENTRY_CAPABILITY: &str = "zone.change.opponent_discard_to_battlefield";
const OPPONENT_DISCARD_ENTRY_COUNTER_CAPABILITY: &str = "counter.producer.opponent_discard_entry";
const MADNESS_REPLACEMENT_HANDLER_ID: &str = "replacement.zone.madness-discard.v1";
const MADNESS_CAPABILITY_ID: &str = "casting.madness.fixed_mana";
const MADNESS_DISCARD_CAPABILITY_ID: &str = "zone.discard.typed_cause";
const DESTINATION_REPLACEMENT_CAPABILITY: &str = "zone.change.destination_replacement";
const EXTERNAL_ENTRY_TAPPED_HANDLER_ID: &str = "replacement.zone.external-entry-tapped.v1";
const EXTERNAL_ENTRY_TAPPED_CAPABILITY: &str = "zone.entry.tapped_state.external_source";
const EXTERNAL_ENTRY_TAPPED_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "source_relation",
    "types_any",
];
const PERMANENT_CARD_TYPES: &[&str] = &[
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
];
const EXTERNAL_ENTRY_STATE_V2_HANDLER_ID: &str = "replacement.zone.external-entry-state.v2";
const EXTERNAL_ENTRY_STATE_V2_CAPABILITY: &str = "zone.entry.tapped_state.qualified_external_source";
const EXTERNAL_ENTRY_STATE_V2_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "source_relation",
    "source_tapped",
    "exclude_source",
    "subject_queries",
    "tapped",
];
const EXTERNAL_ENTRY_STATE_V2_QUERY_ALLOWED_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "commander",
    "controller",
    "exclude_ref",
    "excluded_controllers",
    "excluded_subtypes",
    "excluded_supertypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "keywords_none",
    "known_to_actor",
    "minimum_color_count",
    "numeric_characteristic",
    "owner",
    "state_predicate",
    "subtypes_all",
    "subtypes_any",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];
const KNOWN_SUPERTYPES: &[&str] = &["basic", "legendary", "snow", "world"];
const EXTERNAL_ENTRY_COUNTER_HANDLER_ID: &str = "replacement.zone.external-entry-counter.v1";
const EXTERNAL_ENTRY_DEATH_COUNT_V4_HANDLER_ID: &str =
    "replacement.zone.external-nontoken-death-count-entry-counter.v4";
const EXTERNAL_ENTRY_DEATH_COUNT_CAPABILITY: &str =
    "counter.producer.external_nontoken_controller_death_entry";
const EXTERNAL_ENTRY_NONTOKEN_CREATURE_CAPABILITY: &str =
    "counter.producer.external_nontoken_creature_entry";
const EXTERNAL_ENTRY_SUBTYPE_COUNT_V5_HANDLER_ID: &str =
    "replacement.zone.external-subtype-count-entry-counter.v5";
const EXTERNAL_ENTRY_SUBTYPE_COUNT_CAPABILITY: &str =
    "counter.producer.external_controlled_subtype_count_entry";
const EXTERNAL_ENTRY_COUNTER_CAPABILITY: &str = "counter.producer.external_additional_entry";
const EXTERNAL_ENTRY_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "entry_counter",
];
const EXTERNAL_ENTRY_COUNTER_SPEC_KEYS: &[&str] = &[
    "schema_version",
    "amount_source",
    "required_subtype",
    "excluded_subtype",
    "add_mutant",
];
const GRAVEYARD_EXILE_HANDLER_ID: &str = "replacement.zone.graveyard-exile.v1";
const GRAVEYARD_EXILE_CAPABILITY: &str = "zone.change.qualified_graveyard_exile";
const GRAVEYARD_EXILE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "subject",
    "destination",
];
const GRAVEYARD_EXILE_SUBJECT_KEYS: &[&str] = &["schema_version", "scope"];
const STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER_ID: &str =
    "replacement.zone.static-source-damage-death-exile.v1";
const STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY: &str =
    "zone.change.static_source_damage_death_exile";
const SOURCE_DAMAGE_DEATH_HISTORY_CAPABILITY: &str = "trigger.event.source_damage_death_history";
const STATIC_SOURCE_DAMAGE_DEATH_EXILE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "dealer_scope",
    "destination",
];
const NONCAST_CREATURE_ENTRY_EXILE_HANDLER_ID: &str =
    "replacement.zone.noncast-creature-entry-exile.v1";
const NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY: &str =
    "zone.entry.noncast_creature_exile_replacement";
const NONCAST_CREATURE_ENTRY_EXILE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "nontoken_only",
];
const SELF_GRAVEYARD_EXILE_HANDLER_ID: &str = "replacement.zone.self-graveyard-exile.v1";
const SELF_GRAVEYARD_EXILE_CAPABILITY: &str = "zone.change.self_graveyard_exile";
const SELF_GRAVEYARD_EXILE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
];
const COUNTER_QUANTITY_V1_HANDLER_ID: &str = "replacement.counter.quantity.v1";
const COUNTER_QUANTITY_V2_HANDLER_ID: &str = "replacement.counter.quantity.v2";
const COUNTER_OPPONENT_HALVING_HANDLER_ID: &str = "replacement.counter.opponent-halving.v1";
const COUNTER_MIXED_RECIPIENT_HANDLER_ID: &str =
    "replacement.counter.mixed-controlled-recipient-plus-one.v1";
const COUNTER_QUANTITY_CAPABILITY: &str = "counter.placement.quantity_replacement";
const COUNTER_MIXED_RECIPIENT_CAPABILITY: &str =
    "counter.placement.mixed_controlled_recipients_plus_one";
const REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: &str = "requires_complete_card_program";
const EXCLUDE_SOURCE_FIELD: &str = "exclude_counter_replacement_source";
const ONLY_SOURCE_FIELD: &str = "only_counter_replacement_source";
const INSTRUCTION_ORDER_FIELD: &str = "counter_instruction_order_version";

const ENTRY_STATE_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "source_relation",
    "subject",
    "condition",
    "instruction",
];
const ENTRY_STATE_FIXED_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "subject",
    "condition",
];
const ENTRY_STATE_FIXED_CONDITION_KEYS: &[&str] =
    &["metric", "minimum", "maximum", "tapped_when_met"];
const ENTRY_REVEAL_KEYS: &[&str] = &["handler_id", "schema_version", "event", "spec"];
const SELF_ENTRY_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "rule_id",
    "counter_name",
    "amount",
    "optional",
];
const ENTRY_DESIGNATION_KEYS: &[&str] = &["handler_id", "schema_version", "event", "designation"];
const ENTRY_COLOR_EXCLUSION_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "designation",
    "excluded_color",
];
const DEVOUR_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "devour"];
const DEVOUR_SPEC_KEYS: &[&str] = &["schema_version", "quality", "multiplier"];
const AMPLIFY_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "amplify"];
const AMPLIFY_SPEC_KEYS: &[&str] = &["schema_version", "multiplier"];
const ENTRY_CREATURE_TYPE_OPTIONS_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "designation",
    "options",
];
const ENTRY_CREATURE_TYPE_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "designation",
    "counter_name",
];
const ENVELOPE_ONLY_KEYS: &[&str] = &["handler_id", "schema_version", "event"];
const ENTRY_COPY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "copy"];
const KICKED_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "entry"];
const KICKED_ENTRY_SPEC_KEYS: &[&str] = &["schema_version", "counter_amount", "keyword"];
const BLOODTHIRST_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "condition",
    "counter_name",
    "amount",
    "rule_id",
];
const SUNBURST_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "counter_name",
    "rule_id",
];
const MULTIKICKER_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "entry"];
const MULTIKICKER_ENTRY_SPEC_KEYS: &[&str] = &["schema_version", "cost", "counter_name"];
const MULTIKICKER_COST_KEYS: &[&str] = &["schema_version", "instance_id", "requirements"];
const RIOT_ENTRY_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "counter_name",
    "amount",
    "alternative_keyword",
    "rule_id",
];
const TRIBUTE_ENTRY_KEYS: &[&str] = &["handler_id", "schema_version", "event", "amount", "link_id"];
const DYNAMIC_COUNTER_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "counter_name",
    "amount_spec",
    "rule_id",
];
const DYNAMIC_AMOUNT_KEYS: &[&str] = &[
    "value_source",
    "calculation",
    "coefficient",
    "offset",
    "minimum",
    "quantity",
];
const OPPONENT_DISCARD_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "entry_counters",
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
];
const MADNESS_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
    "madness",
];
const COUNTER_REPLACEMENT_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "condition",
    "modification",
];
const COUNTER_COND_V1_KEYS: &[&str] = &[
    "placing_player_relation",
    "target_controller_relation",
    "counter_names",
    "target_types_all",
    "effect_generated",
];
const COUNTER_COND_V2_KEYS: &[&str] = &[
    "effect_scope",
    "placing_player_relation",
    "target_controller_relation",
    "target_kinds",
    "counter_names",
    "target_types_all",
    "target_types_any",
];
const COUNTER_MOD_KEYS: &[&str] = &["multiplier", "additional"];
const INTRINSIC_DESCRIPTOR_KEYS: &[&str] =
    &["kind", "counter_name", "amount", "required_type", "rule_id"];

use np_lowering_input::context::has_exact_keys;

fn is_bounded_positive(value: u32) -> bool {
    (1..=MAX_NATIVE_INT).contains(&value)
}

fn optional_u32(value: &Value, label: &str) -> LoweringResult<Option<u32>> {
    if value.is_null() {
        Ok(None)
    } else {
        Ok(Some(exact_u32(value, label)?))
    }
}

fn optional_bool_field(
    map: &Map<String, Value>,
    key: &str,
    default: bool,
    label: &str,
) -> LoweringResult<bool> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(default),
        Some(value) => exact_bool(value, label),
    }
}

fn parse_normalized_string_list(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let raw = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array")))?;
    let mut out = Vec::with_capacity(raw.len());
    for item in raw {
        let normalized = exact_str(item, label)?
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_ascii_lowercase();
        if normalized.is_empty() || out.contains(&normalized) {
            return Err(LoweringError::native(format!(
                "{label} contains an empty or duplicate entry {normalized:?}"
            )));
        }
        out.push(normalized);
    }
    Ok(out)
}

fn validate_entry_rule(rule: EntryRule) -> LoweringResult<EntryRule> {
    rule.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(rule)
}

fn require_capabilities(ability: &AbilityIR, required: &[&str], label: &str) -> LoweringResult<()> {
    for cap in required {
        if !ability.has_capability(cap) {
            return Err(LoweringError::native(format!(
                "{label} lacks required capability {cap:?}"
            )));
        }
    }
    Ok(())
}

fn has_all_coverage(ability: &AbilityIR, required: &[&str]) -> bool {
    required.iter().all(|tag| ability.has_coverage(tag))
}

fn has_all_capabilities(ability: &AbilityIR, required: &[&str]) -> bool {
    required.iter().all(|cap| ability.has_capability(cap))
}

fn zone_change_envelope_handler<'a>(
    ability: &'a AbilityIR,
    min_version: u16,
    schema_version: u16,
) -> Option<&'a Value> {
    if schema_version < min_version
        || ability.event != "zone.change"
        || ability.active_zone != "all"
        || !ability.effects.is_empty()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.handlers.len() != 1
    {
        return None;
    }
    let handler = &ability.handlers[0];
    handler.is_object().then_some(handler)
}

fn battlefield_zone_replacement_handler<'a>(
    ability: &'a AbilityIR,
    min_version: u16,
    schema_version: u16,
) -> Option<&'a Value> {
    if schema_version < min_version
        || ability.event != "zone.change"
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.handlers.len() != 1
    {
        return None;
    }
    let handler = &ability.handlers[0];
    handler.is_object().then_some(handler)
}

fn zone_change_handler<'a>(
    ability: &'a AbilityIR,
    min_version: u16,
    schema_version: u16,
) -> Option<&'a Value> {
    if !ability.has_coverage("current_ability_fragment_required") {
        return None;
    }
    zone_change_envelope_handler(ability, min_version, schema_version)
}

fn zone_change_multi_handler<'a>(
    ability: &'a AbilityIR,
    min_version: u16,
    schema_version: u16,
    expected_len: usize,
) -> Option<&'a [Value]> {
    if schema_version < min_version
        || ability.event != "zone.change"
        || ability.active_zone != "all"
        || !ability.effects.is_empty()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.has_coverage("current_ability_fragment_required")
        || ability.handlers.len() != expected_len
        || !ability.handlers.iter().all(Value::is_object)
    {
        return None;
    }
    Some(ability.handlers.as_slice())
}

fn parse_kicker_entry_keyword(name: &str) -> LoweringResult<KickerEntryKeyword> {
    let normalized = name
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    match normalized.as_str() {
        "flying" => Ok(KickerEntryKeyword::Flying),
        "first strike" => Ok(KickerEntryKeyword::FirstStrike),
        "haste" => Ok(KickerEntryKeyword::Haste),
        "trample" => Ok(KickerEntryKeyword::Trample),
        _ => Err(LoweringError::native(format!(
            "kicked-entry keyword {name:?} is not represented natively"
        ))),
    }
}

fn lower_entry_counter_kind(
    counter_name: &str,
    schema_version: u16,
) -> LoweringResult<CounterKind> {
    let counter = lower_counter_kind(counter_name, schema_version)?;
    // `entry_extensions.py` gates non-(+1/+1, page) fixed counters on entry rules to v6+.
    if counter == CounterKind::MinusOneMinusOne && schema_version < 6 {
        return Err(LoweringError::native(
            "counter kind `-1/-1` on self-entry requires schema-v6",
        ));
    }
    Ok(counter)
}

fn parse_counter_relation(value: &Value, label: &str) -> LoweringResult<EntryCounterRelation> {
    match exact_str(value, label)? {
        "any" => Ok(EntryCounterRelation::Any),
        "source_controller" => Ok(EntryCounterRelation::SourceController),
        "opponent" => Ok(EntryCounterRelation::Opponent),
        other => Err(LoweringError::native(format!(
            "unsupported counter replacement relation {other:?}"
        ))),
    }
}

fn lower_entry_state(handler: &Value, schema_version: u16) -> LoweringResult<Option<EntryRule>> {
    let Ok(map) = has_exact_keys(handler, ENTRY_STATE_KEYS, "entry-state handler") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["source_relation"].as_str() != Some("affected_object")
    {
        return Ok(None);
    }
    let Ok(condition) = has_exact_keys(
        &map["condition"],
        &["minimum_opponents", "controlled_basic_types_any"],
        "entry-state condition",
    ) else {
        return Ok(None);
    };
    let min_opponents = match optional_u32(&condition["minimum_opponents"], "minimum_opponents") {
        Ok(value) => value,
        Err(_) => return Ok(None),
    };
    let Some(raw_types) = condition["controlled_basic_types_any"].as_array() else {
        return Ok(None);
    };
    let mut land_types = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let Some(name) = item.as_str() else {
            return Ok(None);
        };
        let Some(parsed) = BasicLandType::parse(name) else {
            return Ok(None);
        };
        land_types.push(parsed);
    }

    let Ok(instruction) = has_exact_keys(
        &map["instruction"],
        &["tapped", "optional_life"],
        "entry-state instruction",
    ) else {
        return Ok(None);
    };
    if instruction["tapped"].as_bool() != Some(true) {
        return Ok(None);
    }
    let Ok(payment) = exact_u32(&instruction["optional_life"], "optional_life") else {
        return Ok(None);
    };

    let Ok(subject) = has_exact_keys(&map["subject"], &["types_all"], "entry-state subject") else {
        return Ok(None);
    };
    let Some(subject_types) = subject["types_all"].as_array() else {
        return Ok(None);
    };

    if subject_types.is_empty() && land_types.is_empty() && payment == 0 && min_opponents.is_none()
    {
        return Ok(Some(EntryRule::Tapped));
    }
    if subject_types.len() != 1 || subject_types[0].as_str() != Some("land") {
        return Ok(None);
    }
    if land_types.is_empty() && min_opponents.is_none() && payment == 0 {
        return Ok(Some(EntryRule::Tapped));
    }
    if schema_version < 5 {
        return Ok(None);
    }
    if land_types.is_empty() && min_opponents.is_none() && is_bounded_positive(payment) {
        return Ok(Some(EntryRule::TappedUnlessLifePaid { amount: payment }));
    }
    if payment == 0
        && min_opponents.is_none()
        && land_types.len() == 2
        && land_types[0] != land_types[1]
    {
        return Ok(Some(EntryRule::TappedUnlessControlledBasicType {
            basic_land_types: [land_types[0], land_types[1]],
        }));
    }
    if schema_version >= 6 && payment == 0 {
        if min_opponents.is_none() && !land_types.is_empty() {
            return Ok(Some(validate_entry_rule(
                EntryRule::TappedUnlessControlledBasicTypes {
                    basic_land_types: land_types,
                    minimum_opponents: None,
                },
            )?));
        }
        if land_types.is_empty()
            && let Some(count) = min_opponents
        {
            return Ok(Some(validate_entry_rule(
                EntryRule::TappedUnlessControlledBasicTypes {
                    basic_land_types: Vec::new(),
                    minimum_opponents: Some(count),
                },
            )?));
        }
    }
    Ok(None)
}

fn lower_entry_state_fixed_condition(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "fixed entry-state condition")?;
    require_capabilities(
        ability,
        &[ENTRY_STATE_FIXED_CONDITION_CAPABILITY],
        "fixed entry-state condition",
    )?;
    let map = has_exact_keys(handler, ENTRY_STATE_FIXED_KEYS, "fixed entry-state handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid fixed entry-state condition version or event",
        ));
    }
    let cond = has_exact_keys(
        &map["condition"],
        ENTRY_STATE_FIXED_CONDITION_KEYS,
        "fixed entry-state condition",
    )?;
    let metric_name = exact_str(&cond["metric"], "fixed entry-state metric")?;
    let metric = LandCountMetric::parse(metric_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported fixed entry-state metric {metric_name:?}"
        ))
    })?;
    let subject = has_exact_keys(&map["subject"], &["types_all"], "fixed entry-state subject")?;
    let subject_types = parse_normalized_string_list(&subject["types_all"], "subject.types_all")?;
    let expected_subject = match metric.expected_subject_type() {
        np_card_program::artifacts::CardType::Creature => "creature",
        _ => "land",
    };
    if subject_types.as_slice() != [expected_subject] {
        return Err(LoweringError::native(format!(
            "fixed entry-state metric {metric_name:?} requires subject type {expected_subject:?}"
        )));
    }
    let minimum = optional_u32(&cond["minimum"], "fixed entry-state minimum")?;
    let maximum = optional_u32(&cond["maximum"], "fixed entry-state maximum")?;
    let tapped_when_met = exact_bool(&cond["tapped_when_met"], "tapped_when_met")?;
    validate_entry_rule(EntryRule::TappedUnlessControlledLandCount {
        metric,
        minimum,
        maximum,
        tapped_when_met,
    })
}

fn lower_entry_reveal_hand(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "reveal-hand entry replacement")?;
    require_capabilities(
        ability,
        &[ENTRY_REVEAL_HAND_CAPABILITY],
        "reveal-hand entry replacement",
    )?;
    let map = has_exact_keys(handler, ENTRY_REVEAL_KEYS, "reveal-hand entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid reveal-hand entry version or event",
        ));
    }
    let spec_map = map["spec"]
        .as_object()
        .ok_or_else(|| LoweringError::native("reveal-hand entry spec must be an object"))?;
    let version = exact_u32(&spec_map["schema_version"], "reveal spec schema_version")?;
    let unless_controls_subtype = match version {
        1 => {
            has_exact_keys(&map["spec"], &["schema_version", "query"], "reveal spec v1")?;
            false
        }
        2 => {
            has_exact_keys(
                &map["spec"],
                &["schema_version", "query", "unless_controls_subtype"],
                "reveal spec v2",
            )?;
            if !exact_bool(
                &spec_map["unless_controls_subtype"],
                "unless_controls_subtype",
            )? {
                return Err(LoweringError::native(
                    "reveal spec v2 requires unless_controls_subtype = true",
                ));
            }
            true
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported reveal-hand entry spec schema_version {version}"
            )));
        }
    };
    let query = spec_map["query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("reveal-hand entry query must be an object"))?;
    let zones = parse_normalized_string_list(
        query
            .get("zones")
            .ok_or_else(|| LoweringError::native("reveal query missing zones"))?,
        "reveal query.zones",
    )?;
    if zones.as_slice() != ["hand"]
        || query.get("owner").and_then(Value::as_str) != Some("$actor")
        || query.get("known_to_actor").and_then(Value::as_bool) != Some(true)
    {
        return Err(LoweringError::native(
            "reveal-hand entry query requires owner $actor, hand zone, and known_to_actor=true",
        ));
    }
    let subtypes_any = parse_normalized_string_list(
        query
            .get("subtypes_any")
            .ok_or_else(|| LoweringError::native("reveal query missing subtypes_any"))?,
        "reveal query.subtypes_any",
    )?;
    for (key, value) in query {
        match key.as_str() {
            "zones" | "owner" | "known_to_actor" | "subtypes_any" => {}
            "_serialization_version" => {
                let _ = exact_u32(value, "reveal query._serialization_version")?;
            }
            _ => {
                let is_default = value.is_null()
                    || value.as_bool() == Some(false)
                    || value.as_array().is_some_and(Vec::is_empty);
                if !is_default {
                    return Err(LoweringError::native(format!(
                        "reveal-hand entry query does not support non-default field {key:?}"
                    )));
                }
            }
        }
    }
    validate_entry_rule(EntryRule::TappedUnlessRevealFromHand {
        subtypes_any,
        unless_controls_subtype,
    })
}

fn lower_fixed_self_entry_counter(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<Option<EntryRule>> {
    let Ok(map) = has_exact_keys(handler, SELF_ENTRY_COUNTER_KEYS, "self-entry counter") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("614.1c")
        || map["optional"].as_bool() != Some(false)
    {
        return Ok(None);
    }
    let Ok(amount) = exact_u32(&map["amount"], "self-entry counter amount") else {
        return Ok(None);
    };
    if !is_bounded_positive(amount) {
        return Ok(None);
    }
    let Some(counter_name) = map["counter_name"].as_str() else {
        return Ok(None);
    };
    if counter_name == "+1/+1" {
        return Ok(Some(EntryRule::PlusOneCounters { amount }));
    }
    let Ok(counter) = lower_entry_counter_kind(counter_name, schema_version) else {
        return Ok(None);
    };
    Ok(Some(EntryRule::Counters { counter, amount }))
}

fn lower_self_tapped_counter_entry_v2(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<EntryRule>> {
    let map = has_exact_keys(
        handler,
        SELF_ENTRY_COUNTER_KEYS,
        "self-tapped-counter-entry.v2",
    )?;
    if exact_u32(
        &map["schema_version"],
        "self-tapped-counter-entry.v2 schema_version",
    )? != 2
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("614.1c")
        || exact_bool(&map["optional"], "self-tapped-counter-entry.v2 optional")?
    {
        return Err(LoweringError::native(
            "invalid self-tapped-counter-entry.v2 envelope",
        ));
    }
    let amount = exact_u32(&map["amount"], "self-tapped-counter-entry.v2 amount")?;
    if !is_bounded_positive(amount) {
        return Err(LoweringError::native(
            "self-tapped-counter-entry.v2 amount must be positive and bounded",
        ));
    }
    let counter_name = exact_str(
        &map["counter_name"],
        "self-tapped-counter-entry.v2 counter_name",
    )?;
    let counter = lower_entry_counter_kind(counter_name, schema_version)?;
    let tapped = validate_entry_rule(EntryRule::Tapped)?;
    let counters = validate_entry_rule(EntryRule::Counters { counter, amount })?;
    Ok(vec![tapped, counters])
}

fn lower_keyword_self_entry_counter(
    ability: &AbilityIR,
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<Option<EntryRule>> {
    if schema_version < 6 {
        return Ok(None);
    }
    let Ok(map) = has_exact_keys(handler, SELF_ENTRY_COUNTER_KEYS, "self-entry counter") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Ok(None);
    }
    let Ok(optional) = exact_bool(&map["optional"], "self-entry counter optional") else {
        return Ok(None);
    };
    let Ok(amount) = exact_u32(&map["amount"], "self-entry counter amount") else {
        return Ok(None);
    };
    if !is_bounded_positive(amount) {
        return Ok(None);
    }
    let (Some(rule_id), Some(counter_name)) =
        (map["rule_id"].as_str(), map["counter_name"].as_str())
    else {
        return Ok(None);
    };
    match (rule_id, counter_name, optional) {
        ("702.43a", "+1/+1", false)
            if has_all_coverage(ability, MODULAR_COVERAGE)
                && has_all_capabilities(
                    ability,
                    &[
                        COUNTER_QUANTITY_CAPABILITY,
                        COUNTER_PRODUCER_MODULAR_CAPABILITY,
                    ],
                ) =>
        {
            Ok(Some(EntryRule::PlusOneCounters { amount }))
        }
        ("702.63a", "time", false)
            if has_all_coverage(ability, VANISHING_COVERAGE)
                && has_all_capabilities(
                    ability,
                    &[
                        COUNTER_QUANTITY_CAPABILITY,
                        COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
                    ],
                ) =>
        {
            let counter = lower_entry_counter_kind("time", schema_version)?;
            Ok(Some(EntryRule::Counters { counter, amount }))
        }
        ("702.32a", "fade", false)
            if has_all_coverage(ability, FADING_COVERAGE)
                && has_all_capabilities(
                    ability,
                    &[
                        COUNTER_QUANTITY_CAPABILITY,
                        COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
                    ],
                ) =>
        {
            let counter = lower_entry_counter_kind("fade", schema_version)?;
            Ok(Some(EntryRule::Counters { counter, amount }))
        }
        ("702.58a", "+1/+1", false)
            if has_all_coverage(ability, GRAFT_COVERAGE)
                && has_all_capabilities(
                    ability,
                    &[
                        COUNTER_QUANTITY_CAPABILITY,
                        COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
                    ],
                ) =>
        {
            Ok(Some(EntryRule::PlusOneCounters { amount }))
        }
        ("702.98a", "+1/+1", true)
            if amount == 1
                && has_all_coverage(ability, UNLEASH_COVERAGE)
                && has_all_capabilities(
                    ability,
                    &[
                        COUNTER_QUANTITY_CAPABILITY,
                        COUNTER_PRODUCER_OPTIONAL_SELF_ENTRY_CAPABILITY,
                    ],
                ) =>
        {
            Ok(Some(validate_entry_rule(EntryRule::OptionalCounters {
                counter: CounterKind::PlusOnePlusOne,
                amount,
            })?))
        }
        _ => Ok(None),
    }
}

fn lower_entry_designation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Option<EntryRule>> {
    if ctx.schema_version < 5 {
        return Ok(None);
    }
    let Ok(map) = has_exact_keys(handler, ENTRY_DESIGNATION_KEYS, "entry designation") else {
        return Ok(None);
    };
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Ok(None);
    }
    match map["designation"].as_str() {
        Some("color") => Ok(Some(EntryRule::ChooseColor)),
        Some("creature_type") if ctx.schema_version >= 6 => {
            require_capabilities(
                ability,
                &[ENTRY_DESIGNATION_CAPABILITY],
                "creature-type entry designation",
            )?;
            Ok(Some(validate_entry_rule(EntryRule::ChooseCreatureType {
                options: Vec::new(),
                counter_per_controlled: None,
            })?))
        }
        Some("khans_dragons_faction") if ctx.schema_version >= 6 => {
            require_capabilities(
                ability,
                &[ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY],
                "siege entry designation",
            )?;
            // `ChooseSiegeMode::validate()` intentionally fails closed until executable
            // siege mode runtime wiring lands; preserve projection parity with madness.
            Ok(Some(EntryRule::ChooseSiegeMode))
        }
        Some("khans_dragons_faction") => Err(LoweringError::native(
            "siege entry designation (EntryRule::ChooseSiegeMode) requires schema-v6",
        )),
        _ => Ok(None),
    }
}

fn parse_entry_mana_color(raw: &str) -> LoweringResult<ManaColor> {
    match raw {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        _ => Err(LoweringError::native(format!(
            "unsupported entry mana color {raw:?}"
        ))),
    }
}

fn lower_entry_color_exclusion(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "color-excluding entry designation")?;
    require_capabilities(
        ability,
        &[
            ENTRY_DESIGNATION_CAPABILITY,
            ENTRY_COLOR_DESIGNATION_COMPOSITION_CAPABILITY,
        ],
        "color-excluding entry designation",
    )?;
    let map = has_exact_keys(
        handler,
        ENTRY_COLOR_EXCLUSION_KEYS,
        "entry-color-exclusion handler",
    )?;
    if exact_u32(
        &map["schema_version"],
        "entry-color-exclusion schema_version",
    )? != 2
        || map["event"].as_str() != Some("zone.change")
        || map["designation"].as_str() != Some("color")
    {
        return Err(LoweringError::native(
            "invalid entry-color-exclusion handler version, event, or designation",
        ));
    }
    let excluded = parse_entry_mana_color(exact_str(&map["excluded_color"], "excluded_color")?)?;
    validate_entry_rule(EntryRule::ChooseColorExcluding { excluded })
}

fn lower_devour_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "devour entry replacement")?;
    if !has_all_coverage(ability, DEVOUR_ENTRY_COVERAGE) {
        return Err(LoweringError::native(
            "devour entry replacement lacks required typed_devour_entry coverage",
        ));
    }
    require_capabilities(
        ability,
        &[DEVOUR_ENTRY_CAPABILITY],
        "devour entry replacement",
    )?;
    let map = has_exact_keys(handler, DEVOUR_ENTRY_KEYS, "devour entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid devour entry handler version or event",
        ));
    }
    let spec = has_exact_keys(&map["devour"], DEVOUR_SPEC_KEYS, "devour entry spec")?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "invalid devour entry spec schema_version",
        ));
    }
    let quality = match exact_str(&spec["quality"], "devour quality")? {
        "creature" => DevourQuality::Creature,
        "artifact" => DevourQuality::Artifact,
        "food" => DevourQuality::Food,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported devour quality {other:?}"
            )));
        }
    };
    let multiplier = if spec["multiplier"].as_str() == Some("devoured_count") {
        DevourMultiplier::DevouredCount
    } else {
        DevourMultiplier::Fixed(exact_u32(&spec["multiplier"], "devour multiplier")?)
    };
    validate_entry_rule(EntryRule::Devour {
        quality,
        multiplier,
    })
}

fn lower_amplify_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "amplify entry replacement")?;
    if !has_all_coverage(ability, AMPLIFY_ENTRY_COVERAGE) {
        return Err(LoweringError::native(
            "amplify entry replacement lacks required typed_amplify_entry coverage",
        ));
    }
    require_capabilities(
        ability,
        &[AMPLIFY_ENTRY_CAPABILITY],
        "amplify entry replacement",
    )?;
    let map = has_exact_keys(handler, AMPLIFY_ENTRY_KEYS, "amplify entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid amplify entry handler version or event",
        ));
    }
    let spec = has_exact_keys(&map["amplify"], AMPLIFY_SPEC_KEYS, "amplify entry spec")?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "invalid amplify entry spec schema_version",
        ));
    }
    let multiplier = exact_u32(&spec["multiplier"], "amplify multiplier")?;
    validate_entry_rule(EntryRule::Amplify { multiplier })
}

fn lower_creature_type_options(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "limited creature-type entry designation")?;
    require_capabilities(
        ability,
        &[
            ENTRY_DESIGNATION_CAPABILITY,
            ENTRY_CREATURE_TYPE_OPTIONS_CAPABILITY,
        ],
        "limited creature-type entry designation",
    )?;
    let map = has_exact_keys(
        handler,
        ENTRY_CREATURE_TYPE_OPTIONS_KEYS,
        "limited creature-type handler",
    )?;
    if exact_u32(
        &map["schema_version"],
        "limited creature-type schema_version",
    )? != 3
        || map["event"].as_str() != Some("zone.change")
        || map["designation"].as_str() != Some("creature_type")
    {
        return Err(LoweringError::native(
            "invalid limited creature-type entry descriptor",
        ));
    }
    let options = parse_normalized_string_list(&map["options"], "creature-type options")?;
    if options.is_empty() {
        return Err(LoweringError::native(
            "limited creature-type entry requires at least one option",
        ));
    }
    validate_entry_rule(EntryRule::ChooseCreatureType {
        options,
        counter_per_controlled: None,
    })
}

fn lower_creature_type_counter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "counted creature-type entry designation")?;
    require_capabilities(
        ability,
        &[ENTRY_CREATURE_TYPE_COUNTER_CAPABILITY],
        "counted creature-type entry designation",
    )?;
    let map = has_exact_keys(
        handler,
        ENTRY_CREATURE_TYPE_COUNTER_KEYS,
        "counted creature-type handler",
    )?;
    if exact_u32(
        &map["schema_version"],
        "counted creature-type schema_version",
    )? != 4
        || map["event"].as_str() != Some("zone.change")
        || map["designation"].as_str() != Some("creature_type")
    {
        return Err(LoweringError::native(
            "invalid counted creature-type entry descriptor",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "counted creature-type counter_name")?;
    let counter = lower_entry_counter_kind(counter_name, ctx.schema_version)?;
    validate_entry_rule(EntryRule::ChooseCreatureType {
        options: Vec::new(),
        counter_per_controlled: Some(counter),
    })
}

fn lower_player_choice(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    expected_version: u32,
    required_caps: &[&str],
    rule: EntryRule,
    label: &str,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, label)?;
    require_capabilities(ability, required_caps, label)?;
    let map = has_exact_keys(handler, ENVELOPE_ONLY_KEYS, label)?;
    if exact_u32(&map["schema_version"], label)? != expected_version
        || map["event"].as_str() != Some("zone.change")
    {
        return Err(LoweringError::native(format!(
            "invalid {label} version or event"
        )));
    }
    validate_entry_rule(rule)
}

fn lower_entry_copy(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "entry-copy replacement")?;
    require_capabilities(ability, &[ENTRY_COPY_CAPABILITY], "entry-copy replacement")?;
    let map = has_exact_keys(handler, ENTRY_COPY_KEYS, "entry-copy handler")?;
    if map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "entry-copy handler must handle zone.change",
        ));
    }
    let handler_version = exact_u32(&map["schema_version"], "entry-copy schema_version")?;
    let copy_map = map["copy"]
        .as_object()
        .ok_or_else(|| LoweringError::native("entry-copy descriptor must be an object"))?;
    let copy_version = exact_u32(
        copy_map
            .get("schema_version")
            .ok_or_else(|| LoweringError::native("entry-copy missing schema_version"))?,
        "copy.schema_version",
    )?;
    if copy_version != handler_version || !(1..=17).contains(&copy_version) {
        return Err(LoweringError::native(
            "entry-copy schema_version disagrees with handler envelope",
        ));
    }
    let selection = lower_object_predicate_ext(
        copy_map
            .get("selection")
            .ok_or_else(|| LoweringError::native("entry-copy missing selection"))?,
        None,
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        false,
        false,
    )?;
    let exception = copy_map.get("exception").and_then(Value::as_object);
    let remove_legendary = exception
        .and_then(|e| e.get("remove_legendary"))
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let add_supertypes = match exception.and_then(|e| e.get("add_supertypes")) {
        Some(value) if !value.is_null() => {
            parse_normalized_string_list(value, "copy.exception.add_supertypes")?
        }
        _ => Vec::new(),
    };
    let add_subtypes = match exception.and_then(|e| e.get("add_subtypes")) {
        Some(value) if !value.is_null() => {
            parse_normalized_string_list(value, "copy.exception.add_subtypes")?
        }
        _ => Vec::new(),
    };
    let add_keywords = match exception.and_then(|e| e.get("add_keywords")) {
        Some(value) if !value.is_null() => {
            let items = value.as_array().ok_or_else(|| {
                LoweringError::native("copy.exception.add_keywords must be an array")
            })?;
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                out.push(exact_str(item, "copy.exception.add_keywords[]")?.to_string());
            }
            out
        }
        _ => Vec::new(),
    };
    let name_override = match exception.and_then(|e| e.get("name")) {
        Some(value) if !value.is_null() => {
            Some(exact_str(value, "copy.exception.name")?.to_string())
        }
        _ => None,
    };
    let optional = optional_bool_field(copy_map, "optional", true, "copy.optional")?;
    let tapped = optional_bool_field(copy_map, "tapped", false, "copy.tapped")?;
    let controlled_shield = optional_bool_field(
        copy_map,
        "controlled_shield",
        false,
        "copy.controlled_shield",
    )?;
    let announced_x_counter = optional_bool_field(
        copy_map,
        "announced_x_counter",
        false,
        "copy.announced_x_counter",
    )?;
    let type_directed_counters = optional_bool_field(
        copy_map,
        "type_directed_counters",
        false,
        "copy.type_directed_counters",
    )?;

    validate_entry_rule(EntryRule::EntersAsCopy {
        schema_version: copy_version as u8,
        selection,
        optional,
        tapped,
        remove_legendary,
        add_supertypes,
        add_subtypes,
        add_keywords,
        name_override,
        controlled_shield,
        announced_x_counter,
        type_directed_counters,
    })
}

fn lower_kicked_entry(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[KICKED_ENTRY_CAPABILITY_ID],
        "kicked entry replacement",
    )?;
    let map = has_exact_keys(handler, KICKED_ENTRY_KEYS, "kicked-entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid kicked-entry handler version or event",
        ));
    }
    let entry_map = has_exact_keys(&map["entry"], KICKED_ENTRY_SPEC_KEYS, "kicked-entry spec")?;
    if !is_version_one(&entry_map["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported kicked-entry spec schema_version",
        ));
    }
    let counter_amount = exact_u32(&entry_map["counter_amount"], "kicked-entry counter_amount")?;
    if !is_bounded_positive(counter_amount) {
        return Err(LoweringError::native(
            "kicked-entry counter amount must be positive and bounded",
        ));
    }
    let keyword = if entry_map["keyword"].is_null() {
        None
    } else {
        let raw = exact_str(&entry_map["keyword"], "kicked-entry keyword")?;
        Some(parse_kicker_entry_keyword(raw)?)
    };
    let spec = KickerEntryCounterSpec {
        counter_amount,
        keyword,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(EntryRule::IfKickedCounters { spec })
}

fn parse_plus_one_or_charge(counter_name: &str, label: &str) -> LoweringResult<CounterKind> {
    match counter_name {
        "+1/+1" => Ok(CounterKind::PlusOnePlusOne),
        "charge" => Ok(CounterKind::Charge),
        other => Err(LoweringError::native(format!(
            "unsupported {label} counter kind {other:?}"
        ))),
    }
}

fn lower_bloodthirst(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[BLOODTHIRST_CAPABILITY_ID],
        "bloodthirst entry replacement",
    )?;
    let map = has_exact_keys(handler, BLOODTHIRST_KEYS, "bloodthirst handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["condition"].as_str() != Some(BLOODTHIRST_CONDITION)
        || map["counter_name"].as_str() != Some("+1/+1")
        || map["rule_id"].as_str() != Some("702.54a")
    {
        return Err(LoweringError::native(
            "invalid bloodthirst entry replacement descriptor",
        ));
    }
    let amount = exact_u32(&map["amount"], "bloodthirst amount")?;
    validate_entry_rule(EntryRule::Bloodthirst { amount })
}

fn lower_sunburst(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[SUNBURST_CAPABILITY_ID],
        "sunburst entry replacement",
    )?;
    let map = has_exact_keys(handler, SUNBURST_KEYS, "sunburst handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("702.44a")
    {
        return Err(LoweringError::native(
            "invalid sunburst entry replacement descriptor",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "sunburst counter_name")?;
    let counter = parse_plus_one_or_charge(counter_name, "sunburst")?;
    validate_entry_rule(EntryRule::Sunburst { counter })
}

fn lower_modular_sunburst(
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<Option<EntryRule>> {
    if !has_all_capabilities(
        ability,
        &[
            COUNTER_QUANTITY_CAPABILITY,
            COUNTER_PRODUCER_MODULAR_CAPABILITY,
            SUNBURST_CAPABILITY_ID,
            MODULAR_SUNBURST_CAPABILITY_ID,
        ],
    ) {
        return Ok(None);
    }
    let map = has_exact_keys(handler, SUNBURST_KEYS, "modular sunburst handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("702.44c")
    {
        return Ok(None);
    }
    let counter_name = exact_str(&map["counter_name"], "modular sunburst counter_name")?;
    if counter_name != "+1/+1" {
        return Err(LoweringError::native(format!(
            "modular sunburst requires counter kind \"+1/+1\", got {counter_name:?}"
        )));
    }
    Ok(Some(validate_entry_rule(EntryRule::Sunburst {
        counter: CounterKind::PlusOnePlusOne,
    })?))
}

fn lower_multikicker_entry(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[MULTIKICKER_ENTRY_CAPABILITY_ID],
        "multikicker entry replacement",
    )?;
    let map = has_exact_keys(handler, MULTIKICKER_ENTRY_KEYS, "multikicker-entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid multikicker-entry handler version or event",
        ));
    }
    let entry_map = has_exact_keys(
        &map["entry"],
        MULTIKICKER_ENTRY_SPEC_KEYS,
        "multikicker-entry spec",
    )?;
    if !is_version_one(&entry_map["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported multikicker-entry spec schema_version",
        ));
    }
    let cost_map = has_exact_keys(
        &entry_map["cost"],
        MULTIKICKER_COST_KEYS,
        "multikicker-entry cost",
    )?;
    if !is_version_one(&cost_map["schema_version"]) {
        return Err(LoweringError::native(
            "unsupported multikicker-entry cost schema_version",
        ));
    }
    let instance_id = exact_str(&cost_map["instance_id"], "multikicker cost instance_id")?;
    if !is_valid_instance_id(instance_id) {
        return Err(LoweringError::native(
            "invalid multikicker-entry cost instance_id",
        ));
    }
    let _ = checked_mana_vector(
        &cost_map["requirements"],
        false,
        "multikicker cost requirements",
    )?;
    let counter_name = exact_str(&entry_map["counter_name"], "multikicker counter_name")?;
    let counter = parse_plus_one_or_charge(counter_name, "multikicker")?;
    validate_entry_rule(EntryRule::IfMultikickedCounters { counter })
}

fn lower_riot_entry(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(ability, &[RIOT_CAPABILITY_ID], "riot entry choice")?;
    let map = has_exact_keys(handler, RIOT_ENTRY_KEYS, "riot entry handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["rule_id"].as_str() != Some("702.136a")
    {
        return Err(LoweringError::native(
            "invalid riot entry choice descriptor",
        ));
    }
    let counter_name = exact_str(&map["counter_name"], "riot counter_name")?
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    let alt_keyword = exact_str(&map["alternative_keyword"], "riot alternative_keyword")?
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    if counter_name != "+1/+1" || alt_keyword != "haste" {
        return Err(LoweringError::native(
            "invalid riot entry choice counter or alternative keyword",
        ));
    }
    let amount = exact_u32(&map["amount"], "riot amount")?;
    validate_entry_rule(EntryRule::Riot { amount })
}

fn lower_tribute_entry(ability: &AbilityIR, handler: &Value) -> LoweringResult<EntryRule> {
    require_capabilities(
        ability,
        &[TRIBUTE_CAPABILITY_ID],
        "tribute entry replacement",
    )?;
    let map = has_exact_keys(handler, TRIBUTE_ENTRY_KEYS, "tribute entry handler")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid tribute entry handler version or event",
        ));
    }
    let amount = exact_u32(&map["amount"], "tribute amount")?;
    let link_id = exact_str(&map["link_id"], "tribute link_id")?.to_string();
    validate_entry_rule(EntryRule::Tribute { amount, link_id })
}

fn lower_dynamic_self_entry_counter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    validate_fixed_if_below: ValidateFixedIfBelowFn<'_>,
    validate_fixed_if_at_least: ValidateFixedIfAtLeastFn<'_>,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "dynamic self-entry counter")?;
    require_capabilities(
        ability,
        &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        "dynamic self-entry counter",
    )?;
    let map = handler.as_object().ok_or_else(|| {
        LoweringError::native("dynamic self-entry counter handler must be an object")
    })?;
    if map.contains_key(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD) {
        if !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )? {
            return Err(LoweringError::native(
                "complete-card entry-counter admission must be true",
            ));
        }
        let mut allowed = DYNAMIC_COUNTER_KEYS.to_vec();
        allowed.push(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD);
        require_keys(handler, &allowed, "dynamic self-entry counter")?;
        allow_keys(handler, &allowed, "dynamic self-entry counter")?;
    } else {
        has_exact_keys(handler, DYNAMIC_COUNTER_KEYS, "dynamic self-entry counter")?;
    }
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid dynamic self-entry counter version or event",
        ));
    }
    let rule_id = exact_str(&map["rule_id"], "dynamic self-entry rule_id")?;
    if rule_id != "614.1c" && rule_id != "702.138c" {
        return Err(LoweringError::native(format!(
            "unsupported dynamic self-entry counter rule {rule_id:?}"
        )));
    }
    let counter_name = exact_str(&map["counter_name"], "dynamic self-entry counter_name")?;
    let counter = lower_entry_counter_kind(counter_name, ctx.schema_version)?;

    let spec_obj = map["amount_spec"]
        .as_object()
        .ok_or_else(|| LoweringError::native("dynamic self-entry amount_spec must be an object"))?;
    if let Some(mana_color) = spec_obj.get("mana_color") {
        let mut allowed = DYNAMIC_AMOUNT_KEYS.to_vec();
        allowed.push("mana_color");
        require_keys(&map["amount_spec"], &allowed, "dynamic amount_spec")?;
        allow_keys(&map["amount_spec"], &allowed, "dynamic amount_spec")?;
        if !mana_color.is_null() {
            use np_card_program::artifacts::entry::{
                ThresholdEntryComparison, ThresholdEntrySource,
            };
            if rule_id != "614.1c"
                || counter != CounterKind::PlusOnePlusOne
                || map.get(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD) != Some(&Value::Bool(true))
                || spec_obj["value_source"] != "mana_of_color_spent"
                || spec_obj["calculation"] != "fixed_if_at_least"
                || spec_obj["minimum"].as_u64() != Some(3)
                || spec_obj["coefficient"].as_u64() != Some(1)
                || spec_obj["offset"].as_u64() != Some(0)
                || !spec_obj["quantity"].is_null()
            {
                return Err(LoweringError::native("unsupported paid-color entry counter shape"));
            }
            let color = parse_entry_mana_color(exact_str(mana_color, "mana_color")?)?;
            return validate_entry_rule(EntryRule::ThresholdCounters {
                counter,
                amount: 1,
                source: ThresholdEntrySource::ManaOfColorSpent(color),
                minimum: 3,
                comparison: ThresholdEntryComparison::AtLeast,
            });
        }
    } else {
        has_exact_keys(
            &map["amount_spec"],
            DYNAMIC_AMOUNT_KEYS,
            "dynamic amount_spec",
        )?;
    }

    let calculation = exact_str(&spec_obj["calculation"], "dynamic counter calculation")?;
    if calculation == "fixed_if_below" {
        return validate_entry_rule(validate_fixed_if_below(handler, ctx.schema_version)?);
    }
    if calculation == "fixed_if_at_least" {
        return validate_entry_rule(validate_fixed_if_at_least(handler, ctx.schema_version)?);
    }
    if calculation != "multiply" {
        return Err(LoweringError::native(format!(
            "unsupported dynamic self-entry counter calculation {calculation:?}"
        )));
    }
    if !spec_obj["minimum"].is_null() {
        return Err(LoweringError::native(
            "multiplying dynamic entry counter amounts take no minimum",
        ));
    }
    let coefficient = exact_u32(&spec_obj["coefficient"], "dynamic counter coefficient")?;
    let offset = exact_u32(&spec_obj["offset"], "dynamic counter offset")?;
    if !(1..=MAX_DYNAMIC_COEFFICIENT).contains(&coefficient) || offset > MAX_DYNAMIC_OFFSET {
        return Err(LoweringError::native(
            "dynamic entry counter coefficient or offset is out of bounds",
        ));
    }

    let value_source = exact_str(&spec_obj["value_source"], "dynamic counter value_source")?;
    use np_card_program::artifacts::entry::EntryCounterMeasure as Measure;
    let measure = match value_source {
        "mana_colors_spent" if coefficient == 2 => Some((Measure::TwicePaidColors, None)),
        "mana_colors_spent" if counter == CounterKind::Crystal => Some((Measure::PaidColors, None)),
        "controller_life_total" => Some((Measure::ControllerLife, Some("counter.producer.current_life_self_entry"))),
        "mana_spent_total" => Some((Measure::ManaSpent, Some("casting.payment.mana_unit_counts"))),
        "max_opponent_draws" => Some((Measure::GreatestOpponentDrawCount, Some("counter.producer.public_maximum_self_entry"))),
        "max_player_creatures" => Some((Measure::GreatestCreatureCount, Some("counter.producer.public_maximum_self_entry"))),
        source => {
            let creature = match source {
                "max_controlled_power_and_graveyard" => Some(Measure::GreatestControlledOrGraveyardPower),
                "max_other_controlled_power" => Some(Measure::GreatestControlledPower),
                "other_controlled_red_and_green_counts" => Some(Measure::RedAndGreenCreatures),
                "total_other_controlled_plus_counters" => Some(Measure::ControlledPlusOneCounters),
                "total_other_controlled_toughness" => Some(Measure::ControlledToughness),
                _ => None,
            };
            creature.map(|measure| (measure, Some("counter.producer.current_creature_values_self_entry")))
        }
    };
    if let Some((measure, capability)) = measure {
        if rule_id != "614.1c" || counter != measure.counter() || offset != 0
            || coefficient != if measure == Measure::TwicePaidColors { 2 } else { 1 }
            || !spec_obj["quantity"].is_null()
        {
            return Err(LoweringError::native("unsupported entry counter measurement shape"));
        }
        if let Some(capability) = capability {
            require_capabilities(ability, &[capability], "entry counter measurement")?;
            if map.get(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD) != Some(&Value::Bool(true)) {
                return Err(LoweringError::native("entry counter measurement requires complete program"));
            }
        }
        return validate_entry_rule(EntryRule::MeasuredCounters { measure });
    }
    if value_source == "mana_colors_spent" {
        if !spec_obj["quantity"].is_null() {
            return Err(LoweringError::native(
                "mana_colors_spent dynamic entry counter cannot carry a quantity",
            ));
        }
        if coefficient != 1
            || offset != 0
            || !matches!(counter, CounterKind::PlusOnePlusOne | CounterKind::Charge)
        {
            return Err(LoweringError::native(format!(
                "unsupported dynamic self-entry counter source {value_source:?}"
            )));
        }
        return validate_entry_rule(EntryRule::Sunburst { counter });
    }
    let amount = match value_source {
        "cast_x" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "cast_x dynamic entry counter cannot carry a quantity",
                ));
            }
            AmountExpr::Captured(BoundAmountRef::AnnouncedX)
        }
        "public_query" => {
            if spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "public_query dynamic entry counter requires a quantity",
                ));
            }
            let quantity = lower_public_query(&spec_obj["quantity"], ctx.schema_version)?;
            if !matches!(
                quantity.domain,
                QueryDomain::Battlefield
                    | QueryDomain::ControllerDevotion(_)
                    | QueryDomain::ControllerHandCount
                    | QueryDomain::AttachedToSource
                    | QueryDomain::Graveyard { .. }
                    | QueryDomain::Hand {
                        scope: ZoneScope::AllPlayers,
                    }
                    | QueryDomain::TurnHistory(
                        TurnMetric::LifeGained { .. }
                            | TurnMetric::LifeLost { .. }
                            | TurnMetric::SpellsCast { .. },
                    )
            ) || quantity.predicate.power.is_some()
            {
                return Err(LoweringError::native(
                    "dynamic self-entry public query requires a stable public count",
                ));
            }
            AmountExpr::PublicQuery {
                quantity,
                read: ObjectRead::Current,
            }
        }
        "controller_life_gained" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "controller_life_gained dynamic entry counter cannot carry a quantity",
                ));
            }
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                        scope: ZoneScope::Controller,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        }
        "opponents_life_lost" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "opponents_life_lost dynamic entry counter cannot carry a quantity",
                ));
            }
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                        scope: ZoneScope::Opponent,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        }
        "other_spells_cast" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "other_spells_cast dynamic entry counter cannot carry a quantity",
                ));
            }
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                        scope: ZoneScope::AllPlayers,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        }
        "creatures_died" => {
            if !spec_obj["quantity"].is_null() {
                return Err(LoweringError::native(
                    "creatures_died dynamic entry counter cannot carry a quantity",
                ));
            }
            // All-players scope per `quorune/entry_counters.py:184` (`len(events["creature_died"])`).
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                        scope: ZoneScope::AllPlayers,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported dynamic self-entry counter source {other:?}"
            )));
        }
    };

    validate_entry_rule(EntryRule::DynamicCounters {
        counter,
        amount,
        coefficient,
        offset,
    })
}

fn lower_opponent_discard_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "opponent-discard entry replacement")?;
    let map = has_exact_keys(handler, OPPONENT_DISCARD_KEYS, "opponent-discard entry")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )?
    {
        return Err(LoweringError::native(
            "invalid opponent-discard entry descriptor",
        ));
    }
    let entry_counters = exact_u32(&map["entry_counters"], "opponent-discard entry_counters")?;
    if !matches!(entry_counters, 0 | 2) {
        return Err(LoweringError::native(
            "opponent-discard entry accepts only 0 or 2 +1/+1 counters",
        ));
    }
    require_capabilities(
        ability,
        &[
            OPPONENT_DISCARD_ENTRY_CAPABILITY,
            DESTINATION_REPLACEMENT_CAPABILITY,
        ],
        "opponent-discard entry replacement",
    )?;
    if entry_counters != 0 {
        require_capabilities(
            ability,
            &[OPPONENT_DISCARD_ENTRY_COUNTER_CAPABILITY],
            "opponent-discard entry replacement",
        )?;
    }
    Ok(EntryRule::OpponentDiscardToBattlefield { entry_counters })
}

fn lower_madness_discard(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "madness discard replacement")?;
    require_capabilities(
        ability,
        &[
            MADNESS_CAPABILITY_ID,
            MADNESS_DISCARD_CAPABILITY_ID,
            DESTINATION_REPLACEMENT_CAPABILITY,
        ],
        "madness discard replacement",
    )?;
    let map = has_exact_keys(handler, MADNESS_KEYS, "madness discard handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )?
    {
        return Err(LoweringError::native(
            "invalid madness discard replacement descriptor",
        ));
    }
    let spec = map["madness"]
        .as_object()
        .ok_or_else(|| LoweringError::native("madness discard descriptor must be an object"))?;
    if spec.get("kind").and_then(Value::as_str) != Some("madness") {
        return Err(LoweringError::native(
            "madness discard handler requires a madness lifecycle",
        ));
    }
    if spec
        .get("additional_costs")
        .and_then(Value::as_array)
        .is_some_and(|costs| !costs.is_empty())
    {
        return Err(LoweringError::native(
            "only ordinary fixed-mana Madness is representable natively",
        ));
    }
    let mana_val = spec.get("mana_cost").ok_or_else(|| {
        LoweringError::native("only ordinary fixed-mana Madness is representable natively")
    })?;
    if mana_val.is_null() {
        return Err(LoweringError::native(
            "only ordinary fixed-mana Madness is representable natively",
        ));
    }
    let mana = checked_mana_vector(mana_val, true, "madness mana_cost")?;
    Ok(EntryRule::MadnessDiscard { mana })
}

fn lower_counter_names_list(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<Vec<CounterKind>> {
    let raw = value
        .as_array()
        .ok_or_else(|| LoweringError::native("counter_names must be an array"))?;
    let mut out = Vec::with_capacity(raw.len());
    for item in raw {
        let name = exact_str(item, "counter_names[]")?;
        let kind = lower_counter_kind(name, schema_version)?;
        if out.contains(&kind) {
            return Err(LoweringError::native(format!(
                "duplicate counter kind {name:?} in counter replacement"
            )));
        }
        out.push(kind);
    }
    Ok(out)
}

fn lower_counter_quantity_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "counter quantity replacement v1")?;
    require_capabilities(
        ability,
        &[COUNTER_QUANTITY_CAPABILITY],
        "counter quantity replacement v1",
    )?;
    let map = has_exact_keys(handler, COUNTER_REPLACEMENT_KEYS, "counter replacement v1")?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("counter.place") {
        return Err(LoweringError::native(
            "invalid counter quantity replacement v1 version or event",
        ));
    }
    let cond = has_exact_keys(
        &map["condition"],
        COUNTER_COND_V1_KEYS,
        "counter replacement v1 condition",
    )?;
    if !exact_bool(&cond["effect_generated"], "condition.effect_generated")? {
        return Err(LoweringError::native(
            "counter replacement v1 requires effect_generated = true",
        ));
    }
    let modif = has_exact_keys(
        &map["modification"],
        COUNTER_MOD_KEYS,
        "counter replacement v1 modification",
    )?;
    validate_entry_rule(EntryRule::ModifiesEntryCounters {
        condition: CounterReplacementCondition {
            effect_scope: EntryCounterEffectScope::EffectOnly,
            placing_player_relation: parse_counter_relation(
                &cond["placing_player_relation"],
                "condition.placing_player_relation",
            )?,
            target_controller_relation: parse_counter_relation(
                &cond["target_controller_relation"],
                "condition.target_controller_relation",
            )?,
            target_kinds: vec![EntryCounterTargetKind::Permanent],
            counter_names: lower_counter_names_list(&cond["counter_names"], ctx.schema_version)?,
            target_types_all: parse_normalized_string_list(
                &cond["target_types_all"],
                "condition.target_types_all",
            )?,
            target_types_any: Vec::new(),
            exclude_source: false,
            only_source: false,
            instruction_order_version: None,
        },
        multiplier: exact_u32(&modif["multiplier"], "modification.multiplier")?,
        additional: exact_i32(&modif["additional"], "modification.additional")?,
        halve_round_down: false,
    })
}

fn lower_counter_quantity_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "counter quantity replacement v2")?;
    require_capabilities(
        ability,
        &[COUNTER_QUANTITY_CAPABILITY],
        "counter quantity replacement v2",
    )?;
    let map = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("counter replacement v2 must be an object"))?;
    let mut allowed = COUNTER_REPLACEMENT_KEYS.to_vec();
    for flag in [
        INSTRUCTION_ORDER_FIELD,
        EXCLUDE_SOURCE_FIELD,
        ONLY_SOURCE_FIELD,
    ] {
        if map.contains_key(flag) {
            allowed.push(flag);
        }
    }
    require_keys(handler, &allowed, "counter replacement v2")?;
    allow_keys(handler, &allowed, "counter replacement v2")?;
    if exact_u32(
        &map["schema_version"],
        "counter replacement v2 schema_version",
    )? != 2
        || map["event"].as_str() != Some("counter.place")
    {
        return Err(LoweringError::native(
            "invalid counter quantity replacement v2 version or event",
        ));
    }
    let cond = has_exact_keys(
        &map["condition"],
        COUNTER_COND_V2_KEYS,
        "counter replacement v2 condition",
    )?;
    let effect_scope = match exact_str(&cond["effect_scope"], "condition.effect_scope")? {
        "any" => EntryCounterEffectScope::Any,
        "effect_only" => EntryCounterEffectScope::EffectOnly,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported counter replacement effect_scope {other:?}"
            )));
        }
    };
    let raw_kinds = parse_normalized_string_list(&cond["target_kinds"], "condition.target_kinds")?;
    let mut target_kinds = Vec::with_capacity(raw_kinds.len());
    for kind in raw_kinds {
        target_kinds.push(match kind.as_str() {
            "permanent" => EntryCounterTargetKind::Permanent,
            "player" => EntryCounterTargetKind::Player,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported counter replacement target_kind {other:?}"
                )));
            }
        });
    }
    let instruction_order_version = map
        .get(INSTRUCTION_ORDER_FIELD)
        .map(|val| exact_u32(val, INSTRUCTION_ORDER_FIELD))
        .transpose()?;
    let exclude_source = map
        .get(EXCLUDE_SOURCE_FIELD)
        .map(|val| exact_bool(val, EXCLUDE_SOURCE_FIELD))
        .transpose()?
        .unwrap_or(false);
    let only_source = map
        .get(ONLY_SOURCE_FIELD)
        .map(|val| exact_bool(val, ONLY_SOURCE_FIELD))
        .transpose()?
        .unwrap_or(false);
    let modif = has_exact_keys(
        &map["modification"],
        COUNTER_MOD_KEYS,
        "counter replacement v2 modification",
    )?;
    validate_entry_rule(EntryRule::ModifiesEntryCounters {
        condition: CounterReplacementCondition {
            effect_scope,
            placing_player_relation: parse_counter_relation(
                &cond["placing_player_relation"],
                "condition.placing_player_relation",
            )?,
            target_controller_relation: parse_counter_relation(
                &cond["target_controller_relation"],
                "condition.target_controller_relation",
            )?,
            target_kinds,
            counter_names: lower_counter_names_list(&cond["counter_names"], ctx.schema_version)?,
            target_types_all: parse_normalized_string_list(
                &cond["target_types_all"],
                "condition.target_types_all",
            )?,
            target_types_any: parse_normalized_string_list(
                &cond["target_types_any"],
                "condition.target_types_any",
            )?,
            exclude_source,
            only_source,
            instruction_order_version,
        },
        multiplier: exact_u32(&modif["multiplier"], "modification.multiplier")?,
        additional: exact_i32(&modif["additional"], "modification.additional")?,
        halve_round_down: false,
    })
}

/// Lower a closed V6 `counter.place` quantity replacement (Hardened Scales, Doubling Season,
/// Vorinclex, Ozolith-style modifiers) into `AbilityKind::Entry { rule: ModifiesEntryCounters }`.
pub fn lower_counter_replacement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6
        || ability.event != "counter.place"
        || ability.active_zone != "battlefield"
        || !ability.effects.is_empty()
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let handler = &ability.handlers[0];
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    let rule = match handler_id {
        COUNTER_QUANTITY_V1_HANDLER_ID => lower_counter_quantity_v1(ctx, ability, handler)?,
        COUNTER_QUANTITY_V2_HANDLER_ID => lower_counter_quantity_v2(ctx, ability, handler)?,
        COUNTER_OPPONENT_HALVING_HANDLER_ID => {
            require_capabilities(
                ability,
                &[COUNTER_QUANTITY_CAPABILITY],
                "opponent counter halving replacement",
            )?;
            let map = has_exact_keys(handler, ENVELOPE_ONLY_KEYS, "opponent counter halving")?;
            if !is_version_one(&map["schema_version"])
                || map["event"].as_str() != Some("counter.place")
            {
                return Err(LoweringError::native(
                    "invalid opponent counter halving version or event",
                ));
            }
            validate_entry_rule(EntryRule::ModifiesEntryCounters {
                condition: CounterReplacementCondition {
                    effect_scope: EntryCounterEffectScope::Any,
                    placing_player_relation: EntryCounterRelation::Opponent,
                    target_controller_relation: EntryCounterRelation::Any,
                    target_kinds: vec![
                        EntryCounterTargetKind::Permanent,
                        EntryCounterTargetKind::Player,
                    ],
                    counter_names: Vec::new(),
                    target_types_all: Vec::new(),
                    target_types_any: Vec::new(),
                    exclude_source: false,
                    only_source: false,
                    instruction_order_version: None,
                },
                multiplier: 1,
                additional: 0,
                halve_round_down: true,
            })?
        }
        COUNTER_MIXED_RECIPIENT_HANDLER_ID => {
            require_capabilities(
                ability,
                &[COUNTER_MIXED_RECIPIENT_CAPABILITY],
                "mixed-recipient counter replacement",
            )?;
            let map = has_exact_keys(handler, ENVELOPE_ONLY_KEYS, "mixed-recipient replacement")?;
            if !is_version_one(&map["schema_version"])
                || map["event"].as_str() != Some("counter.place")
            {
                return Err(LoweringError::native(
                    "invalid mixed-recipient counter replacement version or event",
                ));
            }
            validate_entry_rule(EntryRule::ModifiesEntryCounters {
                condition: CounterReplacementCondition {
                    effect_scope: EntryCounterEffectScope::Any,
                    placing_player_relation: EntryCounterRelation::SourceController,
                    target_controller_relation: EntryCounterRelation::SourceController,
                    target_kinds: vec![
                        EntryCounterTargetKind::Permanent,
                        EntryCounterTargetKind::Player,
                    ],
                    counter_names: Vec::new(),
                    target_types_all: Vec::new(),
                    target_types_any: vec!["creature".into(), "planeswalker".into()],
                    exclude_source: false,
                    only_source: false,
                    instruction_order_version: None,
                },
                multiplier: 1,
                additional: 1,
                halve_round_down: false,
            })?
        }
        _ => return Ok(None),
    };
    Ok(Some(AbilityKind::Entry { rule }))
}

/// Lower a closed V3â€“V6 `zone.change` self-entry replacement ability into `AbilityKind::Entry`.
pub fn lower_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    validate_fixed_if_below: ValidateFixedIfBelowFn<'_>,
    validate_fixed_if_at_least: ValidateFixedIfAtLeastFn<'_>,
) -> LoweringResult<Option<AbilityKind>> {
    if let Some(binding) = crate::chosen_entry_type::lower(ctx, ability, true)? {
        return Ok(Some(binding));
    }
    let Some(handler) = zone_change_handler(ability, 3, ctx.schema_version) else {
        let Some(handler) = zone_change_envelope_handler(ability, 6, ctx.schema_version) else {
            return Ok(None);
        };
        let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
            return Ok(None);
        };
        let rule = match handler_id {
            KICKED_ENTRY_HANDLER_ID if has_all_coverage(ability, KICKED_ENTRY_COVERAGE) => {
                Some(lower_kicked_entry(ability, handler)?)
            }
            SELF_ENTRY_COUNTER_HANDLER_ID => {
                lower_keyword_self_entry_counter(ability, handler, ctx.schema_version)?
            }
            BLOODTHIRST_HANDLER_ID if has_all_coverage(ability, BLOODTHIRST_COVERAGE) => {
                Some(lower_bloodthirst(ability, handler)?)
            }
            SUNBURST_HANDLER_ID if has_all_coverage(ability, SUNBURST_COVERAGE) => {
                Some(lower_sunburst(ability, handler)?)
            }
            SUNBURST_HANDLER_ID if has_all_coverage(ability, MODULAR_SUNBURST_COVERAGE) => {
                lower_modular_sunburst(ability, handler)?
            }
            MULTIKICKER_ENTRY_HANDLER_ID
                if has_all_coverage(ability, MULTIKICKER_ENTRY_COVERAGE) =>
            {
                Some(lower_multikicker_entry(ability, handler)?)
            }
            RIOT_ENTRY_HANDLER_ID if has_all_coverage(ability, RIOT_COVERAGE) => {
                Some(lower_riot_entry(ability, handler)?)
            }
            TRIBUTE_HANDLER_ID if has_all_coverage(ability, TRIBUTE_COVERAGE) => {
                Some(lower_tribute_entry(ability, handler)?)
            }
            DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID
                if has_all_coverage(ability, RAVENOUS_COVERAGE)
                    && has_all_capabilities(
                        ability,
                        &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID, RAVENOUS_CAPABILITY_ID],
                    ) =>
            {
                match lower_dynamic_self_entry_counter(
                    ctx,
                    ability,
                    handler,
                    validate_fixed_if_below,
                    validate_fixed_if_at_least,
                )? {
                    rule @ EntryRule::DynamicCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        coefficient: 1,
                        offset: 0,
                    } => Some(rule),
                    _ => None,
                }
            }
            np_lower_layouts::saga::READ_AHEAD_HANDLER_ID => {
                Some(np_lower_layouts::saga::read_ahead::lower_read_ahead_entry_rule(
                    handler,
                    ctx.schema_version,
                )?)
            }
            _ => None,
        };
        return Ok(rule.map(|rule| AbilityKind::Entry { rule }));
    };
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };

    let rule = match handler_id {
        ENTRY_STATE_HANDLER_ID => lower_entry_state(handler, ctx.schema_version)?,
        SELF_ENTRY_COUNTER_HANDLER_ID => {
            lower_fixed_self_entry_counter(handler, ctx.schema_version)?
        }
        "replacement.zone.initial_day.v1" => {
            require_capabilities(ability, &["card_form.initial_day_as_enters"], "initial day")?;
            let map = has_exact_keys(handler, ENVELOPE_ONLY_KEYS, "initial day entry")?;
            if ctx.schema_version != 6 || ability.active_zone != "all"
                || !is_version_one(&map["schema_version"]) || map["event"] != "zone.change"
            {
                return Err(LoweringError::native("initial day requires the exact entering card"));
            }
            Some(EntryRule::InitialDay)
        }
        ENTRY_DESIGNATION_HANDLER_ID => lower_entry_designation(ctx, ability, handler)?,
        _ if ctx.schema_version < 6 => None,
        np_lower_layouts::saga::READ_AHEAD_HANDLER_ID => {
            Some(np_lower_layouts::saga::read_ahead::lower_read_ahead_entry_rule(
                handler,
                ctx.schema_version,
            )?)
        }
        "replacement.zone.keyword-counter-entry-choice.v1" => {
            use np_card_program::artifacts::instruction::CounterKeyword;
            let map = has_exact_keys(handler,
                &["handler_id", "schema_version", "rule_id", "event", "counter_names"],
                "keyword counter entry choice")?;
            if !is_version_one(&map["schema_version"]) || map["event"] != "zone.change"
                || map["rule_id"] != "122.1b"
            {
                return Err(LoweringError::native("invalid keyword counter choice descriptor"));
            }
            let names = map["counter_names"].as_array()
                .filter(|names| names.len() == 2)
                .ok_or_else(|| LoweringError::native("expected exactly two counter keywords"))?;
            require_capabilities(ability, &[
                "counter.characteristic.keyword", "counter.placement.quantity_replacement",
                "counter.producer.fixed_keyword_entry_choice",
            ], "keyword counter entry choice")?;
            let parse = |name: &Value| {
                let keyword = exact_str(name, "entry counter keyword")?;
                let required: &[&str] = match keyword {
                    "reach" => &["combat.block.reach"],
                    "vigilance" => &["combat.attack.vigilance"],
                    "menace" => &["combat.block.menace"],
                    "trample" => &["combat.damage.assignment.trample"],
                    "flying" => &["combat.block.flying"],
                    "first strike" => &["combat.damage.participation.strike_steps"],
                    "deathtouch" => &["combat.damage.assignment.deathtouch", "damage.result.deathtouch"],
                    "lifelink" => &["damage.result.lifelink"],
                    "hexproof" => &["target.protection.hexproof_permanent"],
                    _ => return Err(LoweringError::native("unsupported entry counter keyword")),
                };
                require_capabilities(ability, required, "entry counter keyword")?;
                CounterKeyword::from_name(keyword)
                    .ok_or_else(|| LoweringError::native("invalid entry counter keyword"))
            };
            Some(validate_entry_rule(EntryRule::KeywordCounterChoice {
                options: [parse(&names[0])?, parse(&names[1])?],
            })?)
        }
        ENTRY_COLOR_EXCLUSION_HANDLER_ID => {
            Some(lower_entry_color_exclusion(ctx, ability, handler)?)
        }
        "replacement.zone.entry-basic-land-sacrifice.v1" => {
            require_capabilities(ability, &["zone.change.destination_replacement",
                "zone.entry.sacrifice_basic_subtype_or_graveyard"], "land entry sacrifice")?;
            let mut keys = vec!["handler_id", "event", "schema_version", "subtype"];
            if handler.get("requires_untapped").is_some() {
                keys.push("requires_untapped");
            }
            let map = has_exact_keys(handler, &keys, "land entry sacrifice")?;
            let subtype = BasicLandType::parse(exact_str(&map["subtype"], "land subtype")?)
                .ok_or_else(|| LoweringError::native("invalid required land subtype"))?;
            if !is_version_one(&map["schema_version"]) || map["event"] != "zone.change" {
                return Err(LoweringError::native("invalid entry sacrifice version or event"));
            }
            let untapped = match map.get("requires_untapped") {
                None => false,
                Some(Value::Bool(true)) => true,
                _ => return Err(LoweringError::native("invalid untapped sacrifice requirement")),
            };
            Some(validate_entry_rule(EntryRule::SacrificeLandAsEntry { subtype, untapped })?)
        }
        DEVOUR_ENTRY_HANDLER_ID => Some(lower_devour_entry(ctx, ability, handler)?),
        AMPLIFY_ENTRY_HANDLER_ID => Some(lower_amplify_entry(ctx, ability, handler)?),
        ENTRY_STATE_FIXED_CONDITION_HANDLER_ID => {
            Some(lower_entry_state_fixed_condition(ctx, ability, handler)?)
        }
        ENTRY_REVEAL_HAND_HANDLER_ID => Some(lower_entry_reveal_hand(ctx, ability, handler)?),
        ENTRY_CREATURE_TYPE_OPTIONS_HANDLER_ID => {
            Some(lower_creature_type_options(ctx, ability, handler)?)
        }
        ENTRY_CREATURE_TYPE_COUNTER_HANDLER_ID => {
            Some(lower_creature_type_counter(ctx, ability, handler)?)
        }
        ENTRY_PLAYER_HANDLER_ID => Some(lower_player_choice(
            ctx,
            ability,
            handler,
            2,
            &[ENTRY_DESIGNATION_CAPABILITY],
            EntryRule::ChoosePlayer { count: 1 },
            "linked player entry choice",
        )?),
        ENTRY_PAIR_HANDLER_ID => Some(lower_player_choice(
            ctx,
            ability,
            handler,
            4,
            &[ENTRY_DESIGNATION_CAPABILITY],
            EntryRule::ChoosePlayer { count: 2 },
            "linked player pair entry choice",
        )?),
        ENTRY_OPPONENT_HANDLER_ID => Some(lower_player_choice(
            ctx,
            ability,
            handler,
            1,
            &[ENTRY_DESIGNATION_CAPABILITY],
            EntryRule::ChooseOpponent {
                changes_entry_controller: false,
                counter_per_controlled_creature: None,
            },
            "linked opponent entry choice",
        )?),
        ENTRY_CONTROL_OPPONENT_HANDLER_ID => Some(lower_player_choice(
            ctx,
            ability,
            handler,
            3,
            &[ENTRY_CONTROL_OPPONENT_CAPABILITY],
            EntryRule::ChooseOpponent {
                changes_entry_controller: true,
                counter_per_controlled_creature: None,
            },
            "opponent controller entry choice",
        )?),
        COUNTED_ENTRY_OPPONENT_HANDLER_ID => Some(lower_player_choice(
            ctx,
            ability,
            handler,
            1,
            &[
                ENTRY_DESIGNATION_CAPABILITY,
                DYNAMIC_SELF_ENTRY_CAPABILITY_ID,
                COUNTER_QUANTITY_CAPABILITY,
            ],
            EntryRule::ChooseOpponent {
                changes_entry_controller: false,
                counter_per_controlled_creature: Some(CounterKind::MinusOneMinusOne),
            },
            "counted opponent entry choice",
        )?),
        id if id.starts_with("replacement.zone.entry-copy.v") => {
            Some(lower_entry_copy(ctx, ability, handler)?)
        }
        KICKED_ENTRY_HANDLER_ID => Some(lower_kicked_entry(ability, handler)?),
        DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID => {
            Some(lower_dynamic_self_entry_counter(
                ctx,
                ability,
                handler,
                validate_fixed_if_below,
                validate_fixed_if_at_least,
            )?)
        }
        OPPONENT_DISCARD_ENTRY_HANDLER => {
            Some(lower_opponent_discard_entry(ctx, ability, handler)?)
        }
        MADNESS_REPLACEMENT_HANDLER_ID => Some(lower_madness_discard(ctx, ability, handler)?),
        "replacement.zone.self-graveyard-library-shuffle.v1" => {
            require_capabilities(ability, &["library.shuffle.fixed_controller",
                "zone.change.destination_replacement", "zone.change.self_graveyard_owner_shuffle"],
                "self graveyard shuffle")?;
            let map = has_exact_keys(handler, &["handler_id", "event", "schema_version",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD], "self graveyard shuffle")?;
            if !is_version_one(&map["schema_version"]) || map["event"] != "zone.change"
                || map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD].as_bool() != Some(true)
            {
                return Err(LoweringError::native("invalid self graveyard shuffle replacement"));
            }
            Some(validate_entry_rule(EntryRule::SelfGraveyardShuffle)?)
        }
        SELF_GRAVEYARD_EXILE_HANDLER_ID => {
            Some(lower_self_graveyard_exile(ctx, ability, handler)?)
        }
        "replacement.zone.self-death-owner-library.v1" => {
            require_capabilities(ability, &["zone.change.destination_replacement"], "death library placement")?;
            let map = has_exact_keys(handler, &["event","handler_id","position",
                "requires_complete_card_program","schema_version"], "death library placement")?;
            if !is_version_one(&map["schema_version"]) || map["event"] != "zone.change"
                || map["requires_complete_card_program"].as_bool() != Some(true)
            {
                return Err(LoweringError::native("invalid death library placement descriptor"));
            }
            let bottom = match map["position"].as_str() {
                Some("bottom") => true,
                Some("top") => false,
                _ => return Err(LoweringError::native("owner library placement requires top or bottom")),
            };
            Some(validate_entry_rule(EntryRule::SelfDeathToLibrary { bottom })?)
        }
        id if id.starts_with("replacement.zone.") => {
            return Err(LoweringError::native(format!(
                "unsupported zone.change entry handler {id:?}"
            )));
        }
        _ => None,
    };

    Ok(rule.map(|rule| AbilityKind::Entry { rule }))
}

/// Lower a closed V3â€“V6 `zone.change` self-entry replacement ability into one or more
/// stacked `AbilityKind::Entry` rules (including `self-tapped-counter-entry.v2` and
/// tapped + choose-a-color compositions).
pub fn lower_entry_rules(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    validate_fixed_if_below: ValidateFixedIfBelowFn<'_>,
    validate_fixed_if_at_least: ValidateFixedIfAtLeastFn<'_>,
) -> LoweringResult<Option<Vec<AbilityKind>>> {
    if let Some(handler) = zone_change_handler(ability, 6, ctx.schema_version) {
        if handler.get("handler_id").and_then(Value::as_str)
            == Some(SELF_TAPPED_COUNTER_ENTRY_V2_HANDLER_ID)
        {
            let rules = lower_self_tapped_counter_entry_v2(handler, ctx.schema_version)?;
            return Ok(Some(
                rules
                    .into_iter()
                    .map(|rule| AbilityKind::Entry { rule })
                    .collect(),
            ));
        }
    }
    if let Some(handlers) = zone_change_multi_handler(ability, 6, ctx.schema_version, 2) {
        let first_id = handlers[0].get("handler_id").and_then(Value::as_str);
        let second_id = handlers[1].get("handler_id").and_then(Value::as_str);
        if first_id == Some(ENTRY_STATE_HANDLER_ID)
            && second_id == Some(ENTRY_DESIGNATION_HANDLER_ID)
            && has_all_capabilities(
                ability,
                &[
                    "zone.entry.tapped_state",
                    ENTRY_DESIGNATION_CAPABILITY,
                    ENTRY_COLOR_DESIGNATION_COMPOSITION_CAPABILITY,
                ],
            )
        {
            if let (Some(EntryRule::Tapped), Some(EntryRule::ChooseColor)) = (
                lower_entry_state(&handlers[0], ctx.schema_version)?,
                lower_entry_designation(ctx, ability, &handlers[1])?,
            ) {
                return Ok(Some(vec![
                    AbilityKind::Entry {
                        rule: EntryRule::Tapped,
                    },
                    AbilityKind::Entry {
                        rule: EntryRule::ChooseColor,
                    },
                ]));
            }
        }
        if first_id == Some(ENTRY_STATE_HANDLER_ID)
            && second_id == Some(ENTRY_COLOR_EXCLUSION_HANDLER_ID)
            && has_all_capabilities(
                ability,
                &[
                    "zone.entry.tapped_state",
                    ENTRY_DESIGNATION_CAPABILITY,
                    ENTRY_COLOR_DESIGNATION_COMPOSITION_CAPABILITY,
                ],
            )
        {
            if let Some(EntryRule::Tapped) = lower_entry_state(&handlers[0], ctx.schema_version)? {
                let color_rule = lower_entry_color_exclusion(ctx, ability, &handlers[1])?;
                return Ok(Some(vec![
                    AbilityKind::Entry {
                        rule: EntryRule::Tapped,
                    },
                    AbilityKind::Entry { rule: color_rule },
                ]));
            }
        }
    }
    Ok(lower_entry(ctx, ability, validate_fixed_if_below, validate_fixed_if_at_least)?.map(|kind| vec![kind]))
}

fn lower_external_entry_tapped(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "external entry tapped replacement")?;
    require_capabilities(
        ability,
        &[EXTERNAL_ENTRY_TAPPED_CAPABILITY],
        "external entry tapped replacement",
    )?;
    let map = has_exact_keys(
        handler,
        EXTERNAL_ENTRY_TAPPED_KEYS,
        "external-entry-tapped handler",
    )?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid external-entry-tapped schema_version or event",
        ));
    }
    let source_relation = match exact_str(
        &map["source_relation"],
        "external-entry-tapped source_relation",
    )? {
        "all" => ExternalEntryRelation::All,
        "controller" => ExternalEntryRelation::Controller,
        "opponents" => ExternalEntryRelation::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported external-entry-tapped source_relation {other:?}"
            )));
        }
    };
    let raw_types = map["types_any"].as_array().ok_or_else(|| {
        LoweringError::native("external-entry-tapped types_any must be an array")
    })?;
    let mut types_any: Vec<String> = Vec::with_capacity(raw_types.len());
    for item in raw_types {
        let name = exact_str(item, "external-entry-tapped types_any")?;
        if !PERMANENT_CARD_TYPES.contains(&name) {
            return Err(LoweringError::native(format!(
                "unsupported external-entry-tapped permanent type {name:?}"
            )));
        }
        if let Some(prev) = types_any.last()
            && prev.as_str() >= name
        {
            return Err(LoweringError::native(
                "external-entry-tapped types_any must be strictly sorted and unique",
            ));
        }
        types_any.push(name.to_string());
    }
    validate_entry_rule(EntryRule::ExternalEntryTapped {
        source_relation,
        types_any,
        subject_queries: Vec::new(),
    })
}

fn lower_external_entry_state_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "qualified external entry tapped replacement")?;
    require_capabilities(
        ability,
        &[EXTERNAL_ENTRY_STATE_V2_CAPABILITY],
        "qualified external entry tapped replacement",
    )?;
    let map = has_exact_keys(
        handler,
        EXTERNAL_ENTRY_STATE_V2_KEYS,
        "external-entry-state.v2 handler",
    )?;
    if let Some(rule) = external_tap_state::lower(ability, map)? {
        return validate_entry_rule(rule);
    }
    if exact_u32(&map["schema_version"], "external-entry-state.v2 schema_version")? != 2
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(&map["tapped"], "external-entry-state.v2 tapped")?
        || exact_bool(&map["exclude_source"], "external-entry-state.v2 exclude_source")?
        || !map["source_tapped"].is_null()
    {
        return Err(LoweringError::native(
            "invalid external-entry-state.v2 schema_version, event, or flags",
        ));
    }
    let source_relation = match exact_str(
        &map["source_relation"],
        "external-entry-state.v2 source_relation",
    )? {
        "all" => ExternalEntryRelation::All,
        "controller" => ExternalEntryRelation::Controller,
        "opponents" => ExternalEntryRelation::Opponents,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported external-entry-state.v2 source_relation {other:?}"
            )));
        }
    };
    let raw_queries = map["subject_queries"].as_array().ok_or_else(|| {
        LoweringError::native("external-entry-state.v2 subject_queries must be an array")
    })?;
    if raw_queries.is_empty() {
        return Err(LoweringError::native(
            "external-entry-state.v2 subject_queries must be nonempty",
        ));
    }
    let mut subject_queries = Vec::with_capacity(raw_queries.len());
    for raw_query in raw_queries {
        let q = raw_query.as_object().ok_or_else(|| {
            LoweringError::native("external-entry-state.v2 subject query must be an object")
        })?;
        for key in q.keys() {
            if !EXTERNAL_ENTRY_STATE_V2_QUERY_ALLOWED_KEYS.contains(&key.as_str()) {
                return Err(LoweringError::native(format!(
                    "unsupported external-entry-state.v2 query field {key:?}"
                )));
            }
        }
        let zones = q
            .get("zones")
            .and_then(Value::as_array)
            .ok_or_else(|| LoweringError::native("external-entry-state.v2 query requires zones"))?;
        if zones.len() != 1 || zones[0].as_str() != Some("battlefield") {
            return Err(LoweringError::native(
                "external-entry-state.v2 query zones must equal [\"battlefield\"]",
            ));
        }
        let raw_types = q
            .get("types_all")
            .and_then(Value::as_array)
            .ok_or_else(|| {
                LoweringError::native("external-entry-state.v2 query requires types_all")
            })?;
        if raw_types.is_empty() {
            return Err(LoweringError::native(
                "external-entry-state.v2 query types_all must be nonempty",
            ));
        }
        let mut types_all: Vec<String> = Vec::with_capacity(raw_types.len());
        for item in raw_types {
            let name = exact_str(item, "external-entry-state.v2 types_all")?;
            if !PERMANENT_CARD_TYPES.contains(&name) {
                return Err(LoweringError::native(format!(
                    "unsupported external-entry-state.v2 type {name:?}"
                )));
            }
            if let Some(prev) = types_all.last()
                && prev.as_str() >= name
            {
                return Err(LoweringError::native(
                    "external-entry-state.v2 types_all must be strictly sorted and unique",
                ));
            }
            types_all.push(name.to_string());
        }
        let mut excluded_supertypes: Vec<String> = Vec::new();
        if let Some(raw_exc) = q.get("excluded_supertypes") {
            let arr = raw_exc.as_array().ok_or_else(|| {
                LoweringError::native(
                    "external-entry-state.v2 excluded_supertypes must be an array",
                )
            })?;
            for item in arr {
                let name = exact_str(item, "external-entry-state.v2 excluded_supertypes")?;
                if !KNOWN_SUPERTYPES.contains(&name) {
                    return Err(LoweringError::native(format!(
                        "unsupported external-entry-state.v2 excluded_supertype {name:?}"
                    )));
                }
                if let Some(prev) = excluded_supertypes.last()
                    && prev.as_str() >= name
                {
                    return Err(LoweringError::native(
                        "external-entry-state.v2 excluded_supertypes must be strictly sorted and unique",
                    ));
                }
                excluded_supertypes.push(name.to_string());
            }
        }
        // Fail closed if any other filter field carries a non-default constraint.
        for (key, val) in q {
            if matches!(key.as_str(), "zones" | "types_all" | "excluded_supertypes") {
                continue;
            }
            let is_default = match (key.as_str(), val) {
                ("include_phased_out", Value::Bool(false)) => true,
                (_, Value::Null) => true,
                (_, Value::Array(a)) => a.is_empty(),
                _ => false,
            };
            if !is_default {
                return Err(LoweringError::native(format!(
                    "unsupported non-default external-entry-state.v2 filter {key:?}"
                )));
            }
        }
        subject_queries.push(ExternalEntrySubjectQuery {
            types_all,
            excluded_supertypes,
        });
    }
    validate_entry_rule(EntryRule::ExternalEntryTapped {
        source_relation,
        types_any: Vec::new(),
        subject_queries,
    })
}

fn parse_optional_canonical_subtype(
    value: &Value,
    label: &str,
) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    let raw = exact_str(value, label)?;
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed != raw {
        return Err(LoweringError::native(format!(
            "{label} must be a nonempty trimmed string"
        )));
    }
    Ok(Some(trimmed.to_ascii_lowercase()))
}

fn lower_scoped_creature_entry_counter(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler_id: &str,
) -> LoweringResult<EntryRule> {
    use serde_json::json;
    let chosen = handler_id == "replacement.zone.external-chosen-subtype-entry-counter.v2";
    let label = "Scoped creature entry counter";
    let invalid = || LoweringError::native("Invalid scoped creature entry counter carrier or source");
    let (version, template, text, subject_capability) = if chosen {
        (2, "external-chosen-subtype-entry-counter-v2",
         "Each other creature you control of the chosen type enters with an additional +1/+1 counter on it.",
         "counter.producer.external_chosen_creature_type_entry")
    } else {
        (3, "external-nontoken-entry-counter-v3",
         "Each other nontoken creature you control enters with an additional +1/+1 counter on it.",
         "counter.producer.external_nontoken_creature_entry")
    };
    let mut caps = vec![EXTERNAL_ENTRY_COUNTER_CAPABILITY, COUNTER_QUANTITY_CAPABILITY, subject_capability];
    if chosen { caps.push(ENTRY_DESIGNATION_CAPABILITY); }
    require_capabilities(ability, &caps, label)?;
    let expected = json!({
        "handler_id": handler_id, "schema_version": version, "event": "zone.change",
        "entry_counter": {
            "schema_version": 1, "amount_source": "fixed_one", "required_subtype": null,
            "excluded_subtype": null, "add_mutant": false
        }
    });
    if ability.handlers != [expected] || ability.capability_dependencies.len() != caps.len()
        || ability.template_id() != Some(template)
        || ability.trust_level != "trusted" || ability.requires_arbiter || !ability.modes.is_empty()
    {
        return Err(invalid());
    }
    let (start, end, line) = np_lower_cast_perms::cast_permissions::source_span(ability).ok_or_else(invalid)?;
    let verified = np_lower_cast_perms::cast_permissions::verified_front_text(ctx, ability, label)?;
    np_lower_cast_perms::cast_permissions::verify_front_source_line(ctx, ability, line, text, label)?;
    if np_lower_cast_perms::cast_permissions::char_slice(verified, start, end) != Some(text) {
        return Err(invalid());
    }
    if chosen {
        let mut designations = ctx.program.abilities.iter().filter(|sibling|
            sibling.source_line().is_some_and(|prior| u64::from(prior).checked_add(2) == Some(line))
                && sibling.handlers.iter().any(|handler|
                    handler["handler_id"] == "replacement.zone.entry-self-chosen-subtype.v5"));
        let source = designations.next().ok_or_else(invalid)?;
        if designations.next().is_some() || crate::chosen_entry_type::lower(ctx, source, true)?.is_none() {
            return Err(invalid());
        }
        return Err(LoweringError::native(
            "chosen subtype entry count still needs the shared entry-counter modifier stage",
        ));
    }
    validate_entry_rule(EntryRule::ExternalEntryCounters {
        amount_source: ExternalEntryCounterAmount::FixedOneCreature,
        required_subtype: None,
        excluded_subtype: None,
        add_mutant: false,
        nontoken_only: !chosen,
    })
}

fn lower_external_entry_counters(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "external entry counter replacement")?;
    require_capabilities(
        ability,
        &[EXTERNAL_ENTRY_COUNTER_CAPABILITY, COUNTER_QUANTITY_CAPABILITY],
        "external entry counter replacement",
    )?;
    let map = has_exact_keys(
        handler,
        EXTERNAL_ENTRY_COUNTER_KEYS,
        "external-entry-counter handler",
    )?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid external-entry-counter schema_version or event",
        ));
    }
    let spec = has_exact_keys(
        &map["entry_counter"],
        EXTERNAL_ENTRY_COUNTER_SPEC_KEYS,
        "external-entry-counter spec",
    )?;
    let version = exact_u32(
        &spec["schema_version"],
        "external-entry-counter spec schema_version",
    )?;
    if !(1..=4).contains(&version) {
        return Err(LoweringError::native(format!(
            "unsupported external-entry-counter spec schema_version {version}"
        )));
    }
    let amount_source = match exact_str(
        &spec["amount_source"],
        "external-entry-counter amount_source",
    )? {
        "fixed_one" => ExternalEntryCounterAmount::FixedOne,
        "fixed_two" => ExternalEntryCounterAmount::FixedTwo,
        "fixed_one_loyalty" => ExternalEntryCounterAmount::FixedOneLoyalty,
        "source_power" => ExternalEntryCounterAmount::SourcePower,
        "source_toughness" => ExternalEntryCounterAmount::SourceToughness,
        "source_plus_one_counters" => ExternalEntryCounterAmount::SourcePlusOneCounters,
        "controller_creature_deaths_this_turn" => {
            ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn
        }
        "controlled_subtype_already_present" => {
            ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported external-entry-counter amount_source {other:?}"
            )));
        }
    };
    let required_subtype = parse_optional_canonical_subtype(
        &spec["required_subtype"],
        "external-entry-counter required_subtype",
    )?;
    let excluded_subtype = parse_optional_canonical_subtype(
        &spec["excluded_subtype"],
        "external-entry-counter excluded_subtype",
    )?;
    let add_mutant = exact_bool(&spec["add_mutant"], "external-entry-counter add_mutant")?;
    let qualified = required_subtype.is_some() || excluded_subtype.is_some();

    if required_subtype.is_some() && excluded_subtype.is_some() {
        return Err(LoweringError::native(
            "external-entry-counter subtype relations cannot be combined",
        ));
    }
    if (version == 3)
        && (qualified || add_mutant || amount_source != ExternalEntryCounterAmount::FixedTwo)
    {
        return Err(LoweringError::native(
            "external-entry-counter schema v3 requires fixed_two and no subtype qualifiers",
        ));
    }
    if amount_source == ExternalEntryCounterAmount::FixedTwo && version != 3 {
        return Err(LoweringError::native(
            "external-entry-counter fixed_two requires schema_version 3",
        ));
    }
    if (version == 4)
        && (qualified
            || add_mutant
            || amount_source != ExternalEntryCounterAmount::FixedOneLoyalty)
    {
        return Err(LoweringError::native(
            "external-entry-counter schema v4 requires fixed_one_loyalty and no subtype qualifiers",
        ));
    }
    if amount_source == ExternalEntryCounterAmount::FixedOneLoyalty && version != 4 {
        return Err(LoweringError::native(
            "external-entry-counter fixed_one_loyalty requires schema_version 4",
        ));
    }
    if version == 2
        && (required_subtype.is_none()
            || excluded_subtype.is_some()
            || add_mutant
            || amount_source != ExternalEntryCounterAmount::FixedOne)
    {
        return Err(LoweringError::native(
            "external-entry-counter schema v2 requires one required_subtype and fixed_one",
        ));
    }
    if amount_source == ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent
        && (required_subtype.is_none() || excluded_subtype.is_some())
    {
        return Err(LoweringError::native(
            "controlled_subtype_already_present requires exactly one required_subtype",
        ));
    }
    if qualified
        && !matches!(
            amount_source,
            ExternalEntryCounterAmount::FixedOne
                | ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent
        )
    {
        return Err(LoweringError::native(
            "qualified external-entry-counter amounts require fixed_one or controlled_subtype_already_present",
        ));
    }
    if add_mutant
        && (amount_source != ExternalEntryCounterAmount::SourcePower || qualified)
    {
        return Err(LoweringError::native(
            "external-entry-counter add_mutant requires unqualified source_power",
        ));
    }

    validate_entry_rule(EntryRule::ExternalEntryCounters {
        amount_source,
        required_subtype,
        excluded_subtype,
        add_mutant,
        nontoken_only: false,
    })
}

fn lower_external_entry_counter_v4_or_v5(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    expected_version: u32,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "external entry counter replacement")?;
    let required_caps: &[&str] = if expected_version == 4 {
        &[
            EXTERNAL_ENTRY_COUNTER_CAPABILITY,
            COUNTER_QUANTITY_CAPABILITY,
            EXTERNAL_ENTRY_DEATH_COUNT_CAPABILITY,
            EXTERNAL_ENTRY_NONTOKEN_CREATURE_CAPABILITY,
        ]
    } else {
        &[
            EXTERNAL_ENTRY_COUNTER_CAPABILITY,
            COUNTER_QUANTITY_CAPABILITY,
            EXTERNAL_ENTRY_SUBTYPE_COUNT_CAPABILITY,
        ]
    };
    require_capabilities(ability, required_caps, "external entry counter replacement")?;
    let map = has_exact_keys(
        handler,
        EXTERNAL_ENTRY_COUNTER_KEYS,
        "external-entry-counter handler",
    )?;
    if exact_u32(&map["schema_version"], "external-entry-counter schema_version")?
        != expected_version
        || map["event"].as_str() != Some("zone.change")
    {
        return Err(LoweringError::native(
            "invalid external-entry-counter schema_version or event",
        ));
    }
    let spec = has_exact_keys(
        &map["entry_counter"],
        EXTERNAL_ENTRY_COUNTER_SPEC_KEYS,
        "external-entry-counter spec",
    )?;
    if !is_version_one(&spec["schema_version"]) {
        return Err(LoweringError::native(
            "external-entry-counter v4/v5 requires entry_counter.schema_version == 1",
        ));
    }
    if exact_bool(&spec["add_mutant"], "external-entry-counter add_mutant")?
        || !spec["excluded_subtype"].is_null()
    {
        return Err(LoweringError::native(
            "external-entry-counter v4/v5 forbids add_mutant and excluded_subtype",
        ));
    }
    let (amount_source, required_subtype, nontoken_only) = if expected_version == 4 {
        if exact_str(&spec["amount_source"], "external-entry-counter amount_source")?
            != "controller_creature_deaths_this_turn"
            || !spec["required_subtype"].is_null()
        {
            return Err(LoweringError::native(
                "external-entry-counter v4 requires controller_creature_deaths_this_turn with no subtype",
            ));
        }
        (
            ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn,
            None,
            true,
        )
    } else {
        if exact_str(&spec["amount_source"], "external-entry-counter amount_source")?
            != "controlled_subtype_already_present"
        {
            return Err(LoweringError::native(
                "external-entry-counter v5 requires controlled_subtype_already_present",
            ));
        }
        let subtype = parse_optional_canonical_subtype(
            &spec["required_subtype"],
            "external-entry-counter required_subtype",
        )?
        .ok_or_else(|| {
            LoweringError::native("external-entry-counter v5 requires required_subtype")
        })?;
        (
            ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent,
            Some(subtype),
            false,
        )
    };
    validate_entry_rule(EntryRule::ExternalEntryCounters {
        amount_source,
        required_subtype,
        excluded_subtype: None,
        add_mutant: false,
        nontoken_only,
    })
}

fn lower_static_source_damage_death_exile(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "static source-damage death exile replacement")?;
    require_capabilities(
        ability,
        &[
            STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
            DESTINATION_REPLACEMENT_CAPABILITY,
            SOURCE_DAMAGE_DEATH_HISTORY_CAPABILITY,
        ],
        "static source-damage death exile replacement",
    )?;
    let map = has_exact_keys(
        handler,
        STATIC_SOURCE_DAMAGE_DEATH_EXILE_KEYS,
        "static-source-damage-death-exile handler",
    )?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["destination"].as_str() != Some("exile")
    {
        return Err(LoweringError::native(
            "invalid static-source-damage-death-exile schema_version, event, or destination",
        ));
    }
    let scope = match exact_str(
        &map["dealer_scope"],
        "static-source-damage-death-exile dealer_scope",
    )? {
        "self" => GraveyardExileScope::DamagedBySelfThisTurn,
        "enchanted_creature" => GraveyardExileScope::DamagedByEnchantedCreatureThisTurn,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported static-source-damage-death-exile dealer_scope {other:?}"
            )));
        }
    };
    validate_entry_rule(EntryRule::GraveyardExileReplacement { scope })
}

fn lower_noncast_creature_entry_exile(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "non-cast creature entry exile replacement")?;
    require_capabilities(
        ability,
        &[
            NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
            DESTINATION_REPLACEMENT_CAPABILITY,
        ],
        "non-cast creature entry exile replacement",
    )?;
    let map = has_exact_keys(
        handler,
        NONCAST_CREATURE_ENTRY_EXILE_KEYS,
        "noncast-creature-entry-exile handler",
    )?;
    if !is_version_one(&map["schema_version"]) || map["event"].as_str() != Some("zone.change") {
        return Err(LoweringError::native(
            "invalid noncast-creature-entry-exile schema_version or event",
        ));
    }
    let nontoken_only = exact_bool(
        &map["nontoken_only"],
        "noncast-creature-entry-exile nontoken_only",
    )?;
    validate_entry_rule(EntryRule::NoncastCreatureEntryExile { nontoken_only })
}

fn lower_graveyard_exile_replacement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "graveyard exile replacement")?;
    require_capabilities(
        ability,
        &[GRAVEYARD_EXILE_CAPABILITY, DESTINATION_REPLACEMENT_CAPABILITY],
        "graveyard exile replacement",
    )?;
    let map = has_exact_keys(handler, GRAVEYARD_EXILE_KEYS, "graveyard-exile handler")?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || map["destination"].as_str() != Some("exile")
    {
        return Err(LoweringError::native(
            "invalid graveyard-exile schema_version, event, or destination",
        ));
    }
    let subject = has_exact_keys(
        &map["subject"],
        GRAVEYARD_EXILE_SUBJECT_KEYS,
        "graveyard-exile subject",
    )?;
    if !is_version_one(&subject["schema_version"]) {
        return Err(LoweringError::native(
            "invalid graveyard-exile subject schema_version",
        ));
    }
    let scope = match exact_str(&subject["scope"], "graveyard-exile scope")? {
        "card_or_token" => GraveyardExileScope::CardOrToken,
        "opponent_card" => GraveyardExileScope::OpponentCard,
        "permanent" => GraveyardExileScope::Permanent,
        "opponent_creature_card" => GraveyardExileScope::OpponentCreatureCard,
        "instant_or_sorcery_card" => GraveyardExileScope::InstantOrSorceryCard,
        "opponent_controlled_creature" => GraveyardExileScope::OpponentControlledCreature,
        "source_dies" => GraveyardExileScope::SourceDies,
        "opponent_controlled_nontoken_creature" => {
            return Err(LoweringError::native(
                "graveyard-exile opponent_controlled_nontoken_creature requires its immediate token result",
            ));
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported graveyard-exile scope {other:?}"
            )));
        }
    };
    validate_entry_rule(EntryRule::GraveyardExileReplacement { scope })
}

fn lower_self_graveyard_exile(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
) -> LoweringResult<EntryRule> {
    ctx.require_version(6, "self-graveyard-exile replacement")?;
    require_capabilities(
        ability,
        &[SELF_GRAVEYARD_EXILE_CAPABILITY],
        "self-graveyard-exile replacement",
    )?;
    let map = has_exact_keys(
        handler,
        SELF_GRAVEYARD_EXILE_KEYS,
        "self-graveyard-exile handler",
    )?;
    if !is_version_one(&map["schema_version"])
        || map["event"].as_str() != Some("zone.change")
        || !exact_bool(
            &map[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD],
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        )?
    {
        return Err(LoweringError::native(
            "invalid self-graveyard-exile replacement descriptor",
        ));
    }
    // CR 614.6 / CR 712.8 / CR 702.146a:
    // `replacement.zone.self-graveyard-exile.v1` applies "from anywhere"
    // (battlefield, stack, hand, library, etc.) on the active face, distinct
    // from battlefield-only `GraveyardExileScope::SourceDies`.
    validate_entry_rule(EntryRule::GraveyardExileReplacement {
        scope: GraveyardExileScope::SelfFromAnywhere,
    })
}

fn lower_battlefield_entry_state(handler: &Value) -> LoweringResult<Option<EntryRule>> {
    let Some(map) = handler.as_object() else {
        return Ok(None);
    };
    if map.get("source_relation").and_then(Value::as_str) != Some("controller") {
        return Ok(None);
    }
    let Some(subject) = map.get("subject").and_then(Value::as_object) else {
        return Ok(None);
    };
    let types_all_is_land = subject
        .get("types_all")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("land"));
    if !types_all_is_land {
        return Ok(None);
    }
    let Some(instruction) = map.get("instruction").and_then(Value::as_object) else {
        return Ok(None);
    };
    if instruction.get("tapped").and_then(Value::as_bool) != Some(false)
        || instruction.get("optional_life").and_then(Value::as_i64) != Some(0)
    {
        return Ok(None);
    }
    Ok(Some(validate_entry_rule(
        EntryRule::ControlledLandsEnterUntapped,
    )?))
}

/// Lower a closed V6 `active_zone == "battlefield"`, `event == "zone.change"`
/// replacement ability into `AbilityKind::Entry`.
pub fn lower_battlefield_zone_replacement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(handler) = battlefield_zone_replacement_handler(ability, 6, ctx.schema_version)
    else {
        return Ok(None);
    };
    let Some(handler_id) = handler.get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    let rule = match handler_id {
        ENTRY_STATE_HANDLER_ID => lower_battlefield_entry_state(handler)?,
        EXTERNAL_ENTRY_TAPPED_HANDLER_ID => {
            Some(lower_external_entry_tapped(ctx, ability, handler)?)
        }
        EXTERNAL_ENTRY_STATE_V2_HANDLER_ID => {
            Some(lower_external_entry_state_v2(ctx, ability, handler)?)
        }
        EXTERNAL_ENTRY_COUNTER_HANDLER_ID => {
            Some(lower_external_entry_counters(ctx, ability, handler)?)
        }
        "replacement.zone.external-chosen-subtype-entry-counter.v2"
        | "replacement.zone.external-nontoken-entry-counter.v3" => {
            Some(lower_scoped_creature_entry_counter(ctx, ability, handler_id)?)
        }
        EXTERNAL_ENTRY_DEATH_COUNT_V4_HANDLER_ID => {
            Some(lower_external_entry_counter_v4_or_v5(ctx, ability, handler, 4)?)
        }
        EXTERNAL_ENTRY_SUBTYPE_COUNT_V5_HANDLER_ID => {
            Some(lower_external_entry_counter_v4_or_v5(ctx, ability, handler, 5)?)
        }
        GRAVEYARD_EXILE_HANDLER_ID => {
            Some(lower_graveyard_exile_replacement(ctx, ability, handler)?)
        }
        STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER_ID => {
            Some(lower_static_source_damage_death_exile(ctx, ability, handler)?)
        }
        NONCAST_CREATURE_ENTRY_EXILE_HANDLER_ID => {
            Some(lower_noncast_creature_entry_exile(ctx, ability, handler)?)
        }
        _ => None,
    };
    Ok(rule.map(|rule| AbilityKind::Entry { rule }))
}

/// Lower a V6 `intrinsic_entry` card-form counter declaration (Planeswalker loyalty,
/// Battle defense, Saga lore, or untyped/keyword intrinsic entry counters).
pub fn lower_intrinsic_entry(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.schema_version < 6 || ability.event != "intrinsic_entry" {
        return Ok(None);
    }
    if ability.active_zone != "all"
        || !ability.effects.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.has_coverage("intrinsic_entry_counter")
    {
        return Err(LoweringError::native(
            "intrinsic entry counter lacks its closed card-form envelope",
        ));
    }
    let event_condition = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("intrinsic entry counter lacks its closed card-form envelope")
    })?;
    let cond_map = has_exact_keys(
        event_condition,
        &["card_form_rule"],
        "intrinsic entry event_condition",
    )?;
    let descriptor_value = &cond_map["card_form_rule"];
    let descriptor = has_exact_keys(
        descriptor_value,
        INTRINSIC_DESCRIPTOR_KEYS,
        "intrinsic entry card_form_rule",
    )?;
    if exact_str(&descriptor["kind"], "intrinsic entry kind")? != "intrinsic_entry_counter"
        || ability.provenance.get("card_form_descriptor") != Some(descriptor_value)
    {
        return Err(LoweringError::native(
            "intrinsic entry counter disagrees with its card-form descriptor",
        ));
    }

    let amount = exact_u32(&descriptor["amount"], "intrinsic entry amount")?;
    let rule_id = exact_str(&descriptor["rule_id"], "intrinsic entry rule_id")?;
    if amount > MAX_NATIVE_INT || rule_id.trim().is_empty() {
        return Err(LoweringError::native(
            "intrinsic entry counter has invalid amount or rule identity",
        ));
    }
    let counter_name = exact_str(&descriptor["counter_name"], "intrinsic entry counter_name")?;
    let counter = lower_counter_kind(counter_name, ctx.schema_version)?;

    let rule = if descriptor["required_type"].is_null() {
        if amount == 0 {
            return Err(LoweringError::native(
                "keyword/untyped intrinsic entry counter amount must be positive",
            ));
        }
        require_capabilities(
            ability,
            &["counter.producer.intrinsic_entry"],
            "intrinsic entry counter",
        )?;
        EntryRule::IntrinsicCounter {
            counter,
            amount,
            required_type: None,
        }
    } else {
        let req_name = exact_str(
            &descriptor["required_type"],
            "intrinsic entry required_type",
        )?;
        let (required_type, expected_counter, expected_rule, required_caps): (
            IntrinsicCounterType,
            &str,
            &str,
            &[&str],
        ) = match req_name {
            "planeswalker" => (
                IntrinsicCounterType::Planeswalker,
                "loyalty",
                "306.5b",
                &["counter.producer.intrinsic_entry"],
            ),
            "battle" => (
                IntrinsicCounterType::Battle,
                "defense",
                "310.4b",
                &["counter.producer.intrinsic_entry"],
            ),
            "saga" => (
                IntrinsicCounterType::Saga,
                "lore",
                "714.3a",
                &[
                    "counter.producer.saga_lore",
                    "state_based.saga_final_chapter",
                ],
            ),
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported intrinsic entry required type {req_name:?}"
                )));
            }
        };
        if counter_name != expected_counter || rule_id != expected_rule {
            return Err(LoweringError::native(format!(
                "intrinsic entry counter disagrees with CR {expected_rule} contract"
            )));
        }
        if required_type == IntrinsicCounterType::Saga && amount != 1 {
            return Err(LoweringError::native(
                "Saga intrinsic lore entry counter must equal 1 (CR 714.3a)",
            ));
        }
        require_capabilities(ability, required_caps, "intrinsic entry counter")?;
        EntryRule::IntrinsicCounter {
            counter,
            amount,
            required_type: Some(required_type),
        }
    };

    Ok(Some(AbilityKind::Entry {
        rule: validate_entry_rule(rule)?,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn lower_entry(
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>> {
        super::lower_entry(
            ctx,
            ability,
            &|_, _| unreachable!("fixed_if_below hook not wired in np-lower-cost-rules unit tests"),
            &|_, _| unreachable!("fixed_if_at_least hook not wired in np-lower-cost-rules unit tests"),
        )
    }

    fn lower_entry_rules(
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<Vec<AbilityKind>>> {
        super::lower_entry_rules(
            ctx,
            ability,
            &|_, _| unreachable!("fixed_if_below hook not wired in np-lower-cost-rules unit tests"),
            &|_, _| unreachable!("fixed_if_at_least hook not wired in np-lower-cost-rules unit tests"),
        )
    }

    fn zone_ability(handler: Value, caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "a1".into(),
            ability_id: "a1".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec!["current_ability_fragment_required".into()],
            capability_dependencies: caps.iter().map(|cap| (*cap).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn test_ctx<'a>(record: &'a CardRecord, program: &'a CardProgram) -> LoweringContext<'a> {
        LoweringContext::new(record, program, 6)
    }

    #[test]
    fn scoped_entry_counter_checks_exact_printed_clause_and_carrier() {
        use np_lowering_input::input::FaceIR;
        let text = "Each other nontoken creature you control enters with an additional +1/+1 counter on it.";
        let record = CardRecord {
            layout: "normal".into(), oracle_text: text.into(), ..Default::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR { face_id: "front".into(), oracle_text: text.into(), ..Default::default() }],
            ..Default::default()
        };
        let ctx = test_ctx(&record, &program).with_face(&program.faces[0]);
        let mut ability = zone_ability(json!({
            "handler_id": "replacement.zone.external-nontoken-entry-counter.v3",
            "schema_version": 3, "event": "zone.change",
            "entry_counter": { "schema_version": 1, "amount_source": "fixed_one",
                "required_subtype": null, "excluded_subtype": null, "add_mutant": false }
        }), &[EXTERNAL_ENTRY_COUNTER_CAPABILITY, COUNTER_QUANTITY_CAPABILITY,
            EXTERNAL_ENTRY_NONTOKEN_CREATURE_CAPABILITY]);
        ability.face_id = Some("front".into());
        ability.ability_id = "static:front:n1".into();
        ability.active_zone = "battlefield".into();
        ability.trust_level = "trusted".into();
        ability.provenance = json!({
            "template_id": "external-nontoken-entry-counter-v3",
            "source_span": {"start": 0, "end": text.chars().count(), "line": 1}
        });
        assert!(matches!(lower_battlefield_zone_replacement(&ctx, &ability).unwrap(),
            Some(AbilityKind::Entry { rule: EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::FixedOneCreature, nontoken_only: true, ..
            } })));
        ability.handlers[0]["entry_counter"]["required_subtype"] = json!("elf");
        assert!(lower_battlefield_zone_replacement(&ctx, &ability).is_err());
        ability.handlers[0]["entry_counter"]["required_subtype"] = Value::Null;
        ability.provenance["source_span"]["end"] = json!(text.chars().count() - 1);
        assert!(lower_battlefield_zone_replacement(&ctx, &ability).is_err());
    }

    #[test]
    fn lowers_fixed_land_count_and_bondland_and_reveal() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let fastland = zone_ability(
            json!({
                "handler_id": ENTRY_STATE_FIXED_CONDITION_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "subject": {"types_all": ["land"]},
                "condition": {
                    "metric": "controller_lands",
                    "minimum": null,
                    "maximum": 2,
                    "tapped_when_met": false
                }
            }),
            &[ENTRY_STATE_FIXED_CONDITION_CAPABILITY],
        );
        assert_eq!(
            lower_entry(&ctx, &fastland).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::TappedUnlessControlledLandCount {
                    metric: LandCountMetric::ControllerLands,
                    minimum: None,
                    maximum: Some(2),
                    tapped_when_met: false,
                }
            })
        );

        let bondland = zone_ability(
            json!({
                "handler_id": ENTRY_STATE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "source_relation": "affected_object",
                "subject": {"types_all": ["land"]},
                "condition": {"minimum_opponents": 2, "controlled_basic_types_any": []},
                "instruction": {"tapped": true, "optional_life": 0}
            }),
            &["zone.entry.tapped_state"],
        );
        assert_eq!(
            lower_entry(&ctx, &bondland).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::TappedUnlessControlledBasicTypes {
                    basic_land_types: Vec::new(),
                    minimum_opponents: Some(2),
                }
            })
        );

        let snarl = zone_ability(
            json!({
                "handler_id": ENTRY_REVEAL_HAND_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "spec": {
                    "schema_version": 1,
                    "query": {
                        "zones": ["hand"],
                        "owner": "$actor",
                        "known_to_actor": true,
                        "subtypes_any": ["island", "swamp"],
                        "types_all": [],
                        "controller": null
                    }
                }
            }),
            &[ENTRY_REVEAL_HAND_CAPABILITY],
        );
        assert_eq!(
            lower_entry(&ctx, &snarl).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::TappedUnlessRevealFromHand {
                    subtypes_any: vec!["island".into(), "swamp".into()],
                    unless_controls_subtype: false,
                }
            })
        );
    }

    #[test]
    fn lowers_designations_copy_and_madness_via_shared_mana_helper() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let creature_type = zone_ability(
            json!({
                "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "designation": "creature_type"
            }),
            &[ENTRY_DESIGNATION_CAPABILITY],
        );
        assert_eq!(
            lower_entry(&ctx, &creature_type).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ChooseCreatureType {
                    options: Vec::new(),
                    counter_per_controlled: None,
                }
            })
        );

        let siege = zone_ability(
            json!({
                "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "designation": "khans_dragons_faction"
            }),
            &[ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY],
        );
        assert_eq!(
            lower_entry(&ctx, &siege).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ChooseSiegeMode
            })
        );
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        assert!(lower_entry(&ctx_v5, &siege).is_err());

        let unconditional_land = zone_ability(
            json!({
                "handler_id": ENTRY_STATE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "source_relation": "affected_object",
                "subject": {"types_all": ["land"]},
                "condition": {"minimum_opponents": null, "controlled_basic_types_any": []},
                "instruction": {"tapped": true, "optional_life": 0}
            }),
            &["zone.entry.tapped_state"],
        );
        assert_eq!(
            lower_entry(&ctx_v5, &unconditional_land).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Tapped
            })
        );

        let non_bool_copy = zone_ability(
            json!({
                "handler_id": "replacement.zone.entry-copy.v1",
                "schema_version": 1,
                "event": "zone.change",
                "copy": {
                    "schema_version": 1,
                    "selection": {"zones": ["battlefield"], "types_all": ["creature"]},
                    "tapped": 1
                }
            }),
            &[ENTRY_COPY_CAPABILITY],
        );
        assert!(lower_entry(&ctx, &non_bool_copy).is_err());

        let unsupported_zone_handler = zone_ability(
            json!({
                "handler_id": "replacement.zone.riot-entry-choice.v1",
                "schema_version": 1,
                "event": "zone.change"
            }),
            &[],
        );
        assert!(lower_entry(&ctx, &unsupported_zone_handler).is_err());

        let pair = zone_ability(
            json!({
                "handler_id": ENTRY_PAIR_HANDLER_ID,
                "schema_version": 4,
                "event": "zone.change"
            }),
            &[ENTRY_DESIGNATION_CAPABILITY],
        );
        assert_eq!(
            lower_entry(&ctx, &pair).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ChoosePlayer { count: 2 }
            })
        );

        let madness = zone_ability(
            json!({
                "handler_id": MADNESS_REPLACEMENT_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "requires_complete_card_program": true,
                "madness": {
                    "kind": "madness",
                    "mana_cost": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0},
                    "additional_costs": []
                }
            }),
            &[
                MADNESS_CAPABILITY_ID,
                MADNESS_DISCARD_CAPABILITY_ID,
                DESTINATION_REPLACEMENT_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &madness).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::MadnessDiscard {
                    mana: np_card_program::artifacts::ManaCost {
                        generic: 0,
                        colored: [0, 0, 0, 1, 0, 0],
                    }
                }
            })
        );
    }

    #[test]
    fn lowers_counter_quantity_v2_replacement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let ability = AbilityIR {
            key: "scales".into(),
            ability_id: "scales".into(),
            event: "counter.place".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![COUNTER_QUANTITY_CAPABILITY.into()],
            handlers: vec![json!({
                "handler_id": COUNTER_QUANTITY_V2_HANDLER_ID,
                "schema_version": 2,
                "event": "counter.place",
                "condition": {
                    "effect_scope": "any",
                    "placing_player_relation": "any",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["permanent"],
                    "counter_names": ["+1/+1"],
                    "target_types_all": ["creature"],
                    "target_types_any": []
                },
                "modification": {"multiplier": 1, "additional": 1}
            })],
            ..AbilityIR::default()
        };
        let lowered = lower_counter_replacement(&ctx, &ability).unwrap();
        assert!(matches!(
            lowered,
            Some(AbilityKind::Entry {
                rule: EntryRule::ModifiesEntryCounters {
                    multiplier: 1,
                    additional: 1,
                    halve_round_down: false,
                    ..
                }
            })
        ));
    }

    fn keyword_zone_ability(handler: Value, coverage: &[&str], caps: &[&str]) -> AbilityIR {
        AbilityIR {
            key: "kw".into(),
            ability_id: "kw".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: coverage.iter().map(|tag| (*tag).to_string()).collect(),
            capability_dependencies: caps.iter().map(|cap| (*cap).to_string()).collect(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn keyword_counter_choice_preserves_order_and_rejects_missing_capabilities() {
        use np_card_program::artifacts::instruction::CounterKeyword;
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let mut ability = zone_ability(json!({
            "handler_id": "replacement.zone.keyword-counter-entry-choice.v1",
            "event": "zone.change", "rule_id": "122.1b", "schema_version": 1,
            "counter_names": ["flying", "first strike"]
        }), &["counter.characteristic.keyword", "counter.placement.quantity_replacement",
            "counter.producer.fixed_keyword_entry_choice", "combat.block.flying",
            "combat.damage.participation.strike_steps"]);
        assert_eq!(lower_entry(&ctx, &ability).unwrap(), Some(AbilityKind::Entry {
            rule: EntryRule::KeywordCounterChoice {
                options: [CounterKeyword::Flying, CounterKeyword::FirstStrike],
            }
        }));
        for names in [json!(["flying"]), json!(["flying","flying"]), json!(["flying","unknown"])] {
            let mut invalid = ability.clone();
            invalid.handlers[0]["counter_names"] = names;
            assert!(lower_entry(&ctx, &invalid).is_err());
        }
        ability.capability_dependencies.pop();
        assert!(lower_entry(&ctx, &ability).is_err());
    }

    #[test]
    fn lowers_kicked_entry_without_fragment_coverage_and_rejects_invalid() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let kicked_plain = keyword_zone_ability(
            json!({
                "handler_id": KICKED_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "counter_amount": 4,
                    "keyword": null
                }
            }),
            KICKED_ENTRY_COVERAGE,
            &[KICKED_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &kicked_plain).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::IfKickedCounters {
                    spec: KickerEntryCounterSpec {
                        counter_amount: 4,
                        keyword: None,
                    }
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &kicked_plain).unwrap(), None);

        let kicked_flying = keyword_zone_ability(
            json!({
                "handler_id": KICKED_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "counter_amount": 2,
                    "keyword": "flying"
                }
            }),
            KICKED_ENTRY_COVERAGE,
            &[KICKED_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &kicked_flying).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::IfKickedCounters {
                    spec: KickerEntryCounterSpec {
                        counter_amount: 2,
                        keyword: Some(KickerEntryKeyword::Flying),
                    }
                }
            })
        );

        let missing_cov = keyword_zone_ability(
            json!({
                "handler_id": KICKED_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "counter_amount": 2,
                    "keyword": null
                }
            }),
            &["replacement_aware_entry_counters", "kicker"],
            &[KICKED_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &missing_cov).unwrap(), None);

        let missing_cap = keyword_zone_ability(
            json!({
                "handler_id": KICKED_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "counter_amount": 2,
                    "keyword": null
                }
            }),
            KICKED_ENTRY_COVERAGE,
            &[],
        );
        assert!(lower_entry(&ctx, &missing_cap).is_err());

        let bad_keyword = keyword_zone_ability(
            json!({
                "handler_id": KICKED_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "counter_amount": 2,
                    "keyword": "lifelink"
                }
            }),
            KICKED_ENTRY_COVERAGE,
            &[KICKED_ENTRY_CAPABILITY_ID],
        );
        assert!(lower_entry(&ctx, &bad_keyword).is_err());
    }

    #[test]
    fn lowers_modular_vanishing_graft_and_rejects_adjacent_variants() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let modular = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.43a",
                "counter_name": "+1/+1",
                "amount": 2,
                "optional": false
            }),
            MODULAR_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_MODULAR_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &modular).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::PlusOneCounters { amount: 2 }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &modular).unwrap(), None);

        let vanishing = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.63a",
                "counter_name": "time",
                "amount": 3,
                "optional": false
            }),
            VANISHING_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &vanishing).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Time,
                    amount: 3,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &vanishing).unwrap(), None);

        let graft = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.58a",
                "counter_name": "+1/+1",
                "amount": 2,
                "optional": false
            }),
            GRAFT_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &graft).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::PlusOneCounters { amount: 2 }
            })
        );

        let unleash = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.98a",
                "counter_name": "+1/+1",
                "amount": 1,
                "optional": true
            }),
            UNLEASH_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_OPTIONAL_SELF_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &unleash).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::OptionalCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 1,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &unleash).unwrap(), None);

        let unleash_non_optional = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.98a",
                "counter_name": "+1/+1",
                "amount": 1,
                "optional": false
            }),
            UNLEASH_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_OPTIONAL_SELF_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(lower_entry(&ctx, &unleash_non_optional).unwrap(), None);

        let fading = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.32a",
                "counter_name": "fade",
                "amount": 5,
                "optional": false
            }),
            FADING_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &fading).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Counters {
                    counter: CounterKind::Fade,
                    amount: 5,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &fading).unwrap(), None);

        let fading_optional = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.32a",
                "counter_name": "fade",
                "amount": 5,
                "optional": true
            }),
            FADING_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(lower_entry(&ctx, &fading_optional).unwrap(), None);

        let mismatched_rule = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.63a",
                "counter_name": "+1/+1",
                "amount": 2,
                "optional": false
            }),
            VANISHING_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_FIXED_KEYWORD_ENTRY_CAPABILITY,
            ],
        );
        assert_eq!(lower_entry(&ctx, &mismatched_rule).unwrap(), None);

        let missing_cap = keyword_zone_ability(
            json!({
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.43a",
                "counter_name": "+1/+1",
                "amount": 2,
                "optional": false
            }),
            MODULAR_COVERAGE,
            &[COUNTER_QUANTITY_CAPABILITY],
        );
        assert_eq!(lower_entry(&ctx, &missing_cap).unwrap(), None);
        let mut with_effects = modular.clone();
        with_effects.effects.push(json!({"op": "noop"}));
        assert_eq!(lower_entry(&ctx, &with_effects).unwrap(), None);
    }

    #[test]
    fn lowers_zero_mana_madness_and_v6_token_entry_copy() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let zero_madness = zone_ability(
            json!({
                "handler_id": MADNESS_REPLACEMENT_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "requires_complete_card_program": true,
                "madness": {
                    "kind": "madness",
                    "mana_cost": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                    "additional_costs": []
                }
            }),
            &[
                MADNESS_CAPABILITY_ID,
                MADNESS_DISCARD_CAPABILITY_ID,
                DESTINATION_REPLACEMENT_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &zero_madness).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::MadnessDiscard {
                    mana: np_card_program::artifacts::ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    }
                }
            })
        );

        let token_copy = zone_ability(
            json!({
                "handler_id": "replacement.zone.entry-copy.v1",
                "schema_version": 1,
                "event": "zone.change",
                "copy": {
                    "schema_version": 1,
                    "selection": {
                        "zones": ["battlefield"],
                        "types_all": ["creature"],
                        "token": true
                    }
                }
            }),
            &[ENTRY_COPY_CAPABILITY],
        );
        assert!(matches!(
            lower_entry(&ctx, &token_copy).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::EntersAsCopy { .. }
            })
        ));
    }

    #[test]
    fn lowers_wave4_entry_rules_and_rejects_invalid_variants() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let bloodthirst = keyword_zone_ability(
            json!({
                "handler_id": BLOODTHIRST_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "condition": BLOODTHIRST_CONDITION,
                "counter_name": "+1/+1",
                "amount": 2,
                "rule_id": "702.54a"
            }),
            BLOODTHIRST_COVERAGE,
            &[BLOODTHIRST_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &bloodthirst).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Bloodthirst { amount: 2 }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &bloodthirst).unwrap(), None);

        let bloodthirst_x = keyword_zone_ability(
            json!({
                "handler_id": "replacement.zone.bloodthirst-x.v1",
                "schema_version": 1,
                "event": "zone.change",
                "condition": BLOODTHIRST_CONDITION,
                "counter_name": "+1/+1",
                "amount": "X",
                "rule_id": "702.54b"
            }),
            BLOODTHIRST_COVERAGE,
            &[BLOODTHIRST_CAPABILITY_ID, "counter.producer.bloodthirst_x"],
        );
        assert_eq!(lower_entry(&ctx, &bloodthirst_x).unwrap(), None);

        let sunburst_charge = keyword_zone_ability(
            json!({
                "handler_id": SUNBURST_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "charge",
                "rule_id": "702.44a"
            }),
            SUNBURST_COVERAGE,
            &[SUNBURST_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &sunburst_charge).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Sunburst {
                    counter: CounterKind::Charge,
                }
            })
        );
        let modular_sunburst_missing_caps = keyword_zone_ability(
            json!({
                "handler_id": SUNBURST_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "+1/+1",
                "rule_id": "702.44c"
            }),
            MODULAR_SUNBURST_COVERAGE,
            &[SUNBURST_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &modular_sunburst_missing_caps).unwrap(),
            None
        );

        let modular_sunburst = keyword_zone_ability(
            json!({
                "handler_id": SUNBURST_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "+1/+1",
                "rule_id": "702.44c"
            }),
            MODULAR_SUNBURST_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_MODULAR_CAPABILITY,
                SUNBURST_CAPABILITY_ID,
                MODULAR_SUNBURST_CAPABILITY_ID,
            ],
        );
        assert_eq!(
            lower_entry(&ctx, &modular_sunburst).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Sunburst {
                    counter: CounterKind::PlusOnePlusOne,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &modular_sunburst).unwrap(), None);

        let modular_sunburst_charge = keyword_zone_ability(
            json!({
                "handler_id": SUNBURST_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "charge",
                "rule_id": "702.44c"
            }),
            MODULAR_SUNBURST_COVERAGE,
            &[
                COUNTER_QUANTITY_CAPABILITY,
                COUNTER_PRODUCER_MODULAR_CAPABILITY,
                SUNBURST_CAPABILITY_ID,
                MODULAR_SUNBURST_CAPABILITY_ID,
            ],
        );
        assert!(lower_entry(&ctx, &modular_sunburst_charge).is_err());

        let multikicker = keyword_zone_ability(
            json!({
                "handler_id": MULTIKICKER_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "entry": {
                    "schema_version": 1,
                    "cost": {
                        "schema_version": 1,
                        "instance_id": "front:multikicker:line:1",
                        "requirements": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
                    },
                    "counter_name": "+1/+1"
                }
            }),
            MULTIKICKER_ENTRY_COVERAGE,
            &[MULTIKICKER_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &multikicker).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::IfMultikickedCounters {
                    counter: CounterKind::PlusOnePlusOne,
                }
            })
        );

        let riot = keyword_zone_ability(
            json!({
                "handler_id": RIOT_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "+1/+1",
                "amount": 1,
                "alternative_keyword": "haste",
                "rule_id": "702.136a"
            }),
            RIOT_COVERAGE,
            &[RIOT_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &riot).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Riot { amount: 1 }
            })
        );

        let tribute = keyword_zone_ability(
            json!({
                "handler_id": TRIBUTE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "amount": 3,
                "link_id": "tribute"
            }),
            TRIBUTE_COVERAGE,
            &[TRIBUTE_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &tribute).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Tribute {
                    amount: 3,
                    link_id: "tribute".into(),
                }
            })
        );

        let bad_tribute = keyword_zone_ability(
            json!({
                "handler_id": TRIBUTE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "amount": 3,
                "link_id": " tribute "
            }),
            TRIBUTE_COVERAGE,
            &[TRIBUTE_CAPABILITY_ID],
        );
        assert!(lower_entry(&ctx, &bad_tribute).is_err());

        let missing_cap = keyword_zone_ability(
            json!({
                "handler_id": RIOT_ENTRY_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "+1/+1",
                "amount": 1,
                "alternative_keyword": "haste",
                "rule_id": "702.136a"
            }),
            RIOT_COVERAGE,
            &[],
        );
        assert!(lower_entry(&ctx, &missing_cap).is_err());
    }

    #[test]
    fn lowers_ravenous_x_entry_without_fragment_coverage_and_rejects_variants() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let ravenous_handler = |coeff: u32, offset: u32, counter_name: &str, value_source: &str| {
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": counter_name,
                "amount_spec": {
                    "value_source": value_source,
                    "calculation": "multiply",
                    "coefficient": coeff,
                    "offset": offset,
                    "minimum": null,
                    "quantity": null
                }
            })
        };

        let ravenous = keyword_zone_ability(
            ravenous_handler(1, 0, "+1/+1", "cast_x"),
            RAVENOUS_COVERAGE,
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID, RAVENOUS_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &ravenous).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    coefficient: 1,
                    offset: 0,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &ravenous).unwrap(), None);

        let missing_rav_cap = keyword_zone_ability(
            ravenous_handler(1, 0, "+1/+1", "cast_x"),
            RAVENOUS_COVERAGE,
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &missing_rav_cap).unwrap(), None);

        let wrong_coeff = keyword_zone_ability(
            ravenous_handler(2, 0, "+1/+1", "cast_x"),
            RAVENOUS_COVERAGE,
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID, RAVENOUS_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &wrong_coeff).unwrap(), None);

        let wrong_offset = keyword_zone_ability(
            ravenous_handler(1, 1, "+1/+1", "cast_x"),
            RAVENOUS_COVERAGE,
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID, RAVENOUS_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &wrong_offset).unwrap(), None);

        let wrong_counter = keyword_zone_ability(
            ravenous_handler(1, 0, "charge", "cast_x"),
            RAVENOUS_COVERAGE,
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID, RAVENOUS_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &wrong_counter).unwrap(), None);
    }

    #[test]
    #[ignore = "requires np-lowering::lowering::instructions::counters_tokens::placement::validate_fixed_if_below_self_entry hook; keep in np-lowering"]
    fn measured_entry_requires_exact_kind_source_capability_and_threshold() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let mut ab = zone_ability(json!({
            "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID, "schema_version":1,
            "event":"zone.change", "rule_id":"614.1c", "counter_name":"+1/+1",
            "amount_spec":{"value_source":"mana_was_spent","calculation":"fixed_if_below",
                "coefficient":2,"offset":0,"minimum":1,"quantity":null}
        }), &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID]);
        assert!(matches!(lower_entry(&ctx, &ab).unwrap(), Some(AbilityKind::Entry {
            rule: EntryRule::ThresholdCounters { minimum: 1, amount: 2, .. },
        })));
        ab.handlers[0]["amount_spec"]["minimum"] = json!(2);
        assert!(lower_entry(&ctx, &ab).is_err());
        ab.handlers[0]["amount_spec"]["value_source"] = json!("mana_colors_spent");
        assert!(lower_entry(&ctx, &ab).unwrap().is_some());
        ab.handlers[0]["amount_spec"] = json!({"value_source":"max_player_creatures",
            "calculation":"multiply","coefficient":1,"offset":0,"minimum":null,"quantity":null});
        ab.handlers[0]["requires_complete_card_program"] = json!(true);
        ab.handlers[0]["counter_name"] = json!("suspect");
        assert!(lower_entry(&ctx, &ab).is_err());
        ab.capability_dependencies.push("counter.producer.public_maximum_self_entry".into());
        assert!(lower_entry(&ctx, &ab).unwrap().is_some());
        ab.handlers[0]["counter_name"] = json!("charge");
        assert!(lower_entry(&ctx, &ab).is_err());
    }

    #[test]
    fn lowers_converge_mana_colors_spent_and_bounds_scaling() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let converge_ability = |coeff: u32, offset: u32, counter_name: &str, quantity: Value| {
            zone_ability(
                json!({
                    "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "rule_id": "614.1c",
                    "counter_name": counter_name,
                    "amount_spec": {
                        "value_source": "mana_colors_spent",
                        "calculation": "multiply",
                        "coefficient": coeff,
                        "offset": offset,
                        "minimum": null,
                        "quantity": quantity
                    }
                }),
                &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
            )
        };

        let plus_one = converge_ability(1, 0, "+1/+1", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &plus_one).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Sunburst {
                    counter: CounterKind::PlusOnePlusOne,
                }
            })
        );

        let charge = converge_ability(1, 0, "charge", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &charge).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Sunburst {
                    counter: CounterKind::Charge,
                }
            })
        );

        let scaled = converge_ability(2, 0, "+1/+1", Value::Null);
        assert!(matches!(lower_entry(&ctx, &scaled).unwrap(),
            Some(AbilityKind::Entry { rule: EntryRule::MeasuredCounters {
                measure: np_card_program::artifacts::entry::EntryCounterMeasure::TwicePaidColors,
            } })));
        assert!(lower_entry(&ctx, &converge_ability(3, 0, "+1/+1", Value::Null)).is_err());
        assert!(lower_entry(&ctx, &converge_ability(2, 0, "charge", Value::Null)).is_err());

        let offset = converge_ability(1, 1, "+1/+1", Value::Null);
        assert!(lower_entry(&ctx, &offset).is_err());

        let wrong_counter = converge_ability(1, 0, "time", Value::Null);
        assert!(lower_entry(&ctx, &wrong_counter).is_err());

        let with_quantity = converge_ability(1, 0, "+1/+1", json!({"schema_version": 1}));
        assert!(lower_entry(&ctx, &with_quantity).is_err());
    }

    #[test]
    fn lowers_dynamic_self_entry_graveyard_and_all_hands_queries_and_rejects_private_hand() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let dynamic_query_ability = |quantity: Value| {
            zone_ability(
                json!({
                    "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "rule_id": "614.1c",
                    "counter_name": "+1/+1",
                    "amount_spec": {
                        "value_source": "public_query",
                        "calculation": "multiply",
                        "coefficient": 1,
                        "offset": 0,
                        "minimum": null,
                        "quantity": quantity
                    }
                }),
                &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
            )
        };

        // Undergrowth Scavenger: creature cards in all graveyards (token: false)
        let undergrowth = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "all_zones",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["graveyard"],
                "types_all": ["creature"],
                "token": false
            }
        }));
        match lower_entry(&ctx, &undergrowth).unwrap() {
            Some(AbilityKind::Entry {
                rule:
                    EntryRule::DynamicCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount:
                            AmountExpr::PublicQuery {
                                quantity,
                                read: ObjectRead::Current,
                            },
                        coefficient: 1,
                        offset: 0,
                    },
            }) => {
                assert_eq!(
                    quantity.domain,
                    QueryDomain::Graveyard {
                        scope: ZoneScope::AllPlayers
                    }
                );
                assert_eq!(quantity.predicate.token, Some(false));
            }
            other => panic!("expected graveyard all-players DynamicCounters, got {other:?}"),
        }
        assert_eq!(lower_entry(&ctx_v5, &undergrowth).unwrap(), None);

        // Golgari Grave-Troll: creature cards in controller's graveyard
        let grave_troll = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["graveyard"],
                "types_all": ["creature"]
            }
        }));
        match lower_entry(&ctx, &grave_troll).unwrap() {
            Some(AbilityKind::Entry {
                rule:
                    EntryRule::DynamicCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount:
                            AmountExpr::PublicQuery {
                                quantity,
                                read: ObjectRead::Current,
                            },
                        coefficient: 1,
                        offset: 0,
                    },
            }) => {
                assert_eq!(
                    quantity.domain,
                    QueryDomain::Graveyard {
                        scope: ZoneScope::Controller
                    }
                );
            }
            other => panic!("expected graveyard controller DynamicCounters, got {other:?}"),
        }

        // Realm Seekers: all cards in all players' hands
        let realm_seekers = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "all_zones",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["hand"]
            }
        }));
        match lower_entry(&ctx, &realm_seekers).unwrap() {
            Some(AbilityKind::Entry {
                rule:
                    EntryRule::DynamicCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount:
                            AmountExpr::PublicQuery {
                                quantity,
                                read: ObjectRead::Current,
                            },
                        coefficient: 1,
                        offset: 0,
                    },
            }) => {
                assert_eq!(
                    quantity.domain,
                    QueryDomain::Hand {
                        scope: ZoneScope::AllPlayers
                    }
                );
            }
            other => panic!("expected hand all-players DynamicCounters, got {other:?}"),
        }

        // Filtered controller hand query must remain rejected
        let private_hand = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["hand"],
                "types_all": ["creature"]
            }
        }));
        assert!(lower_entry(&ctx, &private_hand).is_err());

        // Exile domain is not permitted on DynamicCounters
        let exile_query = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "all_zones",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["exile"],
                "types_all": ["creature"]
            }
        }));
        assert!(lower_entry(&ctx, &exile_query).is_err());
    }

    #[test]
    fn lowers_exact_corpus_sunburst_and_dynamic_gy_hand_shapes_and_rejects_turn_history() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        // P3 #71 Sawtooth Thresher exact corpus JSON (no current_ability_fragment_required)
        let sawtooth = keyword_zone_ability(
            json!({
                "counter_name": "+1/+1",
                "event": "zone.change",
                "handler_id": SUNBURST_HANDLER_ID,
                "rule_id": "702.44a",
                "schema_version": 1
            }),
            &[
                "generated_oracle_ir",
                "runtime_static_handler",
                "cast_mana_color_entry_counter",
                "sunburst",
            ],
            &[SUNBURST_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &sawtooth).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Sunburst {
                    counter: CounterKind::PlusOnePlusOne,
                }
            })
        );

        let dynamic_query_ability = |quantity: Value| {
            zone_ability(
                json!({
                    "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "rule_id": "614.1c",
                    "counter_name": "+1/+1",
                    "amount_spec": {
                        "value_source": "public_query",
                        "calculation": "multiply",
                        "coefficient": 1,
                        "offset": 0,
                        "minimum": null,
                        "quantity": quantity
                    }
                }),
                &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
            )
        };

        // Realm Seekers exact corpus schema_version=5 envelope with reduction="object_count"
        let realm_seekers_v5 = dynamic_query_ability(json!({
            "schema_version": 5,
            "scope": "all_zones",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "mana_colors": [],
            "multiplier": 1,
            "offset": 0,
            "reduction": "object_count",
            "query": {
                "zones": ["hand"],
                "types_all": [],
                "types_any": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "excluded_types": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "include_phased_out": false,
                "known_to_actor": null,
                "tapped": null,
                "token": null
            }
        }));
        match lower_entry(&ctx, &realm_seekers_v5).unwrap() {
            Some(AbilityKind::Entry {
                rule:
                    EntryRule::DynamicCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount:
                            AmountExpr::PublicQuery {
                                quantity,
                                read: ObjectRead::Current,
                            },
                        coefficient: 1,
                        offset: 0,
                    },
            }) => {
                assert_eq!(
                    quantity.domain,
                    QueryDomain::Hand {
                        scope: ZoneScope::AllPlayers
                    }
                );
            }
            other => panic!("expected Realm Seekers v5 all-hands DynamicCounters, got {other:?}"),
        }

        // Academy Elite: types_any ["instant", "sorcery"] in all graveyards
        let academy_elite = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "all_zones",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["graveyard"],
                "types_any": ["instant", "sorcery"]
            }
        }));
        assert!(matches!(
            lower_entry(&ctx, &academy_elite).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    amount: AmountExpr::PublicQuery { quantity, .. },
                    ..
                }
            }) if quantity.domain == QueryDomain::Graveyard { scope: ZoneScope::AllPlayers }
        ));

        // Diregraf Colossus: subtypes_all ["zombie"] in controller graveyard
        let diregraf = dynamic_query_ability(json!({
            "schema_version": 1,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "query": {
                "zones": ["graveyard"],
                "subtypes_all": ["zombie"]
            }
        }));
        assert!(matches!(
            lower_entry(&ctx, &diregraf).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    amount: AmountExpr::PublicQuery { quantity, .. },
                    ..
                }
            }) if quantity.domain == QueryDomain::Graveyard { scope: ZoneScope::Controller }
        ));

        // Inferno Project sums the mana values of instant and sorcery cards in the controller's graveyard.
        let inferno_project = dynamic_query_ability(json!({
            "schema_version": 2,
            "scope": "controller_zone",
            "counter_name": null,
            "exclude_source": false,
            "exclude_attached_object": false,
            "mana_colors": [],
            "multiplier": 1,
            "offset": 0,
            "reduction": "total_mana_value",
            "query": {
                "zones": ["graveyard"],
                "types_any": ["instant", "sorcery"],
                "token": false
            }
        }));
        assert!(matches!(
            lower_entry(&ctx, &inferno_project).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery { quantity, read: ObjectRead::Current },
                    coefficient: 1, offset: 0,
                },
            }) if quantity == (QueryQuantity {
                domain: QueryDomain::Graveyard { scope: ZoneScope::Controller },
                predicate: ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Graveyard],
                    types_any: vec![np_card_program::artifacts::CardType::Instant,
                        np_card_program::artifacts::CardType::Sorcery],
                    token: Some(false), ..Default::default()
                },
                reduction: QueryReduction::SumManaValue,
            })
        ));
        let mut hidden = inferno_project.clone();
        hidden.handlers[0]["amount_spec"]["quantity"]["query"]["zones"] = json!(["library"]);
        assert!(lower_entry(&ctx, &hidden).is_err());

        // Voracious Wurm / Cryptborn Horror / Storm Entity lower to exact TurnHistory metrics.
        // Self-exclusion for `TurnMetric::SpellsCast` on `origin == Zone::Stack` is live in
        // `events/entry_precommit.rs::resolve_dynamic_entry_counters`.
        let dynamic_source_ability = |source: &str, quantity: Value| {
            zone_ability(
                json!({
                    "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "rule_id": "614.1c",
                    "counter_name": "+1/+1",
                    "amount_spec": {
                        "value_source": source,
                        "calculation": "multiply",
                        "coefficient": 1,
                        "offset": 0,
                        "minimum": null,
                        "quantity": quantity
                    }
                }),
                &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
            )
        };

        let voracious_wurm = dynamic_source_ability("controller_life_gained", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &voracious_wurm).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                                scope: ZoneScope::Controller,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        read: ObjectRead::Current,
                    },
                    coefficient: 1,
                    offset: 0,
                }
            })
        );
        assert!(
            lower_entry(
                &ctx,
                &dynamic_source_ability("controller_life_gained", json!({}))
            )
            .is_err()
        );

        let cryptborn_horror = dynamic_source_ability("opponents_life_lost", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &cryptborn_horror).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                                scope: ZoneScope::Opponent,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        read: ObjectRead::Current,
                    },
                    coefficient: 1,
                    offset: 0,
                }
            })
        );
        assert!(
            lower_entry(
                &ctx,
                &dynamic_source_ability("opponents_life_lost", json!({}))
            )
            .is_err()
        );

        let storm_entity = dynamic_source_ability("other_spells_cast", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &storm_entity).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                                scope: ZoneScope::AllPlayers,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        read: ObjectRead::Current,
                    },
                    coefficient: 1,
                    offset: 0,
                }
            })
        );
        assert!(
            lower_entry(&ctx, &dynamic_source_ability("other_spells_cast", json!({}))).is_err()
        );

        let bone_devourer = dynamic_source_ability("creatures_died", Value::Null);
        assert_eq!(
            lower_entry(&ctx, &bone_devourer).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                                scope: ZoneScope::AllPlayers,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        },
                        read: ObjectRead::Current,
                    },
                    coefficient: 1,
                    offset: 0,
                }
            })
        );
        assert!(lower_entry(&ctx, &dynamic_source_ability("creatures_died", json!({}))).is_err());

        // replacement.zone.self-tapped-counter-entry.v2 emits stacked
        // `[EntryRule::Tapped, EntryRule::Counters]` via `lower_entry_rules`.
        let vivid_marsh_v2 = zone_ability(
            json!({
                "handler_id": "replacement.zone.self-tapped-counter-entry.v2",
                "schema_version": 2,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "charge",
                "amount": 2,
                "optional": false
            }),
            &[],
        );
        assert!(lower_entry(&ctx, &vivid_marsh_v2).is_err());
        assert_eq!(
            lower_entry_rules(&ctx, &vivid_marsh_v2).unwrap(),
            Some(vec![
                AbilityKind::Entry {
                    rule: EntryRule::Tapped,
                },
                AbilityKind::Entry {
                    rule: EntryRule::Counters {
                        counter: CounterKind::Charge,
                        amount: 2,
                    },
                },
            ])
        );

        let depletion_v2 = zone_ability(
            json!({
                "handler_id": "replacement.zone.self-tapped-counter-entry.v2",
                "schema_version": 2,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "depletion",
                "amount": 2,
                "optional": false
            }),
            &[],
        );
        assert!(lower_entry(&ctx, &depletion_v2).is_err());
        assert_eq!(
            lower_entry_rules(&ctx, &depletion_v2).unwrap(),
            Some(vec![
                AbilityKind::Entry {
                    rule: EntryRule::Tapped,
                },
                AbilityKind::Entry {
                    rule: EntryRule::Counters {
                        counter: CounterKind::Depletion,
                        amount: 2,
                    },
                },
            ])
        );
    }

    #[test]
    #[ignore = "requires np-lowering::lowering::instructions::counters_tokens::placement::validate_fixed_if_at_least_self_entry hook; keep in np-lowering"]
    fn wave7m_entry_owner_corpus_checks_and_fail_closed_guards() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        // Undergrowth Scavenger exact corpus shape: all graveyards creature count
        let undergrowth = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "+1/+1",
                "amount_spec": {
                    "value_source": "public_query",
                    "calculation": "multiply",
                    "coefficient": 1,
                    "offset": 0,
                    "minimum": null,
                    "quantity": {
                        "schema_version": 1,
                        "scope": "all_zones",
                        "counter_name": null,
                        "exclude_source": false,
                        "exclude_attached_object": false,
                        "query": {
                            "zones": ["graveyard"],
                            "types_all": ["creature"],
                            "types_any": [],
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "colors_all": [],
                            "colors_any": [],
                            "keywords_all": [],
                            "excluded_types": [],
                            "controller": null,
                            "owner": null,
                            "exclude_ref": null,
                            "include_phased_out": false,
                            "known_to_actor": null,
                            "tapped": null,
                            "token": false
                        }
                    }
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert!(matches!(
            lower_entry(&ctx, &undergrowth).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DynamicCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::PublicQuery { quantity, .. },
                    coefficient: 1,
                    offset: 0,
                }
            }) if quantity.domain == QueryDomain::Graveyard { scope: ZoneScope::AllPlayers }
        ));

        // Two counters per color use the scaled measure.
        let glinting = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "+1/+1",
                "amount_spec": {
                    "value_source": "mana_colors_spent",
                    "calculation": "multiply",
                    "coefficient": 2,
                    "offset": 0,
                    "minimum": null,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &glinting).unwrap(), Some(AbilityKind::Entry {
            rule: EntryRule::MeasuredCounters {
                measure: np_card_program::artifacts::entry::EntryCounterMeasure::TwicePaidColors,
            },
        }));

        // A crystal counter for each color has a distinct measured type.
        let prism_array = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "crystal",
                "amount_spec": {
                    "value_source": "mana_colors_spent",
                    "calculation": "multiply",
                    "coefficient": 1,
                    "offset": 0,
                    "minimum": null,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(lower_entry(&ctx, &prism_array).unwrap(), Some(AbilityKind::Entry {
            rule: EntryRule::MeasuredCounters {
                measure: np_card_program::artifacts::entry::EntryCounterMeasure::PaidColors,
            },
        }));

        // Gravetiller Wurm: fixed_if_at_least now lowers to EntryRule::ThresholdCounters
        let gravetiller = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "+1/+1",
                "amount_spec": {
                    "value_source": "creatures_died",
                    "calculation": "fixed_if_at_least",
                    "coefficient": 4,
                    "offset": 0,
                    "minimum": 1,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &gravetiller).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ThresholdCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 4,
                    source: np_card_program::artifacts::entry::ThresholdEntrySource::CreaturesDied,
                    minimum: 1,
                    comparison: np_card_program::artifacts::entry::ThresholdEntryComparison::AtLeast,
                }
            })
        );

        // Phoenix of Ash: Escape rule 702.138c now lowers to ThresholdEntrySource::Escaped
        let phoenix = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "702.138c",
                "counter_name": "+1/+1",
                "amount_spec": {
                    "value_source": "escaped",
                    "calculation": "fixed_if_at_least",
                    "coefficient": 1,
                    "offset": 0,
                    "minimum": 1,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &phoenix).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ThresholdCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 1,
                    source: np_card_program::artifacts::entry::ThresholdEntrySource::Escaped,
                    minimum: 1,
                    comparison: np_card_program::artifacts::entry::ThresholdEntryComparison::AtLeast,
                }
            })
        );

        // Adamant uses the actual mana spent on this cast, including generic costs.
        let vantress = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "+1/+1",
                "requires_complete_card_program": true,
                "amount_spec": {
                    "value_source": "mana_of_color_spent",
                    "mana_color": "U",
                    "calculation": "fixed_if_at_least",
                    "coefficient": 1,
                    "offset": 0,
                    "minimum": 3,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        for (symbol, color) in [
            ("W", ManaColor::White), ("U", ManaColor::Blue), ("B", ManaColor::Black),
            ("R", ManaColor::Red), ("G", ManaColor::Green),
        ] {
            let mut ability = vantress.clone();
            ability.handlers[0]["amount_spec"]["mana_color"] = json!(symbol);
            assert_eq!(lower_entry(&ctx, &ability).unwrap(), Some(AbilityKind::Entry {
                rule: EntryRule::ThresholdCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 1,
                    source: np_card_program::artifacts::entry::ThresholdEntrySource::ManaOfColorSpent(color),
                    minimum: 3,
                    comparison: np_card_program::artifacts::entry::ThresholdEntryComparison::AtLeast,
                }
            }));
        }
        for (field, value) in [
            ("mana_color", json!("C")), ("minimum", json!(2)), ("offset", json!(1)),
            ("coefficient", json!(2)), ("calculation", json!("paid_green_pairs")),
            ("value_source", json!("mana_colors_spent")), ("unexpected", json!(true)),
        ] {
            let mut invalid = vantress.clone();
            invalid.handlers[0]["amount_spec"][field] = value;
            assert!(lower_entry(&ctx, &invalid).is_err());
        }

        // Head of the Hunt: external battlefield zone.change returns Ok(None)
        let mut head = zone_ability(
            json!({
                "handler_id": "replacement.zone.graveyard-exile-token-trigger.v1",
                "schema_version": 1,
                "event": "zone.change"
            }),
            &[],
        );
        head.active_zone = "battlefield".into();
        assert_eq!(lower_entry(&ctx, &head).unwrap(), None);
    }

    #[test]
    fn sacrifice_land_entry_keeps_subtype_and_tap_constraints() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let mut ability = zone_ability(json!({
            "handler_id": "replacement.zone.entry-basic-land-sacrifice.v1",
            "schema_version": 1, "event": "zone.change", "subtype": "island", "requires_untapped": true
        }), &["zone.change.destination_replacement","zone.entry.sacrifice_basic_subtype_or_graveyard"]);
        assert_eq!(lower_entry(&ctx, &ability).unwrap(), Some(AbilityKind::Entry {
            rule: EntryRule::SacrificeLandAsEntry { subtype: BasicLandType::Island, untapped: true },
        }));
        ability.handlers[0]["subtype"] = json!("gate");
        assert!(lower_entry(&ctx, &ability).is_err());
        ability.handlers[0]["subtype"] = json!("plains");
        ability.handlers[0]["requires_untapped"] = json!("true");
        assert!(lower_entry(&ctx, &ability).is_err());
    }

    #[test]
    fn lowers_tapped_choose_color_composition_and_rejects_exclusions_or_v5() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let room_of_refuge = AbilityIR {
            key: "room".into(),
            ability_id: "room".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "current_ability_fragment_required".into(),
            ],
            capability_dependencies: vec![
                "zone.entry.color_designation_composition".into(),
                ENTRY_DESIGNATION_CAPABILITY.into(),
                "zone.entry.tapped_state".into(),
            ],
            handlers: vec![
                json!({
                    "condition": {"controlled_basic_types_any": [], "minimum_opponents": null},
                    "event": "zone.change",
                    "handler_id": ENTRY_STATE_HANDLER_ID,
                    "instruction": {"optional_life": 0, "tapped": true},
                    "schema_version": 1,
                    "source_relation": "affected_object",
                    "subject": {"types_all": []}
                }),
                json!({
                    "designation": "color",
                    "event": "zone.change",
                    "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
                    "schema_version": 1
                }),
            ],
            ..AbilityIR::default()
        };

        assert_eq!(
            lower_entry_rules(&ctx, &room_of_refuge).unwrap(),
            Some(vec![
                AbilityKind::Entry {
                    rule: EntryRule::Tapped,
                },
                AbilityKind::Entry {
                    rule: EntryRule::ChooseColor,
                },
            ])
        );
        // Schema-v6 gated
        assert_eq!(lower_entry_rules(&ctx_v5, &room_of_refuge).unwrap(), None);

        // Thriving Isle color exclusion now lowers on v6 and stays rejected on v5
        let mut thriving = room_of_refuge.clone();
        thriving.handlers[1] = json!({
            "designation": "color",
            "event": "zone.change",
            "excluded_color": "U",
            "handler_id": ENTRY_COLOR_EXCLUSION_HANDLER_ID,
            "schema_version": 2
        });
        assert_eq!(
            lower_entry_rules(&ctx, &thriving).unwrap(),
            Some(vec![
                AbilityKind::Entry {
                    rule: EntryRule::Tapped,
                },
                AbilityKind::Entry {
                    rule: EntryRule::ChooseColorExcluding {
                        excluded: ManaColor::Blue,
                    },
                },
            ])
        );
        assert_eq!(lower_entry_rules(&ctx_v5, &thriving).unwrap(), None);

        // Missing composition capability must stay fail-closed
        let mut missing_cap = room_of_refuge.clone();
        missing_cap.capability_dependencies = vec![
            ENTRY_DESIGNATION_CAPABILITY.into(),
            "zone.entry.tapped_state".into(),
        ];
        assert_eq!(lower_entry_rules(&ctx, &missing_cap).unwrap(), None);

        // Non-color designation must stay fail-closed
        let mut wrong_desig = room_of_refuge.clone();
        wrong_desig.handlers[1] = json!({
            "designation": "creature_type",
            "event": "zone.change",
            "handler_id": ENTRY_DESIGNATION_HANDLER_ID,
            "schema_version": 1
        });
        assert_eq!(lower_entry_rules(&ctx, &wrong_desig).unwrap(), None);

        // Conditional tapped entry must stay fail-closed in this composition
        let mut conditional_tap = room_of_refuge;
        conditional_tap.handlers[0] = json!({
            "condition": {"controlled_basic_types_any": [], "minimum_opponents": null},
            "event": "zone.change",
            "handler_id": ENTRY_STATE_HANDLER_ID,
            "instruction": {"optional_life": 2, "tapped": true},
            "schema_version": 1,
            "source_relation": "affected_object",
            "subject": {"types_all": ["land"]}
        });
        assert_eq!(lower_entry_rules(&ctx, &conditional_tap).unwrap(), None);
    }

    #[test]
    fn lowers_color_exclusion_single_and_rejects_invalid_color_or_v5() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let citadel_gate = AbilityIR {
            key: "citadel".into(),
            ability_id: "citadel".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "current_ability_fragment_required".into(),
            ],
            capability_dependencies: vec![
                ENTRY_COLOR_DESIGNATION_COMPOSITION_CAPABILITY.into(),
                ENTRY_DESIGNATION_CAPABILITY.into(),
            ],
            handlers: vec![json!({
                "designation": "color",
                "event": "zone.change",
                "excluded_color": "W",
                "handler_id": ENTRY_COLOR_EXCLUSION_HANDLER_ID,
                "schema_version": 2
            })],
            ..AbilityIR::default()
        };

        assert_eq!(
            lower_entry(&ctx, &citadel_gate).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ChooseColorExcluding {
                    excluded: ManaColor::White,
                },
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &citadel_gate).unwrap(), None);

        let mut colorless = citadel_gate.clone();
        colorless.handlers[0]["excluded_color"] = json!("C");
        assert!(lower_entry(&ctx, &colorless).is_err());

        let mut missing_cap = citadel_gate;
        missing_cap.capability_dependencies = vec![ENTRY_DESIGNATION_CAPABILITY.into()];
        assert!(lower_entry(&ctx, &missing_cap).is_err());
    }

    #[test]
    fn lowers_devour_entry_variants_and_rejects_invalid_shapes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make = |quality: Value, multiplier: Value| AbilityIR {
            key: "devour".into(),
            ability_id: "devour".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "typed_devour_entry".into(),
                "current_ability_fragment_required".into(),
            ],
            capability_dependencies: vec![
                COUNTER_QUANTITY_CAPABILITY.into(),
                DEVOUR_ENTRY_CAPABILITY.into(),
            ],
            handlers: vec![json!({
                "devour": {
                    "multiplier": multiplier,
                    "quality": quality,
                    "schema_version": 1
                },
                "event": "zone.change",
                "handler_id": DEVOUR_ENTRY_HANDLER_ID,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };

        assert_eq!(
            lower_entry(&ctx, &make(json!("creature"), json!(2))).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Devour {
                    quality: DevourQuality::Creature,
                    multiplier: DevourMultiplier::Fixed(2),
                },
            })
        );
        assert_eq!(
            lower_entry(&ctx, &make(json!("artifact"), json!(1))).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Devour {
                    quality: DevourQuality::Artifact,
                    multiplier: DevourMultiplier::Fixed(1),
                },
            })
        );
        assert_eq!(
            lower_entry(&ctx, &make(json!("food"), json!(3))).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Devour {
                    quality: DevourQuality::Food,
                    multiplier: DevourMultiplier::Fixed(3),
                },
            })
        );
        assert_eq!(
            lower_entry(&ctx, &make(json!("creature"), json!("devoured_count"))).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::Devour {
                    quality: DevourQuality::Creature,
                    multiplier: DevourMultiplier::DevouredCount,
                },
            })
        );
        assert_eq!(
            lower_entry(&ctx_v5, &make(json!("creature"), json!(1))).unwrap(),
            None
        );

        // Non-creature devoured_count must fail validation
        assert!(lower_entry(&ctx, &make(json!("artifact"), json!("devoured_count"))).is_err());

        // Missing typed_devour_entry coverage must fail
        let mut missing_cov = make(json!("creature"), json!(1));
        missing_cov.coverage.retain(|c| c != "typed_devour_entry");
        assert!(lower_entry(&ctx, &missing_cov).is_err());

        // Missing capability must fail
        let mut missing_cap = make(json!("creature"), json!(1));
        missing_cap.capability_dependencies = vec![COUNTER_QUANTITY_CAPABILITY.into()];
        assert!(lower_entry(&ctx, &missing_cap).is_err());
    }

    #[test]
    fn lowers_amplify_entry_and_rejects_invalid_shapes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make = |multiplier: Value| AbilityIR {
            key: "amplify".into(),
            ability_id: "amplify".into(),
            event: "zone.change".into(),
            active_zone: "all".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "typed_amplify_entry".into(),
                "current_ability_fragment_required".into(),
            ],
            capability_dependencies: vec![
                COUNTER_QUANTITY_CAPABILITY.into(),
                AMPLIFY_ENTRY_CAPABILITY.into(),
            ],
            handlers: vec![json!({
                "amplify": {
                    "multiplier": multiplier,
                    "schema_version": 1
                },
                "event": "zone.change",
                "handler_id": AMPLIFY_ENTRY_HANDLER_ID,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };

        for m in [0u32, 1, 2, 3] {
            assert_eq!(
                lower_entry(&ctx, &make(json!(m))).unwrap(),
                Some(AbilityKind::Entry {
                    rule: EntryRule::Amplify { multiplier: m },
                })
            );
        }
        assert_eq!(lower_entry(&ctx_v5, &make(json!(1))).unwrap(), None);

        let mut missing_cov = make(json!(1));
        missing_cov.coverage.retain(|c| c != "typed_amplify_entry");
        assert!(lower_entry(&ctx, &missing_cov).is_err());

        let mut missing_cap = make(json!(1));
        missing_cap.capability_dependencies = vec![COUNTER_QUANTITY_CAPABILITY.into()];
        assert!(lower_entry(&ctx, &missing_cap).is_err());
    }

    #[test]
    #[ignore = "requires np-lowering::lowering::instructions::counters_tokens::placement::validate_fixed_if_at_least_self_entry hook; keep in np-lowering"]
    fn wave8m_validates_and_fails_closed_fixed_if_at_least_and_read_ahead() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let fixed_if_at_least = zone_ability(
            json!({
                "handler_id": DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "rule_id": "614.1c",
                "counter_name": "+1/+1",
                "amount_spec": {
                    "value_source": "creatures_died",
                    "calculation": "fixed_if_at_least",
                    "coefficient": 4,
                    "offset": 0,
                    "minimum": 1,
                    "quantity": null
                }
            }),
            &[DYNAMIC_SELF_ENTRY_CAPABILITY_ID],
        );
        assert_eq!(
            lower_entry(&ctx, &fixed_if_at_least).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ThresholdCounters {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 4,
                    source: np_card_program::artifacts::entry::ThresholdEntrySource::CreaturesDied,
                    minimum: 1,
                    comparison: np_card_program::artifacts::entry::ThresholdEntryComparison::AtLeast,
                }
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &fixed_if_at_least).unwrap(), None);

        let mut bad_offset = fixed_if_at_least.clone();
        bad_offset.handlers[0]["amount_spec"]["offset"] = json!(1);
        let bad_err = lower_entry(&ctx, &bad_offset).unwrap_err();
        assert!(bad_err.message.contains("offset: 0"));

        let read_ahead_handler = json!({
            "handler_id": np_lower_layouts::saga::READ_AHEAD_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "714.3b",
            "counter_name": "lore",
            "chapter_numbers": [1, 2, 3]
        });
        let read_ahead_with_fragment = zone_ability(read_ahead_handler.clone(), &[]);
        assert_eq!(
            lower_entry(&ctx, &read_ahead_with_fragment).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ReadAhead {
                    chapters: vec![1, 2, 3],
                },
            })
        );
        assert_eq!(
            lower_entry(&ctx_v5, &read_ahead_with_fragment).unwrap(),
            None
        );

        let read_ahead_envelope = keyword_zone_ability(read_ahead_handler.clone(), &[], &[]);
        assert_eq!(
            lower_entry(&ctx, &read_ahead_envelope).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ReadAhead {
                    chapters: vec![1, 2, 3],
                },
            })
        );
        assert_eq!(lower_entry(&ctx_v5, &read_ahead_envelope).unwrap(), None);

        let mut bad_counter = read_ahead_with_fragment;
        bad_counter.handlers[0]["counter_name"] = json!("loyalty");
        let bad_ra_err = lower_entry(&ctx, &bad_counter).unwrap_err();
        assert!(bad_ra_err.message.contains("counter_name must equal lore"));
    }

    fn battlefield_zone_ability(handler: Value, capabilities: &[&str]) -> AbilityIR {
        AbilityIR {
            event: "zone.change".into(),
            active_zone: "battlefield".into(),
            handlers: vec![handler],
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_battlefield_external_entry_tapped_replacement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let ability = battlefield_zone_ability(
            json!({
                "handler_id": EXTERNAL_ENTRY_TAPPED_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "source_relation": "opponents",
                "types_any": ["artifact", "creature"]
            }),
            &[EXTERNAL_ENTRY_TAPPED_CAPABILITY],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &ability).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryTapped {
                    source_relation: ExternalEntryRelation::Opponents,
                    types_any: vec!["artifact".into(), "creature".into()],
                    subject_queries: vec![],
                },
            })
        );
        // Must not leak into self-entry path (`active_zone == "all"`)
        assert_eq!(lower_entry(&ctx, &ability).unwrap(), None);
        // Gated to schema v6
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx_v5, &ability).unwrap(),
            None
        );

        let empty_types = battlefield_zone_ability(
            json!({
                "handler_id": EXTERNAL_ENTRY_TAPPED_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "source_relation": "all",
                "types_any": []
            }),
            &[EXTERNAL_ENTRY_TAPPED_CAPABILITY],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &empty_types).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryTapped {
                    source_relation: ExternalEntryRelation::All,
                    types_any: vec![],
                    subject_queries: vec![],
                },
            })
        );

        // Missing capability fails closed
        let mut missing_cap = ability.clone();
        missing_cap.capability_dependencies.clear();
        assert!(lower_battlefield_zone_replacement(&ctx, &missing_cap).is_err());

        // Unsorted types_any fails closed
        let mut unsorted = ability.clone();
        unsorted.handlers[0]["types_any"] = json!(["creature", "artifact"]);
        assert!(lower_battlefield_zone_replacement(&ctx, &unsorted).is_err());

        // Non-permanent card type fails closed
        let mut bad_type = ability;
        bad_type.handlers[0]["types_any"] = json!(["instant"]);
        assert!(lower_battlefield_zone_replacement(&ctx, &bad_type).is_err());
    }

    #[test]
    fn lowers_battlefield_external_entry_counter_replacement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make = |spec: Value| {
            battlefield_zone_ability(
                json!({
                    "handler_id": EXTERNAL_ENTRY_COUNTER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "entry_counter": spec
                }),
                &[EXTERNAL_ENTRY_COUNTER_CAPABILITY, COUNTER_QUANTITY_CAPABILITY],
            )
        };

        let fixed_one = make(json!({
            "schema_version": 1,
            "amount_source": "fixed_one",
            "required_subtype": null,
            "excluded_subtype": null,
            "add_mutant": false
        }));
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &fixed_one).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::FixedOne,
                    required_subtype: None,
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: false,
                },
            })
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx_v5, &fixed_one).unwrap(),
            None
        );

        let subtype_only = make(json!({
            "schema_version": 2,
            "amount_source": "fixed_one",
            "required_subtype": "Sliver",
            "excluded_subtype": null,
            "add_mutant": false
        }));
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &subtype_only).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::FixedOne,
                    required_subtype: Some("sliver".into()),
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: false,
                },
            })
        );

        let colorless_two = make(json!({
            "schema_version": 3,
            "amount_source": "fixed_two",
            "required_subtype": null,
            "excluded_subtype": null,
            "add_mutant": false
        }));
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &colorless_two).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::FixedTwo,
                    required_subtype: None,
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: false,
                },
            })
        );

        let loyalty = make(json!({
            "schema_version": 4,
            "amount_source": "fixed_one_loyalty",
            "required_subtype": null,
            "excluded_subtype": null,
            "add_mutant": false
        }));
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &loyalty).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::FixedOneLoyalty,
                    required_subtype: None,
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: false,
                },
            })
        );

        let mutant = make(json!({
            "schema_version": 1,
            "amount_source": "source_power",
            "required_subtype": null,
            "excluded_subtype": null,
            "add_mutant": true
        }));
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &mutant).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::SourcePower,
                    required_subtype: None,
                    excluded_subtype: None,
                    add_mutant: true,
                    nontoken_only: false,
                },
            })
        );

        // Both required and excluded subtypes rejected
        let both_subtypes = make(json!({
            "schema_version": 1,
            "amount_source": "fixed_one",
            "required_subtype": "elf",
            "excluded_subtype": "goblin",
            "add_mutant": false
        }));
        assert!(lower_battlefield_zone_replacement(&ctx, &both_subtypes).is_err());

        // Mismatched version for fixed_two rejected
        let bad_v = make(json!({
            "schema_version": 1,
            "amount_source": "fixed_two",
            "required_subtype": null,
            "excluded_subtype": null,
            "add_mutant": false
        }));
        assert!(lower_battlefield_zone_replacement(&ctx, &bad_v).is_err());

        // Missing capability fails closed
        let mut missing_cap = fixed_one;
        missing_cap.capability_dependencies = vec![EXTERNAL_ENTRY_COUNTER_CAPABILITY.into()];
        assert!(lower_battlefield_zone_replacement(&ctx, &missing_cap).is_err());
    }

    #[test]
    fn lowers_battlefield_graveyard_exile_replacement() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let make = |scope: &str| {
            battlefield_zone_ability(
                json!({
                    "handler_id": GRAVEYARD_EXILE_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "subject": {
                        "schema_version": 1,
                        "scope": scope
                    },
                    "destination": "exile"
                }),
                &[GRAVEYARD_EXILE_CAPABILITY, DESTINATION_REPLACEMENT_CAPABILITY],
            )
        };

        for (raw, expected) in [
            ("card_or_token", GraveyardExileScope::CardOrToken),
            ("opponent_card", GraveyardExileScope::OpponentCard),
            ("permanent", GraveyardExileScope::Permanent),
            (
                "opponent_creature_card",
                GraveyardExileScope::OpponentCreatureCard,
            ),
            (
                "instant_or_sorcery_card",
                GraveyardExileScope::InstantOrSorceryCard,
            ),
            (
                "opponent_controlled_creature",
                GraveyardExileScope::OpponentControlledCreature,
            ),
            ("source_dies", GraveyardExileScope::SourceDies),
        ] {
            let ability = make(raw);
            assert_eq!(
                lower_battlefield_zone_replacement(&ctx, &ability).unwrap(),
                Some(AbilityKind::Entry {
                    rule: EntryRule::GraveyardExileReplacement { scope: expected },
                })
            );
            assert_eq!(
                lower_battlefield_zone_replacement(&ctx_v5, &ability).unwrap(),
                None
            );
        }

        // Nontoken subject requires immediate token result and fails closed here
        let nontoken = make("opponent_controlled_nontoken_creature");
        assert!(lower_battlefield_zone_replacement(&ctx, &nontoken).is_err());

        // Non-exile destination fails closed
        let mut bad_dest = make("card_or_token");
        bad_dest.handlers[0]["destination"] = json!("hand");
        assert!(lower_battlefield_zone_replacement(&ctx, &bad_dest).is_err());

        // Missing capability fails closed
        let mut missing_cap = make("card_or_token");
        missing_cap.capability_dependencies = vec![GRAVEYARD_EXILE_CAPABILITY.into()];
        assert!(lower_battlefield_zone_replacement(&ctx, &missing_cap).is_err());

        // active_zone == "all" is ignored by battlefield helper
        let mut all_zone = make("card_or_token");
        all_zone.active_zone = "all".into();
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &all_zone).unwrap(),
            None
        );
    }

    #[test]
    fn lowers_w7_016_battlefield_zone_change_replacements() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        // external-entry-state.v2 (Thalia, Heretic Cathar / Archon of Emeria)
        let thalia = battlefield_zone_ability(
            json!({
                "handler_id": EXTERNAL_ENTRY_STATE_V2_HANDLER_ID,
                "schema_version": 2,
                "event": "zone.change",
                "source_relation": "opponents",
                "source_tapped": null,
                "exclude_source": false,
                "tapped": true,
                "subject_queries": [
                    {
                        "colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                        "keywords_all": [], "known_to_actor": null, "owner": null,
                        "subtypes_all": [], "supertypes_all": [], "tapped": null,
                        "token": null, "types_all": ["creature"], "types_any": [],
                        "zones": ["battlefield"]
                    },
                    {
                        "colorless": null, "colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [],
                        "excluded_supertypes": ["basic"], "excluded_types": [],
                        "include_phased_out": false, "keywords_all": [], "keywords_none": [],
                        "known_to_actor": null, "minimum_color_count": null,
                        "numeric_characteristic": null, "owner": null, "state_predicate": null,
                        "subtypes_all": [], "subtypes_any": [], "supertypes_all": [],
                        "tapped": null, "token": null, "types_all": ["land"], "types_any": [],
                        "zones": ["battlefield"]
                    }
                ]
            }),
            &[EXTERNAL_ENTRY_STATE_V2_CAPABILITY],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &thalia).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryTapped {
                    source_relation: ExternalEntryRelation::Opponents,
                    types_any: vec![],
                    subject_queries: vec![
                        ExternalEntrySubjectQuery {
                            types_all: vec!["creature".into()],
                            excluded_supertypes: vec![],
                        },
                        ExternalEntrySubjectQuery {
                            types_all: vec!["land".into()],
                            excluded_supertypes: vec!["basic".into()],
                        },
                    ],
                },
            })
        );
        // Non-default filter fails closed
        let mut bad_filter = thalia.clone();
        bad_filter.handlers[0]["subject_queries"][0]["token"] = json!(false);
        assert!(lower_battlefield_zone_replacement(&ctx, &bad_filter).is_err());

        // static-source-damage-death-exile.v1 (self & enchanted_creature)
        for (raw_scope, expected) in [
            ("self", GraveyardExileScope::DamagedBySelfThisTurn),
            (
                "enchanted_creature",
                GraveyardExileScope::DamagedByEnchantedCreatureThisTurn,
            ),
        ] {
            let ab = battlefield_zone_ability(
                json!({
                    "handler_id": STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER_ID,
                    "schema_version": 1,
                    "event": "zone.change",
                    "dealer_scope": raw_scope,
                    "destination": "exile"
                }),
                &[
                    STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
                    DESTINATION_REPLACEMENT_CAPABILITY,
                    SOURCE_DAMAGE_DEATH_HISTORY_CAPABILITY,
                ],
            );
            assert_eq!(
                lower_battlefield_zone_replacement(&ctx, &ab).unwrap(),
                Some(AbilityKind::Entry {
                    rule: EntryRule::GraveyardExileReplacement { scope: expected },
                })
            );
        }

        // noncast-creature-entry-exile.v1 (Containment Priest)
        let priest = battlefield_zone_ability(
            json!({
                "handler_id": NONCAST_CREATURE_ENTRY_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "nontoken_only": true
            }),
            &[
                NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
                DESTINATION_REPLACEMENT_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &priest).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::NoncastCreatureEntryExile {
                    nontoken_only: true,
                },
            })
        );

        // external-nontoken-death-count-entry-counter.v4 (Gorma, the Gullet)
        let gorma = battlefield_zone_ability(
            json!({
                "handler_id": EXTERNAL_ENTRY_DEATH_COUNT_V4_HANDLER_ID,
                "schema_version": 4,
                "event": "zone.change",
                "entry_counter": {
                    "schema_version": 1,
                    "amount_source": "controller_creature_deaths_this_turn",
                    "required_subtype": null,
                    "excluded_subtype": null,
                    "add_mutant": false
                }
            }),
            &[
                EXTERNAL_ENTRY_COUNTER_CAPABILITY,
                COUNTER_QUANTITY_CAPABILITY,
                EXTERNAL_ENTRY_DEATH_COUNT_CAPABILITY,
                EXTERNAL_ENTRY_NONTOKEN_CREATURE_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &gorma).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn,
                    required_subtype: None,
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: true,
                },
            })
        );

        // external-subtype-count-entry-counter.v5 (Giada, Font of Hope)
        let giada = battlefield_zone_ability(
            json!({
                "handler_id": EXTERNAL_ENTRY_SUBTYPE_COUNT_V5_HANDLER_ID,
                "schema_version": 5,
                "event": "zone.change",
                "entry_counter": {
                    "schema_version": 1,
                    "amount_source": "controlled_subtype_already_present",
                    "required_subtype": "angel",
                    "excluded_subtype": null,
                    "add_mutant": false
                }
            }),
            &[
                EXTERNAL_ENTRY_COUNTER_CAPABILITY,
                COUNTER_QUANTITY_CAPABILITY,
                EXTERNAL_ENTRY_SUBTYPE_COUNT_CAPABILITY,
            ],
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &giada).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent,
                    required_subtype: Some("angel".into()),
                    excluded_subtype: None,
                    add_mutant: false,
                    nontoken_only: false,
                },
            })
        );
    }

    #[test]
    fn lower_battlefield_entry_state_controlled_lands_untapped() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let ability = battlefield_zone_ability(
            json!({
                "handler_id": ENTRY_STATE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "source_relation": "controller",
                "subject": { "types_all": ["land"] },
                "instruction": { "tapped": false, "optional_life": 0 }
            }),
            &[],
        );

        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &ability).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ControlledLandsEnterUntapped,
            })
        );
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx_v5, &ability).unwrap(),
            None
        );

        // Non-matching shapes stay untouched / fail-closed
        let mut tapped = ability.clone();
        tapped.handlers[0]["instruction"]["tapped"] = json!(true);
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &tapped).unwrap(),
            None
        );

        let mut life = ability.clone();
        life.handlers[0]["instruction"]["optional_life"] = json!(2);
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &life).unwrap(),
            None
        );

        let mut opponent = ability.clone();
        opponent.handlers[0]["source_relation"] = json!("opponents");
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &opponent).unwrap(),
            None
        );

        let mut creature = ability.clone();
        creature.handlers[0]["subject"]["types_all"] = json!(["creature"]);
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &creature).unwrap(),
            None
        );
    }

    #[test]
    fn self_graveyard_shuffle_requires_exact_complete_program() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let mut ability = zone_ability(json!({
            "handler_id": "replacement.zone.self-graveyard-library-shuffle.v1",
            "schema_version": 1, "event": "zone.change", "requires_complete_card_program": true,
        }), &["zone.change.destination_replacement", "zone.change.self_graveyard_owner_shuffle",
            "library.shuffle.fixed_controller"]);
        assert_eq!(lower_entry(&ctx, &ability).unwrap(),
            Some(AbilityKind::Entry { rule: EntryRule::SelfGraveyardShuffle }));
        ability.handlers[0]["requires_complete_card_program"] = json!(false);
        assert!(lower_entry(&ctx, &ability).is_err());
        ability.handlers[0]["requires_complete_card_program"] = json!(true);
        ability.handlers[0]["owner"] = json!("$controller");
        assert!(lower_entry(&ctx, &ability).is_err());
    }

    #[test]
    fn death_library_placement_is_distinct_from_shuffle_and_from_anywhere() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let mut ab = zone_ability(json!({
            "event":"zone.change", "handler_id":"replacement.zone.self-death-owner-library.v1",
            "position":"top", "requires_complete_card_program":true, "schema_version":1
        }), &["zone.change.destination_replacement"]);
        for (name,bottom) in [("top",false), ("bottom",true)] {
            ab.handlers[0]["position"] = json!(name);
            assert_eq!(lower_entry(&ctx,&ab).unwrap(),
                Some(AbilityKind::Entry { rule: EntryRule::SelfDeathToLibrary { bottom } }));
        }
        ab.handlers[0]["position"] = json!("shuffle");
        assert!(lower_entry(&ctx,&ab).is_err());
    }

    #[test]
    fn self_graveyard_exile_lowers_on_v6_and_rejects_prev6() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        let ability = zone_ability(
            json!({
                "handler_id": SELF_GRAVEYARD_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: true
            }),
            &[SELF_GRAVEYARD_EXILE_CAPABILITY],
        );

        // v6 gate: lower_entry ignores schema_version < 6; direct helper rejects < 6.
        assert_eq!(lower_entry(&ctx_v5, &ability).unwrap(), None);
        let v5_err = lower_self_graveyard_exile(&ctx_v5, &ability, &ability.handlers[0])
            .unwrap_err()
            .to_string();
        assert!(v5_err.contains("6") || v5_err.contains("version"), "{v5_err}");

        // v6 lowers to SelfFromAnywhere without aliasing to SourceDies.
        assert_eq!(
            lower_entry(&ctx, &ability).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::GraveyardExileReplacement {
                    scope: GraveyardExileScope::SelfFromAnywhere,
                },
            })
        );

        // Keeps self-graveyard-exile distinct from battlefield-only replacement route.
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &ability).unwrap(),
            None
        );
        let mut bf_scoped = ability.clone();
        bf_scoped.active_zone = "battlefield".into();
        assert_eq!(
            lower_battlefield_zone_replacement(&ctx, &bf_scoped).unwrap(),
            None
        );

        // Missing current_ability_fragment_required coverage skips lower_entry.
        let mut no_cov = ability;
        no_cov.coverage.clear();
        assert_eq!(lower_entry(&ctx, &no_cov).unwrap(), None);
    }

    #[test]
    fn self_graveyard_exile_rejects_malformed_envelopes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = test_ctx(&record, &program);

        let valid = zone_ability(
            json!({
                "handler_id": SELF_GRAVEYARD_EXILE_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: true
            }),
            &[SELF_GRAVEYARD_EXILE_CAPABILITY],
        );

        // Missing or wrong capability fails closed.
        let mut missing_cap = valid.clone();
        missing_cap.capability_dependencies.clear();
        let err = lower_entry(&ctx, &missing_cap).unwrap_err().to_string();
        assert!(err.contains("lacks required capability"), "{err}");

        let mut wrong_cap = valid.clone();
        wrong_cap.capability_dependencies = vec![GRAVEYARD_EXILE_CAPABILITY.into()];
        assert!(lower_entry(&ctx, &wrong_cap).is_err());

        // Extra keys (e.g. destination / scope) fail closed.
        let mut extra_dest = valid.clone();
        extra_dest.handlers[0]["destination"] = json!("exile");
        assert!(lower_entry(&ctx, &extra_dest).is_err());

        let mut extra_scope = valid.clone();
        extra_scope.handlers[0]["scope"] = json!("source_dies");
        assert!(lower_entry(&ctx, &extra_scope).is_err());

        // Missing requires_complete_card_program fails closed.
        let mut missing_flag = valid.clone();
        missing_flag.handlers[0]
            .as_object_mut()
            .unwrap()
            .remove(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD);
        assert!(lower_entry(&ctx, &missing_flag).is_err());

        // requires_complete_card_program must be literal true.
        let mut false_flag = valid.clone();
        false_flag.handlers[0][REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] = json!(false);
        let err = lower_entry(&ctx, &false_flag).unwrap_err().to_string();
        assert!(
            err.contains("invalid self-graveyard-exile replacement descriptor"),
            "{err}"
        );

        let mut non_bool_flag = valid.clone();
        non_bool_flag.handlers[0][REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] = json!("true");
        assert!(lower_entry(&ctx, &non_bool_flag).is_err());

        // Bad schema_version or event fails closed.
        let mut bad_ver = valid.clone();
        bad_ver.handlers[0]["schema_version"] = json!(2);
        assert!(lower_entry(&ctx, &bad_ver).is_err());

        let mut bad_event = valid;
        bad_event.handlers[0]["event"] = json!("zone.enter");
        assert!(lower_entry(&ctx, &bad_event).is_err());
    }
}
