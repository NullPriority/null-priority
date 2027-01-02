//! Wave 9 standalone closed lowering helpers for static `cast.static.rule` rules.
//!
//! Lowers `event == "cast.static.rule"` ability envelopes on battlefield permanents
//! directly into `np_card_program::permission_spec::cast_permissions::StaticCastRuleSpec`:
//! - `rule.cast.timing.fixed-query.v1` (`StaticCastRuleKind::TimingPermission`, 33/33 corpus cards)
//! - `rule.cast.prohibition.fixed-public.v1` (`StaticCastRuleKind::CastProhibition`, 30/31 corpus cards)
//! - `rule.stack.uncounterable.fixed-query.v1` (`StaticCastRuleKind::Uncounterable`, 17/17 corpus cards)
//! - `rule.cast.limit.once-per-turn.v1` (`StaticCastRuleKind::CastLimit`, 12/12 corpus cards)
//! - `rule.stack.controller-spell-split-second.v1` (`StaticCastRuleKind::SplitSecond`, 1/1 corpus card)
//!
//! Intentionally fails closed on:
//! - `schema_version < 6`
//! - `rule.cast.prohibition.linked-exile-names.v1` (e.g. `Circu, Dimir Lobotomist`)
//! - `player_restriction.kind == "source_turn_opponents"` v2 with `requires_source_attached_creature: true`
//!   (e.g. `Conqueror's Flail`) — not representable as `SourceAttachedCreatureAllPlayers`
//! - Non-battlefield `active_zone`, non-empty ability shells, multiple handlers
//! - Non-v1 handler `schema_version`, unknown handler or `spell_queries` keys
//! - Unsupported object-query filters (`controller`, `owner`, `exclude_ref`, `known_to_actor`,
//!   `tapped`, `token`, `include_phased_out`, `keywords_all`, `zones`, `state_predicate`)
//! - Unsupported `supertypes_all` entries (only `"legendary"` maps to `SpellQuery::legendary`)
//! - `colorless: true` combined with non-empty `colors_all` or `colors_any`
//! - `required_enchant_spec` shapes other than v1 `simple_object` with `controller_relation == "any"`
//! - Any spec that fails `StaticCastRuleSpec::validate()`
//!
//! Wiring snippet for `crate::lowering::mod.rs`:
//! ```ignore
//! pub mod w9_cast_rules;
//!
//! // Inside lower_single_ability(...), inside the `ability.event == "cast.static.rule"` branch,
//! // after `if is_split_second_stack_static(ability) { ... }`:
//! // if let Some(rule) = cast_permissions::lower_cast_static_rule(&ctx, ability)? {
//! //     return Ok(AbilityOutcome::cast_static_rule(face_id, rule));
//! // }
//! ```

#![allow(dead_code)]

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringContext, LoweringResult, card_type_from_name, exact_bool,
    exact_nonempty_str, exact_str, exact_str_list, exact_u64, has_exact_keys,
    mana_color_from_symbol, require_version_one,
    err,
};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::cast_permissions::{CastRestriction, CombatWindowTurn};
use np_card_program::artifacts::{CardType, ManaColor};
use np_card_program::permission_spec::cast_permissions::{
    LINKED_EXILE_NAMES_PROHIBITION_HANDLER_ID, SPLIT_SECOND_GRANT_HANDLER_ID,
    STATIC_CAST_LIMIT_HANDLER_ID, STATIC_CAST_PROHIBITION_HANDLER_ID, STATIC_CAST_RULE_EVENT,
    STATIC_CAST_TIMING_HANDLER_ID, STATIC_UNCOUNTERABLE_HANDLER_ID, SpellQuery,
    StaticCastCondition, StaticCastOriginZone, StaticCastPlayerScope, StaticCastRuleKind,
    StaticCastRuleSpec, StaticPlayerRestrictionKind,
};

const BASE_HANDLER_KEYS: &[&str] = &[
    "affects_abilities",
    "chosen_name",
    "condition",
    "event",
    "handler_id",
    "kind",
    "maximum_per_turn",
    "origin_zones",
    "player_scope",
    "required_enchant_spec",
    "schema_version",
    "spell_queries",
];

const HANDLER_KEYS_WITH_RESTRICTION: &[&str] = &[
    "affects_abilities",
    "chosen_name",
    "condition",
    "event",
    "handler_id",
    "kind",
    "maximum_per_turn",
    "origin_zones",
    "player_restriction",
    "player_scope",
    "required_enchant_spec",
    "schema_version",
    "spell_queries",
];

const BASE_SPELL_QUERY_KEYS: &[&str] = &[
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

const EXTENDED_SPELL_QUERY_KEYS: &[&str] = &[
    "colorless",
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_subtypes",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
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

const REQUIRED_ENCHANT_SPEC_KEYS: &[&str] = &["kind", "value"];
const SIMPLE_OBJECT_VALUE_KEYS: &[&str] = &["controller_relation", "object_kind", "schema_version"];
const PLAYER_RESTRICTION_V1_KEYS: &[&str] = &["kind", "schema_version"];
const PLAYER_RESTRICTION_V2_KEYS: &[&str] = &[
    "kind",
    "requires_source_attached_creature",
    "schema_version",
];

fn require_present<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} is missing required key {key:?}")))
}

fn require_null(value: &Value, label: &str) -> LoweringResult<()> {
    if value.is_null() {
        Ok(())
    } else {
        Err(err(format!("unsupported non-null {label}")))
    }
}

fn require_empty_array(value: &Value, label: &str) -> LoweringResult<()> {
    match value.as_array() {
        Some(items) if items.is_empty() => Ok(()),
        Some(_) => Err(err(format!("unsupported non-empty {label}"))),
        None => Err(err(format!("{label} must be a JSON array"))),
    }
}

fn require_false(value: &Value, label: &str) -> LoweringResult<()> {
    if exact_bool(value, label)? {
        Err(err(format!("unsupported true {label}")))
    } else {
        Ok(())
    }
}

fn normalize_subtype(raw: &str, label: &str) -> LoweringResult<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(err(format!("{label} must not be empty")));
    }
    Ok(trimmed
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase())
}

fn parse_card_type_set(value: &Value, label: &str) -> LoweringResult<BTreeSet<CardType>> {
    let raw_list = exact_str_list(value, label)?;
    let mut out = BTreeSet::new();
    for (idx, raw) in raw_list.iter().enumerate() {
        let card_type = card_type_from_name(raw)
            .ok_or_else(|| err(format!("unsupported card type {raw:?} in {label}[{idx}]")))?;
        out.insert(card_type);
    }
    Ok(out)
}

fn parse_subtype_set(value: &Value, label: &str) -> LoweringResult<BTreeSet<String>> {
    let raw_list = exact_str_list(value, label)?;
    let mut out = BTreeSet::new();
    for (idx, raw) in raw_list.iter().enumerate() {
        out.insert(normalize_subtype(raw, &format!("{label}[{idx}]"))?);
    }
    Ok(out)
}

fn parse_color_set(value: &Value, label: &str) -> LoweringResult<BTreeSet<ManaColor>> {
    let raw_list = exact_str_list(value, label)?;
    let mut out = BTreeSet::new();
    for (idx, raw) in raw_list.iter().enumerate() {
        let color = mana_color_from_symbol(raw)
            .ok_or_else(|| err(format!("unsupported color {raw:?} in {label}[{idx}]")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!(
                "colorless is not valid inside {label}[{idx}]; use `colorless: true`"
            )));
        }
        out.insert(color);
    }
    Ok(out)
}

fn parse_legendary_supertype(value: &Value, label: &str) -> LoweringResult<Option<bool>> {
    let raw_list = exact_str_list(value, label)?;
    let mut legendary = None;
    for (idx, raw) in raw_list.iter().enumerate() {
        match raw.trim().to_ascii_lowercase().as_str() {
            "legendary" => {
                if legendary.is_some() {
                    return Err(err(format!(
                        "duplicate supertype {raw:?} in {label}[{idx}]"
                    )));
                }
                legendary = Some(true);
            }
            other => {
                return Err(err(format!(
                    "unsupported supertype {other:?} in {label}[{idx}]"
                )));
            }
        }
    }
    Ok(legendary)
}

fn parse_rule_kind(raw: &str) -> LoweringResult<StaticCastRuleKind> {
    match raw {
        "timing_permission" => Ok(StaticCastRuleKind::TimingPermission),
        "cast_prohibition" => Ok(StaticCastRuleKind::CastProhibition),
        "cast_limit" => Ok(StaticCastRuleKind::CastLimit),
        "uncounterable" => Ok(StaticCastRuleKind::Uncounterable),
        "split_second" => Ok(StaticCastRuleKind::SplitSecond),
        other => Err(err(format!("unsupported static cast-rule kind {other:?}"))),
    }
}

fn parse_player_scope(raw: &str) -> LoweringResult<StaticCastPlayerScope> {
    match raw {
        "source_controller" => Ok(StaticCastPlayerScope::SourceController),
        "source_opponents" => Ok(StaticCastPlayerScope::SourceOpponents),
        "all_players" => Ok(StaticCastPlayerScope::AllPlayers),
        "enchanted_player" => Ok(StaticCastPlayerScope::EnchantedPlayer),
        other => Err(err(format!(
            "unsupported static cast-rule player_scope {other:?}"
        ))),
    }
}

fn parse_condition(raw: &str) -> LoweringResult<StaticCastCondition> {
    match raw {
        "always" => Ok(StaticCastCondition::Always),
        "combat" => Ok(StaticCastCondition::Combat),
        "source_controller_turn" => Ok(StaticCastCondition::SourceControllerTurn),
        "source_tapped" => Ok(StaticCastCondition::SourceTapped),
        "opponent_cast_spell_this_turn" => Ok(StaticCastCondition::OpponentCastSpellThisTurn),
        "first_creature_this_turn" => Ok(StaticCastCondition::FirstCreatureThisTurn),
        "player_attacked_with_creature_this_turn" => {
            Ok(StaticCastCondition::PlayerAttackedWithCreatureThisTurn)
        }
        "opponent_end_step" => Ok(StaticCastCondition::OpponentEndStep),
        "outside_sorcery_timing" => Ok(StaticCastCondition::OutsideSorceryTiming),
        "caster_land_mana_value_limit" => Ok(StaticCastCondition::CasterLandManaValueLimit),
        "noncreature_mana_value_at_least_four" => {
            Ok(StaticCastCondition::NoncreatureManaValueAtLeastFour)
        }
        "noncreature_mana_cost_has_x" => Ok(StaticCastCondition::NoncreatureManaCostHasX),
        "even_mana_value" => Ok(StaticCastCondition::EvenManaValue),
        "own_cast_mana_value_at_least_five" => Ok(StaticCastCondition::OwnCastManaValueAtLeastFive),
        "controlled_creature_power_at_least_five" => {
            Ok(StaticCastCondition::ControlledCreaturePowerAtLeastFive)
        }
        other => Err(err(format!(
            "unsupported static cast-rule condition {other:?}"
        ))),
    }
}

fn parse_origin_zones(
    value: &Value,
    label: &str,
) -> LoweringResult<BTreeSet<StaticCastOriginZone>> {
    let raw_list = exact_str_list(value, label)?;
    let mut zones = BTreeSet::new();
    for (idx, raw) in raw_list.iter().enumerate() {
        let zone = match *raw {
            "graveyard" => StaticCastOriginZone::Graveyard,
            "library" => StaticCastOriginZone::Library,
            other => {
                return Err(err(format!(
                    "unsupported origin_zone {other:?} in {label}[{idx}]"
                )));
            }
        };
        if !zones.insert(zone) {
            return Err(err(format!(
                "duplicate origin_zone {raw:?} in {label}[{idx}]"
            )));
        }
    }
    Ok(zones)
}

fn parse_maximum_per_turn(value: &Value, label: &str) -> LoweringResult<Option<u8>> {
    if value.is_null() {
        return Ok(None);
    }
    let count = exact_u64(value, label)?;
    if count != 1 {
        return Err(err(format!(
            "unsupported {label} value {count} (only null or 1 supported)"
        )));
    }
    Ok(Some(1))
}

fn parse_required_enchant_spec(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    let outer = has_exact_keys(value, REQUIRED_ENCHANT_SPEC_KEYS, label)?;
    let kind = exact_str(&outer["kind"], &format!("{label}.kind"))?;
    if kind != "simple_object" {
        return Err(err(format!(
            "unsupported {label}.kind {kind:?} (only \"simple_object\" supported)"
        )));
    }
    let inner = has_exact_keys(
        &outer["value"],
        SIMPLE_OBJECT_VALUE_KEYS,
        &format!("{label}.value"),
    )?;
    require_version_one(
        &inner["schema_version"],
        &format!("{label}.value.schema_version"),
    )?;
    let relation = exact_str(
        &inner["controller_relation"],
        &format!("{label}.value.controller_relation"),
    )?;
    if relation != "any" {
        return Err(err(format!(
            "unsupported {label}.value.controller_relation {relation:?} (only \"any\" supported)"
        )));
    }
    let object_kind =
        exact_nonempty_str(&inner["object_kind"], &format!("{label}.value.object_kind"))?;
    let normalized = object_kind.trim().to_ascii_lowercase();
    if card_type_from_name(&normalized).is_none() {
        return Err(err(format!(
            "unsupported {label}.value.object_kind {object_kind:?}"
        )));
    }
    Ok(Some(normalized))
}

fn parse_player_restriction(
    value: &Value,
    label: &str,
) -> LoweringResult<StaticPlayerRestrictionKind> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let version = exact_u64(
        require_present(map, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    match version {
        1 => {
            has_exact_keys(value, PLAYER_RESTRICTION_V1_KEYS, label)?;
            let kind = exact_str(&map["kind"], &format!("{label}.kind"))?;
            match kind {
                "opponent_nonhand" => Ok(StaticPlayerRestrictionKind::OpponentNonhand),
                "source_turn_opponents" => Ok(StaticPlayerRestrictionKind::SourceTurnOpponents),
                "nonartifact_limit" => Ok(StaticPlayerRestrictionKind::NonartifactLimit),
                "actor_other_turn" => Ok(StaticPlayerRestrictionKind::ActorOtherTurn),
                other => Err(err(format!("unsupported {label}.kind {other:?}"))),
            }
        }
        2 => {
            has_exact_keys(value, PLAYER_RESTRICTION_V2_KEYS, label)?;
            let kind = exact_str(&map["kind"], &format!("{label}.kind"))?;
            let requires_attached = exact_bool(
                &map["requires_source_attached_creature"],
                &format!("{label}.requires_source_attached_creature"),
            )?;
            if kind == "source_turn_opponents" && requires_attached {
                return Ok(StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature);
            }
            Err(err(format!(
                "unsupported {label} v2 shape (kind={kind:?}, requires_source_attached_creature={requires_attached})"
            )))
        }
        other => Err(err(format!(
            "unsupported {label}.schema_version {other} (expected 1 or 2)"
        ))),
    }
}

fn lower_spell_query(value: &Value, label: &str) -> LoweringResult<SpellQuery> {
    let map = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    let extended = if map.len() == BASE_SPELL_QUERY_KEYS.len() {
        has_exact_keys(value, BASE_SPELL_QUERY_KEYS, label)?;
        false
    } else if map.len() == EXTENDED_SPELL_QUERY_KEYS.len() {
        has_exact_keys(value, EXTENDED_SPELL_QUERY_KEYS, label)?;
        true
    } else {
        return Err(err(format!(
            "{label} has unexpected field count {} (expected {} or {})",
            map.len(),
            BASE_SPELL_QUERY_KEYS.len(),
            EXTENDED_SPELL_QUERY_KEYS.len()
        )));
    };

    require_null(&map["controller"], &format!("{label}.controller"))?;
    require_null(&map["owner"], &format!("{label}.owner"))?;
    require_null(&map["exclude_ref"], &format!("{label}.exclude_ref"))?;
    require_null(&map["known_to_actor"], &format!("{label}.known_to_actor"))?;
    require_null(&map["tapped"], &format!("{label}.tapped"))?;
    require_null(&map["token"], &format!("{label}.token"))?;
    require_false(
        &map["include_phased_out"],
        &format!("{label}.include_phased_out"),
    )?;
    require_empty_array(&map["keywords_all"], &format!("{label}.keywords_all"))?;
    require_empty_array(&map["zones"], &format!("{label}.zones"))?;

    let types_all = parse_card_type_set(&map["types_all"], &format!("{label}.types_all"))?;
    let types_any = parse_card_type_set(&map["types_any"], &format!("{label}.types_any"))?;
    let excluded_types =
        parse_card_type_set(&map["excluded_types"], &format!("{label}.excluded_types"))?;
    let subtypes_all = parse_subtype_set(&map["subtypes_all"], &format!("{label}.subtypes_all"))?;
    let colors_all = parse_color_set(&map["colors_all"], &format!("{label}.colors_all"))?;
    let colors_any = parse_color_set(&map["colors_any"], &format!("{label}.colors_any"))?;
    let legendary =
        parse_legendary_supertype(&map["supertypes_all"], &format!("{label}.supertypes_all"))?;

    let mut subtypes_any = BTreeSet::new();
    let mut excluded_subtypes = BTreeSet::new();
    let colors_none = BTreeSet::new();
    let mut colorless = None;

    if extended {
        require_null(&map["state_predicate"], &format!("{label}.state_predicate"))?;
        subtypes_any = parse_subtype_set(&map["subtypes_any"], &format!("{label}.subtypes_any"))?;
        excluded_subtypes = parse_subtype_set(
            &map["excluded_subtypes"],
            &format!("{label}.excluded_subtypes"),
        )?;
        let is_colorless = exact_bool(&map["colorless"], &format!("{label}.colorless"))?;
        if is_colorless {
            if !colors_all.is_empty() || !colors_any.is_empty() {
                return Err(err(format!(
                    "{label} cannot combine colorless=true with non-empty colors_all/colors_any"
                )));
            }
            colorless = Some(true);
        }
    }

    Ok(SpellQuery {
        types_all,
        types_any,
        excluded_types,
        subtypes_all,
        subtypes_any,
        excluded_subtypes,
        colors_all,
        colors_any,
        colors_none,
        colorless,
        legendary,
    })
}

/// Lower a single `cast.static.rule` handler JSON object into a validated [`StaticCastRuleSpec`].
pub fn lower_cast_static_rule_handler(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<StaticCastRuleSpec> {
    if schema_version < 6 {
        return Err(err(format!(
            "cast.static.rule requires schema-v6 (got v{schema_version})"
        )));
    }
    let map = handler
        .as_object()
        .ok_or_else(|| err("cast.static.rule handler must be a JSON object"))?;
    let handler_id = exact_str(
        require_present(map, "handler_id", "cast.static.rule handler")?,
        "cast.static.rule handler.handler_id",
    )?;
    let expected_kind = match handler_id {
        STATIC_CAST_TIMING_HANDLER_ID => StaticCastRuleKind::TimingPermission,
        STATIC_CAST_PROHIBITION_HANDLER_ID => StaticCastRuleKind::CastProhibition,
        STATIC_CAST_LIMIT_HANDLER_ID => StaticCastRuleKind::CastLimit,
        STATIC_UNCOUNTERABLE_HANDLER_ID => StaticCastRuleKind::Uncounterable,
        SPLIT_SECOND_GRANT_HANDLER_ID => StaticCastRuleKind::SplitSecond,
        LINKED_EXILE_NAMES_PROHIBITION_HANDLER_ID => {
            return Err(err(
                "unsupported cast.static.rule rider \"rule.cast.prohibition.linked-exile-names.v1\" requires linked-exile binding support",
            ));
        }
        other => {
            return Err(err(format!(
                "unsupported cast.static.rule handler_id {other:?}"
            )));
        }
    };

    let has_restriction = map.contains_key("player_restriction");
    let allowed_keys = if has_restriction {
        HANDLER_KEYS_WITH_RESTRICTION
    } else {
        BASE_HANDLER_KEYS
    };
    let label = format!("cast.static.rule handler {handler_id}");
    has_exact_keys(handler, allowed_keys, &label)?;

    require_version_one(&map["schema_version"], &format!("{label}.schema_version"))?;
    let event = exact_str(&map["event"], &format!("{label}.event"))?;
    if event != STATIC_CAST_RULE_EVENT {
        return Err(err(format!(
            "{label}.event must be {STATIC_CAST_RULE_EVENT:?} (got {event:?})"
        )));
    }

    let kind = parse_rule_kind(exact_str(&map["kind"], &format!("{label}.kind"))?)?;
    if kind != expected_kind {
        return Err(err(format!(
            "{label}.kind ({kind:?}) does not match handler_id ({expected_kind:?})"
        )));
    }

    let player_scope = parse_player_scope(exact_str(
        &map["player_scope"],
        &format!("{label}.player_scope"),
    )?)?;
    let condition = parse_condition(exact_str(&map["condition"], &format!("{label}.condition"))?)?;
    let origin_zones = parse_origin_zones(&map["origin_zones"], &format!("{label}.origin_zones"))?;
    let maximum_per_turn = parse_maximum_per_turn(
        &map["maximum_per_turn"],
        &format!("{label}.maximum_per_turn"),
    )?;
    let chosen_name = exact_bool(&map["chosen_name"], &format!("{label}.chosen_name"))?;
    let affects_abilities = exact_bool(
        &map["affects_abilities"],
        &format!("{label}.affects_abilities"),
    )?;
    let required_enchant_spec = parse_required_enchant_spec(
        &map["required_enchant_spec"],
        &format!("{label}.required_enchant_spec"),
    )?;
    let player_restriction = if has_restriction {
        Some(parse_player_restriction(
            &map["player_restriction"],
            &format!("{label}.player_restriction"),
        )?)
    } else {
        None
    };

    let raw_queries = map["spell_queries"]
        .as_array()
        .ok_or_else(|| err(format!("{label}.spell_queries must be a JSON array")))?;
    let mut spell_queries = Vec::with_capacity(raw_queries.len());
    for (idx, raw_query) in raw_queries.iter().enumerate() {
        spell_queries.push(lower_spell_query(
            raw_query,
            &format!("{label}.spell_queries[{idx}]"),
        )?);
    }

    let spec = StaticCastRuleSpec {
        kind,
        player_scope,
        spell_queries,
        condition,
        origin_zones,
        maximum_per_turn,
        chosen_name,
        affects_abilities,
        required_enchant_spec,
        player_restriction,
    };
    spec.validate().map_err(|validation_err| {
        err(format!(
            "{label} failed validation: {}",
            validation_err.message()
        ))
    })?;
    Ok(spec)
}

/// Lower a `cast.static.rule` [`AbilityIR`] into a validated [`StaticCastRuleSpec`].
///
/// Returns `Ok(None)` when `ability.event != "cast.static.rule"`.
/// Fails closed on `schema_version < 6`, non-battlefield `active_zone`, non-empty ability
/// shells, multiple handlers, unsupported riders, unknown keys, or invalid specs.
pub fn lower_cast_static_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<StaticCastRuleSpec>> {
    if ability.event != STATIC_CAST_RULE_EVENT {
        return Ok(None);
    }
    ctx.require_version(6, STATIC_CAST_RULE_EVENT)?;
    if ability.active_zone != "battlefield" {
        return Err(err(format!(
            "cast.static.rule requires active_zone \"battlefield\" (got {:?})",
            ability.active_zone
        )));
    }
    if !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
        || ability.handlers.len() != 1
    {
        return Err(err(
            "unsupported ability envelope for event \"cast.static.rule\"",
        ));
    }
    lower_cast_static_rule_handler(&ability.handlers[0], ctx.schema_version).map(Some)
}

const SELF_CAST_BASE_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "schema_version",
    "source_condition",
];

const SELF_CAST_VERSIONED_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "intrinsic_condition_version",
    "schema_version",
    "source_condition",
];

const SELF_CAST_PUBLIC_FACT_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "fact",
    "fact_parameter",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const SELF_CAST_QUERY_COND_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const SELF_CAST_QUANTITY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];

const SELF_CAST_HISTORY_COND_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "history_query",
    "kind",
    "schema_version",
];

const SELF_CAST_HISTORY_SPELL_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "spell_color",
    "types_all",
    "types_any",
];

const SELF_CAST_HISTORY_LIFE_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

fn require_u8_at_least_one(value: &Value, label: &str) -> LoweringResult<u8> {
    let n = exact_u64(value, label)?;
    let out = u8::try_from(n).map_err(|_| err(format!("{label} overflows u8: {n}")))?;
    if out == 0 {
        return Err(err(format!("{label} must be at least 1")));
    }
    Ok(out)
}

fn require_u32_at_least_one(value: &Value, label: &str) -> LoweringResult<u32> {
    let n = exact_u64(value, label)?;
    let out = u32::try_from(n).map_err(|_| err(format!("{label} overflows u32: {n}")))?;
    if out == 0 {
        return Err(err(format!("{label} must be at least 1")));
    }
    Ok(out)
}

fn parse_self_cast_battlefield_query_restriction(
    cond: &Map<String, Value>,
    amount: u8,
) -> LoweringResult<Option<CastRestriction>> {
    let quantity = has_exact_keys(
        &cond["quantity"],
        SELF_CAST_QUANTITY_KEYS,
        "self-cast query_count_at_least.quantity",
    )?;
    require_version_one(
        &quantity["schema_version"],
        "self-cast query_count_at_least.quantity.schema_version",
    )?;
    require_null(
        &quantity["counter_name"],
        "self-cast query_count_at_least.quantity.counter_name",
    )?;
    require_false(
        &quantity["exclude_attached_object"],
        "self-cast query_count_at_least.quantity.exclude_attached_object",
    )?;
    require_false(
        &quantity["exclude_source"],
        "self-cast query_count_at_least.quantity.exclude_source",
    )?;
    if exact_str(
        &quantity["scope"],
        "self-cast query_count_at_least.quantity.scope",
    )? != "controller_zone"
    {
        return Ok(None);
    }

    let query = has_exact_keys(
        &quantity["query"],
        BASE_SPELL_QUERY_KEYS,
        "self-cast query_count_at_least.quantity.query",
    )?;
    require_null(&query["controller"], "query.controller")?;
    require_null(&query["owner"], "query.owner")?;
    require_null(&query["exclude_ref"], "query.exclude_ref")?;
    require_null(&query["known_to_actor"], "query.known_to_actor")?;
    require_null(&query["tapped"], "query.tapped")?;
    require_null(&query["token"], "query.token")?;
    require_false(&query["include_phased_out"], "query.include_phased_out")?;
    require_empty_array(&query["keywords_all"], "query.keywords_all")?;
    require_empty_array(&query["colors_all"], "query.colors_all")?;
    require_empty_array(&query["colors_any"], "query.colors_any")?;
    require_empty_array(&query["excluded_types"], "query.excluded_types")?;
    require_empty_array(&query["types_any"], "query.types_any")?;

    let zones = exact_str_list(&query["zones"], "query.zones")?;
    if zones != ["battlefield"] {
        return Ok(None);
    }
    let subtypes_all = parse_subtype_set(&query["subtypes_all"], "query.subtypes_all")?;
    let types_all = parse_card_type_set(&query["types_all"], "query.types_all")?;
    let supertypes_all = exact_str_list(&query["supertypes_all"], "query.supertypes_all")?;

    if subtypes_all.len() == 1 && types_all.is_empty() && supertypes_all.is_empty() {
        let subtype = subtypes_all.into_iter().next().unwrap_or_default();
        return Ok(Some(CastRestriction::ControllerControlsBattlefieldSubtype {
            subtype,
            amount,
        }));
    }
    if subtypes_all.is_empty()
        && types_all.len() == 1
        && types_all.contains(&CardType::Land)
        && supertypes_all.len() == 1
        && supertypes_all[0].eq_ignore_ascii_case("snow")
    {
        return Ok(Some(CastRestriction::ControllerControlsBattlefieldSnowLand {
            amount,
        }));
    }
    Ok(None)
}

/// Lower closed v2–v7 `ability.static.self-cast-restriction.v1` `source_condition`
/// shapes into [`CastRestriction`].
///
/// Returns `Ok(None)` for shapes outside the closed family so callers fail closed
/// with their existing diagnostic message.
pub fn lower_extended_self_cast_restriction(
    checked: &Value,
    cond: &Map<String, Value>,
    cond_kind: &str,
    version: Option<u64>,
) -> LoweringResult<Option<CastRestriction>> {
    let checked_map = checked
        .as_object()
        .ok_or_else(|| err("self-cast restriction handler must be a JSON object"))?;
    let expected_checked_keys = if version.is_some() {
        SELF_CAST_VERSIONED_KEYS
    } else {
        SELF_CAST_BASE_KEYS
    };
    let cond_value = Value::Object(cond.clone());

    match (version, cond_kind) {
        (Some(2), "public_fact_at_least") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                SELF_CAST_PUBLIC_FACT_KEYS,
                "self-cast public_fact_at_least",
            )?;
            if exact_u64(&map["schema_version"], "source_condition.schema_version")? != 4 {
                return Ok(None);
            }
            if exact_u64(&map["amount"], "source_condition.amount")? != 1 {
                return Ok(None);
            }
            require_null(&map["counter_name"], "source_condition.counter_name")?;
            require_null(&map["fact_parameter"], "source_condition.fact_parameter")?;
            require_null(&map["predicate"], "source_condition.predicate")?;
            require_null(&map["quantity"], "source_condition.quantity")?;
            let window = match exact_str(&map["fact"], "source_condition.fact")? {
                "current_combat_before_blockers" => CastRestriction::CombatBeforeBlockers,
                "current_combat_after_blockers" => CastRestriction::CombatAfterBlockers,
                "current_declare_blockers_step" => CastRestriction::DeclareBlockersStep,
                "first_combat_before_attackers" => CastRestriction::FirstCombatBeforeAttackers,
                "any_creature_died_this_turn" => CastRestriction::AnyCreatureDiedThisTurn,
                _ => return Ok(None),
            };
            Ok(Some(window))
        }
        (Some(6), "combat_window") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                &["kind", "schema_version", "turn"],
                "self-cast combat_window",
            )?;
            require_version_one(&map["schema_version"], "source_condition.schema_version")?;
            let turn = match exact_str(&map["turn"], "source_condition.turn")? {
                "any" => CombatWindowTurn::Any,
                "controller" => CombatWindowTurn::Controller,
                "opponent" => CombatWindowTurn::Opponent,
                _ => return Ok(None),
            };
            Ok(Some(CastRestriction::CombatWindow { turn }))
        }
        (Some(5), "controller_combat_window") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                &["kind", "schema_version"],
                "self-cast controller_combat_window",
            )?;
            require_version_one(&map["schema_version"], "source_condition.schema_version")?;
            Ok(Some(CastRestriction::CombatWindow {
                turn: CombatWindowTurn::Controller,
            }))
        }
        (Some(3), "controller_turn") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                &["amount", "counter_name", "kind", "schema_version"],
                "self-cast controller_turn",
            )?;
            require_version_one(&map["schema_version"], "source_condition.schema_version")?;
            require_null(&map["amount"], "source_condition.amount")?;
            require_null(&map["counter_name"], "source_condition.counter_name")?;
            Ok(Some(CastRestriction::ControllerTurn))
        }
        (Some(7), "exclude_first_three_own_turns") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                &["kind", "schema_version"],
                "self-cast exclude_first_three_own_turns",
            )?;
            require_version_one(&map["schema_version"], "source_condition.schema_version")?;
            Ok(Some(CastRestriction::ExcludeFirstOwnTurns {
                max_excluded: 3,
            }))
        }
        (None, "controller_spell_cast_count_at_least") => {
            if checked_map.contains_key("intrinsic_condition_version") {
                return Ok(None);
            }
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                &["amount", "counter_name", "kind", "schema_version"],
                "self-cast controller_spell_cast_count_at_least",
            )?;
            require_version_one(&map["schema_version"], "source_condition.schema_version")?;
            require_null(&map["counter_name"], "source_condition.counter_name")?;
            let amount = require_u8_at_least_one(&map["amount"], "source_condition.amount")?;
            Ok(Some(CastRestriction::ControllerSpellCastThisTurn {
                color: None,
                amount,
            }))
        }
        (Some(2), "history_count_at_least") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                SELF_CAST_HISTORY_COND_KEYS,
                "self-cast history_count_at_least",
            )?;
            if exact_u64(&map["schema_version"], "source_condition.schema_version")? != 8 {
                return Ok(None);
            }
            require_null(&map["counter_name"], "source_condition.counter_name")?;
            let hq = map["history_query"]
                .as_object()
                .ok_or_else(|| err("source_condition.history_query must be an object"))?;
            let hq_event = exact_str(
                require_present(hq, "event", "history_query")?,
                "history_query.event",
            )?;
            match hq_event {
                "spell_cast" => {
                    let hq_map = has_exact_keys(
                        &map["history_query"],
                        SELF_CAST_HISTORY_SPELL_KEYS,
                        "history_query spell_cast",
                    )?;
                    if exact_u64(&hq_map["schema_version"], "history_query.schema_version")? != 16
                        || exact_str(&hq_map["relation"], "history_query.relation")? != "controller"
                        || exact_str(&hq_map["reduction"], "history_query.reduction")? != "count"
                    {
                        return Ok(None);
                    }
                    require_empty_array(&hq_map["excluded_types"], "history_query.excluded_types")?;
                    require_empty_array(&hq_map["types_all"], "history_query.types_all")?;
                    require_empty_array(&hq_map["types_any"], "history_query.types_any")?;
                    let color = mana_color_from_symbol(exact_str(
                        &hq_map["spell_color"],
                        "history_query.spell_color",
                    )?)
                    .filter(|c| *c != ManaColor::Colorless)
                    .ok_or_else(|| err("unsupported history_query.spell_color"))?;
                    let amount = require_u8_at_least_one(&map["amount"], "source_condition.amount")?;
                    Ok(Some(CastRestriction::ControllerSpellCastThisTurn {
                        color: Some(color),
                        amount,
                    }))
                }
                "player_lost_life" => {
                    let hq_map = has_exact_keys(
                        &map["history_query"],
                        SELF_CAST_HISTORY_LIFE_KEYS,
                        "history_query player_lost_life",
                    )?;
                    if exact_u64(&hq_map["schema_version"], "history_query.schema_version")? != 6
                        || exact_str(&hq_map["relation"], "history_query.relation")? != "opponents"
                        || exact_str(&hq_map["reduction"], "history_query.reduction")?
                            != "sum_amount"
                    {
                        return Ok(None);
                    }
                    require_empty_array(&hq_map["excluded_types"], "history_query.excluded_types")?;
                    require_empty_array(&hq_map["types_all"], "history_query.types_all")?;
                    require_empty_array(&hq_map["types_any"], "history_query.types_any")?;
                    let amount =
                        require_u32_at_least_one(&map["amount"], "source_condition.amount")?;
                    Ok(Some(CastRestriction::OpponentLostLifeThisTurn { amount }))
                }
                _ => Ok(None),
            }
        }
        (Some(2) | None, "query_count_at_least") => {
            has_exact_keys(checked, expected_checked_keys, "self-cast restriction")?;
            let map = has_exact_keys(
                &cond_value,
                SELF_CAST_QUERY_COND_KEYS,
                "self-cast query_count_at_least",
            )?;
            if exact_u64(&map["schema_version"], "source_condition.schema_version")? != 2 {
                return Ok(None);
            }
            require_null(&map["counter_name"], "source_condition.counter_name")?;
            require_null(&map["predicate"], "source_condition.predicate")?;
            let amount = require_u8_at_least_one(&map["amount"], "source_condition.amount")?;
            parse_self_cast_battlefield_query_restriction(map, amount)
        }
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn make_ability(active_zone: &str, handler: Value) -> AbilityIR {
        AbilityIR {
            key: "test:static:front:n1".to_owned(),
            ability_id: "static:front:n1".to_owned(),
            face_id: Some("front".to_owned()),
            event: STATIC_CAST_RULE_EVENT.to_owned(),
            active_zone: active_zone.to_owned(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    fn lower_via_ctx(
        schema_version: u16,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<StaticCastRuleSpec>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_cast_static_rule(&ctx, ability)
    }

    #[test]
    fn lowers_timing_permission_verbatim_corpus_shapes() {
        // Raff Capashen, Ship's Mage (artifact / legendary / saga)
        let raff = json!({
            "affects_abilities": false,
            "chosen_name": false,
            "condition": "always",
            "event": "cast.static.rule",
            "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission",
            "maximum_per_turn": null,
            "origin_zones": [],
            "player_scope": "source_controller",
            "required_enchant_spec": null,
            "schema_version": 1,
            "spell_queries": [
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": ["legendary"], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []},
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": []},
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["saga"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}
            ]
        });
        let spec = lower_via_ctx(6, &make_ability("battlefield", raff))
            .expect("raff lowers")
            .expect("some spec");
        assert_eq!(spec.kind, StaticCastRuleKind::TimingPermission);
        assert_eq!(spec.player_scope, StaticCastPlayerScope::SourceController);
        assert_eq!(spec.spell_queries.len(), 3);
        assert_eq!(spec.spell_queries[0].legendary, Some(true));
        assert!(
            spec.spell_queries[1]
                .types_all
                .contains(&CardType::Artifact)
        );
        assert!(spec.spell_queries[2].subtypes_all.contains("saga"));

        // Liberator, Urza's Battlethopter (20-key extended query with colorless: true)
        let liberator = json!({
            "affects_abilities": false,
            "chosen_name": false,
            "condition": "always",
            "event": "cast.static.rule",
            "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission",
            "maximum_per_turn": null,
            "origin_zones": [],
            "player_scope": "source_controller",
            "required_enchant_spec": null,
            "schema_version": 1,
            "spell_queries": [
                {"colorless": true, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []},
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": []}
            ]
        });
        let lib_spec = lower_cast_static_rule_handler(&liberator, 6).expect("liberator lowers");
        assert_eq!(lib_spec.spell_queries[0].colorless, Some(true));
        assert!(lib_spec.spell_queries[0].colors_none.is_empty());

        // Rootwater Shaman (required_enchant_spec simple_object creature)
        let shaman = json!({
            "affects_abilities": false,
            "chosen_name": false,
            "condition": "always",
            "event": "cast.static.rule",
            "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission",
            "maximum_per_turn": null,
            "origin_zones": [],
            "player_scope": "source_controller",
            "required_enchant_spec": {"kind": "simple_object", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}},
            "schema_version": 1,
            "spell_queries": [
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["aura"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": []}
            ]
        });
        let shaman_spec = lower_cast_static_rule_handler(&shaman, 6).expect("shaman lowers");
        assert_eq!(
            shaman_spec.required_enchant_spec.as_deref(),
            Some("creature")
        );

        // Radagast of Rhosgobel (first_creature_this_turn)
        let radagast = json!({
            "affects_abilities": false,
            "chosen_name": false,
            "condition": "first_creature_this_turn",
            "event": "cast.static.rule",
            "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission",
            "maximum_per_turn": null,
            "origin_zones": [],
            "player_scope": "source_controller",
            "required_enchant_spec": null,
            "schema_version": 1,
            "spell_queries": [
                {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []}
            ]
        });
        let rad_spec = lower_cast_static_rule_handler(&radagast, 6).expect("radagast lowers");
        assert_eq!(
            rad_spec.condition,
            StaticCastCondition::FirstCreatureThisTurn
        );
    }

    #[test]
    fn lowers_prohibition_verbatim_corpus_shapes() {
        let nonland_query = json!([{
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
            "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
        }]);
        let noncreature_query = json!([{
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": ["creature", "land"], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
            "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
        }]);

        // Nevermore (chosen_name)
        let nevermore = json!({
            "affects_abilities": false, "chosen_name": true, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        assert!(
            lower_cast_static_rule_handler(&nevermore, 6)
                .expect("nevermore")
                .chosen_name
        );

        // Weathered Runestone (origin_zones)
        let runestone = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null,
            "origin_zones": ["graveyard", "library"],
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        let rs_spec = lower_cast_static_rule_handler(&runestone, 6).expect("runestone");
        assert!(
            rs_spec
                .origin_zones
                .contains(&StaticCastOriginZone::Graveyard)
        );
        assert!(
            rs_spec
                .origin_zones
                .contains(&StaticCastOriginZone::Library)
        );

        // Drannith Magistrate (opponent_nonhand)
        let drannith = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_restriction": {"kind": "opponent_nonhand", "schema_version": 1},
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        assert_eq!(
            lower_cast_static_rule_handler(&drannith, 6)
                .expect("drannith")
                .player_restriction,
            Some(StaticPlayerRestrictionKind::OpponentNonhand)
        );

        // Myrel, Shield of Argive (source_turn_opponents v1)
        let myrel = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_restriction": {"kind": "source_turn_opponents", "schema_version": 1},
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        assert_eq!(
            lower_cast_static_rule_handler(&myrel, 6)
                .expect("myrel")
                .player_restriction,
            Some(StaticPlayerRestrictionKind::SourceTurnOpponents)
        );

        // Teferi, Time Raveler (outside_sorcery_timing)
        let teferi = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "outside_sorcery_timing",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        assert_eq!(
            lower_cast_static_rule_handler(&teferi, 6)
                .expect("teferi")
                .condition,
            StaticCastCondition::OutsideSorceryTiming
        );

        // Void Winnower (even_mana_value)
        let winnower = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "even_mana_value",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": nonland_query
        });
        assert_eq!(
            lower_cast_static_rule_handler(&winnower, 6)
                .expect("winnower")
                .condition,
            StaticCastCondition::EvenManaValue
        );

        // Lavinia, Azorius Renegade (caster_land_mana_value_limit)
        let lavinia = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "caster_land_mana_value_limit",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": noncreature_query
        });
        assert_eq!(
            lower_cast_static_rule_handler(&lavinia, 6)
                .expect("lavinia")
                .condition,
            StaticCastCondition::CasterLandManaValueLimit
        );

        // Codie, Vociferous Codex (types_any including battle and planeswalker)
        let codie = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [],
                "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
                "zones": []
            }]
        });
        let codie_spec = lower_cast_static_rule_handler(&codie, 6).expect("codie");
        assert!(
            codie_spec.spell_queries[0]
                .types_any
                .contains(&CardType::Battle)
        );
        assert!(
            codie_spec.spell_queries[0]
                .types_any
                .contains(&CardType::Planeswalker)
        );
    }

    #[test]
    fn lowers_uncounterable_limit_and_split_second_grant() {
        // Spider-Punk (affects_abilities: true)
        let spider_punk = json!({
            "affects_abilities": true, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.stack.uncounterable.fixed-query.v1",
            "kind": "uncounterable", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert!(
            lower_cast_static_rule_handler(&spider_punk, 6)
                .expect("spider-punk")
                .affects_abilities
        );

        // Thryx, the Sudden Storm (own_cast_mana_value_at_least_five)
        let thryx = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "own_cast_mana_value_at_least_five",
            "event": "cast.static.rule", "handler_id": "rule.stack.uncounterable.fixed-query.v1",
            "kind": "uncounterable", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert_eq!(
            lower_cast_static_rule_handler(&thryx, 6)
                .expect("thryx")
                .condition,
            StaticCastCondition::OwnCastManaValueAtLeastFive
        );

        // Spellbreaker Behemoth (controlled_creature_power_at_least_five)
        let behemoth = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "controlled_creature_power_at_least_five",
            "event": "cast.static.rule", "handler_id": "rule.stack.uncounterable.fixed-query.v1",
            "kind": "uncounterable", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []
            }]
        });
        assert_eq!(
            lower_cast_static_rule_handler(&behemoth, 6)
                .expect("behemoth")
                .condition,
            StaticCastCondition::ControlledCreaturePowerAtLeastFive
        );

        // Curse of Exhaustion (enchanted_player)
        let curse = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.limit.once-per-turn.v1",
            "kind": "cast_limit", "maximum_per_turn": 1, "origin_zones": [],
            "player_scope": "enchanted_player", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        let curse_spec = lower_cast_static_rule_handler(&curse, 6).expect("curse");
        assert_eq!(
            curse_spec.player_scope,
            StaticCastPlayerScope::EnchantedPlayer
        );
        assert_eq!(curse_spec.maximum_per_turn, Some(1));

        // Ethersworn Canonist (nonartifact_limit)
        let canonist = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.limit.once-per-turn.v1",
            "kind": "cast_limit", "maximum_per_turn": 1, "origin_zones": [],
            "player_restriction": {"kind": "nonartifact_limit", "schema_version": 1},
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["artifact", "land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert_eq!(
            lower_cast_static_rule_handler(&canonist, 6)
                .expect("canonist")
                .player_restriction,
            Some(StaticPlayerRestrictionKind::NonartifactLimit)
        );

        // Samut, Tyrant of Naktamun (controller-spell-split-second)
        let samut = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.stack.controller-spell-split-second.v1",
            "kind": "split_second", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": ["instant", "sorcery"], "zones": []
            }]
        });
        assert_eq!(
            lower_cast_static_rule_handler(&samut, 6)
                .expect("samut")
                .kind,
            StaticCastRuleKind::SplitSecond
        );
    }

    #[test]
    fn fails_closed_on_unsupported_riders_schema_and_keys() {
        // Circu, Dimir Lobotomist (linked-exile-names rider)
        let circu = json!({
            "binding_id": "ability-exile:87c4084140d399698d4f5d7d",
            "event": "cast.static.rule",
            "handler_id": "rule.cast.prohibition.linked-exile-names.v1",
            "schema_version": 1
        });
        assert!(lower_cast_static_rule_handler(&circu, 6).is_err());

        // City of Solitude (actor_other_turn)
        let city = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_restriction": {"kind": "actor_other_turn", "schema_version": 1},
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert_eq!(
            lower_cast_static_rule_handler(&city, 6)
                .expect("city lowers")
                .player_restriction,
            Some(StaticPlayerRestrictionKind::ActorOtherTurn)
        );

        // Conqueror's Flail (source_turn_opponents v2 requires_source_attached_creature)
        let flail = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_restriction": {"kind": "source_turn_opponents", "requires_source_attached_creature": true, "schema_version": 2},
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        let rule = lower_cast_static_rule_handler(&flail, 6).unwrap();
        assert_eq!(rule.player_restriction,
            Some(StaticPlayerRestrictionKind::SourceTurnOpponentsWhileAttachedToCreature));
        let mut changed = flail.clone();
        changed["affects_abilities"] = json!(true);
        assert!(lower_cast_static_rule_handler(&changed, 6).is_err());

        // Schema v5 rejected
        let valid_timing = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert!(lower_cast_static_rule_handler(&valid_timing, 5).is_err());
        assert!(lower_via_ctx(5, &make_ability("battlefield", valid_timing.clone())).is_err());
        assert!(lower_via_ctx(6, &make_ability("stack", valid_timing.clone())).is_err());

        // Non-matching event returns Ok(None)
        let mut other_event = make_ability("battlefield", valid_timing.clone());
        other_event.event = "untap.step".to_owned();
        assert_eq!(lower_via_ctx(6, &other_event).expect("ok none"), None);

        // Unknown handler key rejected
        let mut extra_key = valid_timing.clone();
        extra_key["extra_rider"] = json!(true);
        assert!(lower_cast_static_rule_handler(&extra_key, 6).is_err());

        // Non-null player_restriction rejected
        let mut null_restriction = valid_timing.clone();
        null_restriction["player_restriction"] = Value::Null;
        assert!(lower_cast_static_rule_handler(&null_restriction, 6).is_err());

        // Unsupported supertype rejected
        let mut snow_query = valid_timing.clone();
        snow_query["spell_queries"][0]["supertypes_all"] = json!(["snow"]);
        assert!(lower_cast_static_rule_handler(&snow_query, 6).is_err());

        // colorless + colors_any rejected
        let mut bad_colorless = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colorless": true, "colors_all": [], "colors_any": ["G"], "controller": null,
                "exclude_ref": null, "excluded_subtypes": [], "excluded_types": ["land"],
                "include_phased_out": false, "keywords_all": [], "known_to_actor": null,
                "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [],
                "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [],
                "zones": []
            }]
        });
        assert!(lower_cast_static_rule_handler(&bad_colorless, 6).is_err());

        // Non-null state_predicate rejected
        bad_colorless["spell_queries"][0]["colors_any"] = json!([]);
        bad_colorless["spell_queries"][0]["state_predicate"] = json!({"kind": "tapped"});
        assert!(lower_cast_static_rule_handler(&bad_colorless, 6).is_err());

        // Non-v1 / invalid spec rejected by validate()
        let mut bad_scope = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "outside_sorcery_timing",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert!(lower_cast_static_rule_handler(&bad_scope, 6).is_err());

        // Unknown spell_query key rejected
        bad_scope["condition"] = json!("always");
        bad_scope["spell_queries"][0]["bogus"] = json!(1);
        assert!(lower_cast_static_rule_handler(&bad_scope, 6).is_err());
    }

    #[test]
    fn lowers_color_and_extended_subtype_queries_and_rejects_adjacent_shapes() {
        // Yeva, Nature's Herald (colors_any: ["G"])
        let yeva = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": ["G"], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []
            }]
        });
        let yeva_spec = lower_cast_static_rule_handler(&yeva, 6).expect("yeva lowers");
        assert!(
            yeva_spec.spell_queries[0]
                .colors_any
                .contains(&ManaColor::Green)
        );
        assert_eq!(yeva_spec.spell_queries[0].colorless, None);

        // Extended 20-key query with colorless: false, subtypes_any, excluded_subtypes
        let ext_false = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.timing.fixed-query.v1",
            "kind": "timing_permission", "maximum_per_turn": null, "origin_zones": [],
            "player_scope": "source_controller", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colorless": false, "colors_all": [], "colors_any": [], "controller": null,
                "exclude_ref": null, "excluded_subtypes": ["Wall"], "excluded_types": ["land"],
                "include_phased_out": false, "keywords_all": [], "known_to_actor": null,
                "owner": null, "state_predicate": null, "subtypes_all": [],
                "subtypes_any": ["Dragon"], "supertypes_all": [], "tapped": null, "token": null,
                "types_all": ["creature"], "types_any": [], "zones": []
            }]
        });
        let ext_spec = lower_cast_static_rule_handler(&ext_false, 6).expect("ext_false lowers");
        assert_eq!(ext_spec.spell_queries[0].colorless, None);
        assert!(ext_spec.spell_queries[0].subtypes_any.contains("dragon"));
        assert!(ext_spec.spell_queries[0].excluded_subtypes.contains("wall"));

        // Adjacent reject: player_restriction v2 with requires_source_attached_creature: false
        let flail_false = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null, "origin_zones": [],
            "player_restriction": {"kind": "source_turn_opponents", "requires_source_attached_creature": false, "schema_version": 2},
            "player_scope": "source_opponents", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert!(lower_cast_static_rule_handler(&flail_false, 6).is_err());

        // Adjacent reject: player_restriction schema_version 3
        let mut pr_v3 = flail_false.clone();
        pr_v3["player_restriction"] = json!({"kind": "source_turn_opponents", "schema_version": 3});
        assert!(lower_cast_static_rule_handler(&pr_v3, 6).is_err());

        // Adjacent reject: colorless symbol "C" inside colors_any
        let mut bad_color = yeva.clone();
        bad_color["spell_queries"][0]["colors_any"] = json!(["C"]);
        assert!(lower_cast_static_rule_handler(&bad_color, 6).is_err());

        // Adjacent reject: duplicate origin_zone
        let dup_origin = json!({
            "affects_abilities": false, "chosen_name": false, "condition": "always",
            "event": "cast.static.rule", "handler_id": "rule.cast.prohibition.fixed-public.v1",
            "kind": "cast_prohibition", "maximum_per_turn": null,
            "origin_zones": ["graveyard", "graveyard"],
            "player_scope": "all_players", "required_enchant_spec": null, "schema_version": 1,
            "spell_queries": [{
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": ["land"], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []
            }]
        });
        assert!(lower_cast_static_rule_handler(&dup_origin, 6).is_err());

        // Adjacent reject: required_enchant_spec with controller_relation != "any"
        let mut bad_enchant = yeva.clone();
        bad_enchant["required_enchant_spec"] = json!({
            "kind": "simple_object",
            "value": {"controller_relation": "opponent", "object_kind": "creature", "schema_version": 1}
        });
        assert!(lower_cast_static_rule_handler(&bad_enchant, 6).is_err());

        // Adjacent reject: non-empty ability shell (destination present)
        let mut shell_ability = make_ability("battlefield", yeva);
        shell_ability.destination = Some("exile".to_owned());
        assert!(lower_via_ctx(6, &shell_ability).is_err());
    }

    #[test]
    fn lowers_extended_self_cast_restriction_shapes() {
        let public_fact = |fact: &str| {
            json!({
                "event": "cast.restriction",
                "handler_id": "ability.static.self-cast-restriction.v1",
                "intrinsic_condition_version": 2,
                "schema_version": 1,
                "source_condition": {
                    "amount": 1,
                    "counter_name": null,
                    "fact": fact,
                    "fact_parameter": null,
                    "kind": "public_fact_at_least",
                    "predicate": null,
                    "quantity": null,
                    "schema_version": 4
                }
            })
        };
        let call = |v: &Value| {
            let cond = v["source_condition"].as_object().unwrap();
            let kind = cond["kind"].as_str().unwrap();
            let ver = v.get("intrinsic_condition_version").and_then(Value::as_u64);
            lower_extended_self_cast_restriction(v, cond, kind, ver).unwrap()
        };

        assert_eq!(
            call(&public_fact("current_combat_before_blockers")),
            Some(CastRestriction::CombatBeforeBlockers)
        );
        assert_eq!(
            call(&public_fact("current_combat_after_blockers")),
            Some(CastRestriction::CombatAfterBlockers)
        );
        assert_eq!(
            call(&public_fact("current_declare_blockers_step")),
            Some(CastRestriction::DeclareBlockersStep)
        );
        assert_eq!(
            call(&public_fact("first_combat_before_attackers")),
            Some(CastRestriction::FirstCombatBeforeAttackers)
        );
        assert_eq!(
            call(&public_fact("any_creature_died_this_turn")),
            Some(CastRestriction::AnyCreatureDiedThisTurn)
        );
        assert_eq!(call(&public_fact("unknown_fact")), None);

        let combat_any = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 6,
            "schema_version": 1,
            "source_condition": {"kind": "combat_window", "schema_version": 1, "turn": "any"}
        });
        assert_eq!(
            call(&combat_any),
            Some(CastRestriction::CombatWindow {
                turn: CombatWindowTurn::Any
            })
        );

        let combat_opp = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 6,
            "schema_version": 1,
            "source_condition": {"kind": "combat_window", "schema_version": 1, "turn": "opponent"}
        });
        assert_eq!(
            call(&combat_opp),
            Some(CastRestriction::CombatWindow {
                turn: CombatWindowTurn::Opponent
            })
        );

        let controller_combat = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 5,
            "schema_version": 1,
            "source_condition": {"kind": "controller_combat_window", "schema_version": 1}
        });
        assert_eq!(
            call(&controller_combat),
            Some(CastRestriction::CombatWindow {
                turn: CombatWindowTurn::Controller
            })
        );

        let controller_turn = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 3,
            "schema_version": 1,
            "source_condition": {"amount": null, "counter_name": null, "kind": "controller_turn", "schema_version": 1}
        });
        assert_eq!(call(&controller_turn), Some(CastRestriction::ControllerTurn));

        let serra = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 7,
            "schema_version": 1,
            "source_condition": {"kind": "exclude_first_three_own_turns", "schema_version": 1}
        });
        assert_eq!(
            call(&serra),
            Some(CastRestriction::ExcludeFirstOwnTurns { max_excluded: 3 })
        );

        let another_spell = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "schema_version": 1,
            "source_condition": {"amount": 1, "counter_name": null, "kind": "controller_spell_cast_count_at_least", "schema_version": 1}
        });
        assert_eq!(
            call(&another_spell),
            Some(CastRestriction::ControllerSpellCastThisTurn {
                color: None,
                amount: 1
            })
        );

        let green_spell = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "spell_cast",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 16,
                    "spell_color": "G",
                    "types_all": [],
                    "types_any": []
                },
                "kind": "history_count_at_least",
                "schema_version": 8
            }
        });
        assert_eq!(
            call(&green_spell),
            Some(CastRestriction::ControllerSpellCastThisTurn {
                color: Some(ManaColor::Green),
                amount: 1
            })
        );

        let opp_life_loss = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "player_lost_life",
                    "excluded_types": [],
                    "reduction": "sum_amount",
                    "relation": "opponents",
                    "schema_version": 6,
                    "types_all": [],
                    "types_any": []
                },
                "kind": "history_count_at_least",
                "schema_version": 8
            }
        });
        assert_eq!(
            call(&opp_life_loss),
            Some(CastRestriction::OpponentLostLifeThisTurn { amount: 1 })
        );

        let two_vampires = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "intrinsic_condition_version": 2,
            "schema_version": 1,
            "source_condition": {
                "amount": 2,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null, "subtypes_all": ["vampire"],
                        "supertypes_all": [], "tapped": null, "token": null,
                        "types_all": [], "types_any": [], "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        });
        assert_eq!(
            call(&two_vampires),
            Some(CastRestriction::ControllerControlsBattlefieldSubtype {
                subtype: "vampire".to_owned(),
                amount: 2
            })
        );

        let snow_land = json!({
            "event": "cast.restriction",
            "handler_id": "ability.static.self-cast-restriction.v1",
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null, "subtypes_all": [],
                        "supertypes_all": ["snow"], "tapped": null, "token": null,
                        "types_all": ["land"], "types_any": [], "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        });
        assert_eq!(
            call(&snow_land),
            Some(CastRestriction::ControllerControlsBattlefieldSnowLand { amount: 1 })
        );
    }
}
