//! Intervening condition constants and parsers (public facts, turn history, source counters, board counts).

use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use _np_rules_native::game::artifacts::quantity::{ConditionSubject, PlayerMaximumMetric, PreviousTurnSpellMode, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope, is_valid_player_maximum_subtype};
use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::{Cardinality, InterveningCondition, SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing, ZoneTiming};
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::Zone;
use serde_json::{Map, Value};
use super::super::context::{LoweringResult, card_type_from_name, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;
use super::super::predicates::lower_object_predicate_ext;
use super::super::quantities::lower_public_query;

use super::common::{
    battlefield_predicate, condition_opt, conjuncts, eligible_shell, exact_i32_value,
    exact_nonneg_i32_value, has_modal_body, non_null_opt, parse_live_limit,
    parse_normalized_counter_name,
};

pub(super) const QUERY_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
];

pub(super) const PUBLIC_FACT_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
    "fact",
    "fact_parameter",
];

const SOURCE_COUNTER_CONDITION_KEYS: &[&str] =
    &["kind", "amount", "counter_name", "schema_version"];

const PREVIOUS_TURN_SPELL_KEYS: &[&str] = &["field", "mode", "op", "value"];

const HISTORY_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "history_query",
    "schema_version",
];

const HISTORY_QUERY_KEYS: &[&str] = &[
    "event",
    "excluded_types",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

const HISTORY_QUERY_KEYS_WITH_ORIGIN: &[&str] = &[
    "event",
    "excluded_types",
    "origin",
    "reduction",
    "relation",
    "schema_version",
    "types_all",
    "types_any",
];

fn parse_history_card_types(raw: &Value) -> Option<Vec<CardType>> {
    let arr = raw.as_array()?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let name = item.as_str()?;
        out.push(card_type_from_name(name)?);
    }
    Some(out)
}

/// Lowers `history_count_at_least` / `history_count_at_most` (sv=8) envelopes
/// whose underlying `TurnMetric` is already implemented and evaluated natively
/// (`CardsArrivedGraveyard` including `origin: null` descend shapes, and
/// `CardsDiscarded`). Fails closed on any unsupported event, reduction, scope,
/// or non-empty `excluded_types`.
pub(super) fn lower_step_history_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let raw = fixed_public_condition(node, HISTORY_CONDITION_KEYS)?;
    if exact_i32_value(raw.get("schema_version")?) != Some(8) {
        return None;
    }
    let kind = raw.get("kind")?.as_str()?;
    if !matches!(kind, "history_count_at_least" | "history_count_at_most") {
        return None;
    }
    let amount = exact_nonneg_i32_value(raw.get("amount")?)?;
    if kind == "history_count_at_least" && amount <= 0 {
        return None;
    }
    let hq = raw.get("history_query")?.as_object()?;
    let has_origin = if has_exact_keys(hq, HISTORY_QUERY_KEYS) {
        false
    } else if has_exact_keys(hq, HISTORY_QUERY_KEYS_WITH_ORIGIN) {
        if !hq.get("origin")?.is_null() {
            return None;
        }
        true
    } else {
        return None;
    };
    if exact_nonneg_i32_value(hq.get("schema_version")?)? == 0 {
        return None;
    }
    let excluded_types = hq.get("excluded_types")?.as_array()?;
    if !excluded_types.is_empty() {
        return None;
    }
    let scope = match hq.get("relation")?.as_str()? {
        "controller" => ZoneScope::Controller,
        "opponent" | "opponents" => ZoneScope::Opponent,
        "any_player" | "all_players" => ZoneScope::AllPlayers,
        _ => return None,
    };
    let event = hq.get("event")?.as_str()?;
    let reduction = hq.get("reduction")?.as_str()?;
    let types_all = parse_history_card_types(hq.get("types_all")?)?;
    let types_any = parse_history_card_types(hq.get("types_any")?)?;
    let metric = match (event, reduction) {
        ("card_arrived_graveyard", "count") => TurnMetric::CardsArrivedGraveyard {
            scope,
            from_battlefield_only: false,
            exclude_battlefield_origin: false,
            types_all,
            types_any,
        },
        ("card_discarded", "count")
            if !has_origin && types_all.is_empty() && types_any.is_empty() =>
        {
            TurnMetric::CardsDiscarded { scope }
        }
        ("player_lost_life", "max_player_amount")
            if !has_origin && types_all.is_empty() && types_any.is_empty() =>
        {
            TurnMetric::MaxPlayerLifeLost { scope }
        }
        _ => return None,
    };
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(metric),
        predicate: ObjectPredicate::default(),
        reduction: QueryReduction::Count,
    };
    let condition = if kind == "history_count_at_least" {
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: amount,
        }
    } else {
        PublicCondition::QuantityAtMost {
            quantity,
            maximum: amount,
        }
    };
    condition.validate_stable().ok()?;
    let ic = InterveningCondition::Public { condition };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::End,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(ic.clone()),
    };
    sub.validate().ok()?;
    Some(ic)
}

pub(super) fn fixed_public_condition<'a>(node: &'a Value, keys: &[&str]) -> Option<&'a Map<String, Value>> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || map.get("op")?.as_str()? != "truthy"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let raw = map.get("condition")?.as_object()?;
    if !has_exact_keys(raw, keys)
        || !raw.get("counter_name")?.is_null()
        || exact_i32_value(raw.get("schema_version")?).is_none()
    {
        return None;
    }
    Some(raw)
}

pub(super) fn lower_fixed_public_intervening(schema_version: u16, node: &Value) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || map.get("op")?.as_str()? != "truthy"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let inner = map.get("condition")?;
    let condition = super::super::quantities::lower_public_condition(inner, schema_version).ok()?;
    let ic = InterveningCondition::Public { condition };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(ic.clone()),
    };
    sub.validate().ok()?;
    Some(ic)
}

const STATE_TRIGGER_ENVELOPE_KEYS: &[&str] = &["field", "op", "value", "state_trigger"];
const STATE_TRIGGER_BODY_KEYS: &[&str] = &["schema_version", "condition"];

/// Lowers CR 603.8 `state.condition` triggers on the battlefield whose
/// `fixed_public_state_trigger` payload lowers cleanly to a `PublicCondition`
/// (and optional `fixed_public_state_condition` intervening-if guard).
/// Fails closed (`Ok(None)`) on any unrecognized envelope or unrepresented
/// `PublicCondition` shape.
pub(super) fn lower_state_condition_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != "state.condition" {
        return Ok(None);
    }
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if clauses.is_empty() || clauses.len() > 2 {
        return Ok(None);
    }

    let mut state_condition: Option<PublicCondition> = None;
    let mut intervening: Option<InterveningCondition> = None;
    for clause in clauses {
        let Some(map) = clause.as_object() else {
            return Ok(None);
        };
        if has_exact_keys(map, STATE_TRIGGER_ENVELOPE_KEYS)
            && map.get("field").and_then(Value::as_str) == Some("fixed_public_state_trigger")
            && map.get("op").and_then(Value::as_str) == Some("truthy")
            && map.get("value").and_then(Value::as_bool) == Some(true)
        {
            if state_condition.is_some() {
                return Ok(None);
            }
            let Some(body) = map.get("state_trigger").and_then(Value::as_object) else {
                return Ok(None);
            };
            if let Some(condition) = lower_animation_state_trigger(ability, body) {
                state_condition = Some(condition);
                continue;
            }
            if !has_exact_keys(body, STATE_TRIGGER_BODY_KEYS)
                || exact_nonneg_i32_value(&body["schema_version"]).is_none_or(|sv| sv <= 0)
            {
                return Ok(None);
            }
            let Ok(cond) =
                super::super::quantities::lower_public_condition(&body["condition"], schema_version)
            else {
                return Ok(None);
            };
            state_condition = Some(cond);
        } else if map.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition") {
            if intervening.is_some() {
                return Ok(None);
            }
            let Some(guard) = lower_fixed_public_intervening(schema_version, clause) else {
                return Ok(None);
            };
            intervening = Some(guard);
        } else {
            return Ok(None);
        }
    }

    let Some(condition) = state_condition else {
        return Ok(None);
    };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::StateCondition { condition },
        cardinality: Cardinality::EachMember,
        limit,
        intervening,
    };
    if sub.validate().is_err() {
        return Ok(None);
    }
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    }))
}

/// These authoring envelopes describe public state, separately from the
/// intervening source-enchantment check on the animation ability.
fn lower_animation_state_trigger(ability: &AbilityIR, body: &Map<String, Value>) -> Option<PublicCondition> {
    if !ability.has_capability("trigger.state.fixed_public_condition") {
        return None;
    }
    match body.get("schema_version")?.as_u64()? {
        8 if has_exact_keys(body, &["schema_version", "opponent_power_at_least"])
            && ability.has_capability("condition.creature.fixed_numeric_exists") => {
            let bound = exact_i32_value(&body["opponent_power_at_least"])?;
            Some(PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::Opponent,
                        types_all: vec![CardType::Creature],
                        power: Some(PowerBound::AtLeast(bound)),
                        ..battlefield_predicate()
                    },
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            })
        }
        9 if has_exact_keys(body, STATE_TRIGGER_BODY_KEYS) => {
            let condition = body.get("condition")?.as_object()?;
            if !has_exact_keys(condition, &["kind","amount","counter_name","schema_version"])
                || condition["kind"].as_str() != Some("any_player_hand_count_at_most")
                || condition["schema_version"].as_u64() != Some(1)
                || !condition["counter_name"].is_null()
            {
                return None;
            }
            let maximum = condition["amount"].as_u64()?.try_into().ok()?;
            Some(PublicCondition::AnyHandCountAtMost { maximum })
        }
        _ => None,
    }
}

pub(super) fn lower_previous_turn_spell_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if !has_exact_keys(map, PREVIOUS_TURN_SPELL_KEYS)
        || map.get("field")?.as_str()? != "previous_turn_spell_transform_condition"
        || map.get("op")?.as_str()? != "eq"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let mode = match map.get("mode")?.as_str()? {
        "no_spells" => PreviousTurnSpellMode::NoSpells,
        "one_player_two_or_more" => PreviousTurnSpellMode::OnePlayerTwoOrMore,
        _ => return None,
    };
    let condition = PublicCondition::PreviousTurnSpellCondition { mode };
    condition.validate_stable().ok()?;
    let ic = InterveningCondition::Public { condition };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(ic.clone()),
    };
    sub.validate().ok()?;
    Some(ic)
}

pub(super) fn lower_unique_player_maximum_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let raw = fixed_public_condition(node, PUBLIC_FACT_CONDITION_KEYS)?;
    if raw.get("kind")?.as_str()? != "public_fact_at_least"
        || !raw.get("predicate")?.is_null()
        || !raw.get("quantity")?.is_null()
        || !matches!(exact_i32_value(raw.get("schema_version")?), Some(4 | 6))
        || exact_nonneg_i32_value(raw.get("amount")?) != Some(1)
        || raw.get("fact")?.as_str()? != "unique_player_maximum"
    {
        return None;
    }
    let metric = match raw.get("fact_parameter")?.as_str()? {
        "life" => PlayerMaximumMetric::Life,
        "hand_count" => PlayerMaximumMetric::HandCount,
        "creature_count" => PlayerMaximumMetric::CreatureCount,
        other => {
            let subtype = other.strip_prefix("subtype:")?;
            if !is_valid_player_maximum_subtype(subtype) {
                return None;
            }
            PlayerMaximumMetric::Subtype {
                subtype: subtype.to_string(),
            }
        }
    };
    let condition = PublicCondition::UniquePlayerMaximum { metric };
    condition.validate_stable().ok()?;
    let ic = InterveningCondition::Public { condition };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(ic.clone()),
    };
    sub.validate().ok()?;
    Some(ic)
}

pub(super) fn lower_turn_history_public_fact_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
    if schema_version < 6 {
        return None;
    }
    let raw = fixed_public_condition(node, PUBLIC_FACT_CONDITION_KEYS)?;
    if raw.get("kind")?.as_str()? != "public_fact_at_least"
        || !raw.get("predicate")?.is_null()
        || !raw.get("quantity")?.is_null()
        || !raw.get("fact_parameter")?.is_null()
        || !matches!(exact_i32_value(raw.get("schema_version")?), Some(4 | 6))
    {
        return None;
    }
    let amount = exact_nonneg_i32_value(raw.get("amount")?)?;
    if amount <= 0 {
        return None;
    }
    let condition = match raw.get("fact")?.as_str()? {
        "controller_attacked_this_turn" if amount == 1 => {
            PublicCondition::ControllerAttackedThisTurn
        }
        "controller_permanent_left_this_turn" => PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::PermanentsLeft {
                    scope: ZoneScope::Controller,
                    exclude_lands: false,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: amount,
        },
        "any_creature_died_this_turn" => PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            minimum: amount,
        },
        _ => return None,
    };
    condition.validate_stable().ok()?;
    let ic = InterveningCondition::Public { condition };
    let sub = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: battlefield_predicate(),
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(ic.clone()),
    };
    sub.validate().ok()?;
    Some(ic)
}

pub(super) fn fixed_source_counter_condition(node: &Value) -> Option<&Map<String, Value>> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || !matches!(map.get("op")?.as_str()?, "truthy" | "eq")
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let raw = map.get("condition")?.as_object()?;
    if !has_exact_keys(raw, SOURCE_COUNTER_CONDITION_KEYS)
        || exact_i32_value(raw.get("schema_version")?) != Some(1)
    {
        return None;
    }
    match raw.get("kind")?.as_str()? {
        "source_counter_at_least" | "source_counter_absent" => Some(raw),
        "source_counter_at_most" if exact_i32_value(raw.get("amount")?) == Some(0) => Some(raw),
        _ => None,
    }
}

pub(super) fn fixed_source_counter_shape(node: &Value) -> Option<&Map<String, Value>> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || map.get("op")?.as_str()? != "truthy"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let raw = map.get("condition")?.as_object()?;
    if !has_exact_keys(raw, SOURCE_COUNTER_CONDITION_KEYS)
        || exact_i32_value(raw.get("schema_version")?) != Some(1)
    {
        return None;
    }
    Some(raw)
}

pub(super) fn parse_source_counter_intervening(raw: &Map<String, Value>) -> Option<InterveningCondition> {
    let counter_str = raw.get("counter_name")?.as_str()?;
    let counter = parse_normalized_counter_name(counter_str)?;
    match raw.get("kind")?.as_str()? {
        "source_counter_at_least" => {
            let minimum = exact_nonneg_i32_value(raw.get("amount")?)?;
            if minimum <= 0 {
                return None;
            }
            Some(InterveningCondition::SourceCounterAtLeast {
                counter,
                minimum: minimum as u32,
            })
        }
        "source_counter_absent" => {
            let amount = raw.get("amount")?;
            if amount.is_null() || exact_i32_value(amount) == Some(0) {
                Some(InterveningCondition::SourceCounterAbsent { counter })
            } else {
                None
            }
        }
        "source_counter_at_most" => {
            if exact_i32_value(raw.get("amount")?) == Some(0) {
                Some(InterveningCondition::SourceCounterAbsent { counter })
            } else {
                None
            }
        }
        _ => None,
    }
}

pub(super) fn lower_creature_power_exists(
    raw: &Map<String, Value>,
    schema_version: u16,
    strict: bool,
) -> LoweringResult<Option<InterveningCondition>> {
    if raw.get("kind").and_then(Value::as_str) != Some("controller_creature_numeric_exists")
        || exact_i32_value(&raw["schema_version"]) != Some(5)
        || !raw["quantity"].is_null()
        || !raw["amount"].is_null()
    {
        return Ok(None);
    }
    let predicate = lower_object_predicate_ext(
        &raw["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::ContextController),
        None,
        schema_version,
        false,
        false,
        false,
    )?;
    if strict {
        if predicate.types_all != [CardType::Creature]
            || !predicate.types_any.is_empty()
            || !predicate.subtypes_any.is_empty()
            || !predicate.colors_all.is_empty()
            || predicate.legendary.is_some()
            || predicate.exclude_source
            || !matches!(predicate.power, Some(PowerBound::AtLeast(_)))
        {
            return Ok(None);
        }
    } else if !predicate.types_all.contains(&CardType::Creature) || predicate.power.is_none() {
        return Ok(None);
    }
    Ok(Some(InterveningCondition::BattlefieldCountAtLeast {
        minimum: 1,
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::Count,
        },
    }))
}

pub(super) fn parse_battlefield_count_intervening(
    schema_version: u16,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<InterveningCondition>> {
    let kind = raw.get("kind").and_then(Value::as_str);
    if !matches!(kind, Some("query_count_at_most" | "query_count_at_least"))
        || exact_i32_value(&raw["schema_version"]) != Some(2)
        || !raw["predicate"].is_null()
    {
        return Ok(None);
    }
    let Some(bound) = exact_nonneg_i32_value(&raw["amount"]) else {
        return Ok(None);
    };
    let quantity = lower_public_query(&raw["quantity"], schema_version)?;
    if quantity.domain != QueryDomain::Battlefield {
        return Ok(None);
    }
    Ok(Some(if kind == Some("query_count_at_most") {
        InterveningCondition::BattlefieldCountAtMost {
            quantity,
            maximum: bound,
        }
    } else {
        InterveningCondition::BattlefieldCountAtLeast {
            quantity,
            minimum: bound,
        }
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn lowers_previous_turn_spell_intervening_modes() {
        for (raw_mode, expected) in [
            ("no_spells", PreviousTurnSpellMode::NoSpells),
            (
                "one_player_two_or_more",
                PreviousTurnSpellMode::OnePlayerTwoOrMore,
            ),
        ] {
            let node = json!({
                "field": "previous_turn_spell_transform_condition",
                "op": "eq",
                "value": true,
                "mode": raw_mode,
            });
            assert_eq!(
                lower_previous_turn_spell_intervening(6, &node),
                Some(InterveningCondition::Public {
                    condition: PublicCondition::PreviousTurnSpellCondition { mode: expected },
                })
            );
            assert_eq!(lower_previous_turn_spell_intervening(5, &node), None);
        }
    }

    #[test]
    fn rejects_invalid_previous_turn_spell_intervening_shapes() {
        let bad_mode = json!({
            "field": "previous_turn_spell_transform_condition",
            "op": "eq",
            "value": true,
            "mode": "three_or_more",
        });
        assert_eq!(lower_previous_turn_spell_intervening(6, &bad_mode), None);

        let bad_value = json!({
            "field": "previous_turn_spell_transform_condition",
            "op": "eq",
            "value": false,
            "mode": "no_spells",
        });
        assert_eq!(lower_previous_turn_spell_intervening(6, &bad_value), None);

        let bad_op = json!({
            "field": "previous_turn_spell_transform_condition",
            "op": "truthy",
            "value": true,
            "mode": "no_spells",
        });
        assert_eq!(lower_previous_turn_spell_intervening(6, &bad_op), None);

        let extra_key = json!({
            "field": "previous_turn_spell_transform_condition",
            "op": "eq",
            "value": true,
            "mode": "no_spells",
            "extra": 1,
        });
        assert_eq!(lower_previous_turn_spell_intervening(6, &extra_key), None);
    }

    #[test]
    fn lowers_turn_history_controller_attacked_and_rejects_bad_amount() {
        let ok = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "public_fact_at_least",
                "amount": 1,
                "counter_name": null,
                "predicate": null,
                "quantity": null,
                "schema_version": 6,
                "fact": "controller_attacked_this_turn",
                "fact_parameter": null,
            },
        });
        assert_eq!(
            lower_turn_history_public_fact_intervening(6, &ok),
            Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerAttackedThisTurn,
            })
        );
        assert_eq!(lower_turn_history_public_fact_intervening(5, &ok), None);

        let bad_amount = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "public_fact_at_least",
                "amount": 2,
                "counter_name": null,
                "predicate": null,
                "quantity": null,
                "schema_version": 6,
                "fact": "controller_attacked_this_turn",
                "fact_parameter": null,
            },
        });
        assert_eq!(
            lower_turn_history_public_fact_intervening(6, &bad_amount),
            None
        );
    }

    #[test]
    fn fixed_public_intervening_rejects_pre_v6_and_bad_envelope() {
        let node = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "public_fact_at_least",
                "amount": 1,
                "counter_name": null,
                "predicate": null,
                "quantity": null,
                "schema_version": 6,
                "fact": "controller_attacked_this_turn",
                "fact_parameter": null,
            },
        });
        assert_eq!(lower_fixed_public_intervening(5, &node), None);

        let wrong_op = json!({
            "field": "fixed_public_state_condition",
            "op": "eq",
            "value": true,
            "condition": {},
        });
        assert_eq!(lower_fixed_public_intervening(6, &wrong_op), None);
    }

    #[test]
    fn lowers_descend_card_arrived_graveyard_and_card_discarded_history_intervening() {
        let descend = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "card_arrived_graveyard",
                    "excluded_types": [],
                    "origin": null,
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 2,
                    "types_all": [],
                    "types_any": [
                        "artifact",
                        "battle",
                        "creature",
                        "enchantment",
                        "land",
                        "planeswalker",
                    ],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &descend),
            Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsArrivedGraveyard {
                            scope: ZoneScope::Controller,
                            from_battlefield_only: false,
                            exclude_battlefield_origin: false,
                            types_all: vec![],
                            types_any: vec![
                                CardType::Artifact,
                                CardType::Battle,
                                CardType::Creature,
                                CardType::Enchantment,
                                CardType::Land,
                                CardType::Planeswalker,
                            ],
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            })
        );
        assert_eq!(lower_step_history_intervening(5, &descend), None);

        let discard_any = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "card_discarded",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &discard_any),
            Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDiscarded {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 1,
                },
            })
        );

        let no_discard = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_most",
                "amount": 0,
                "counter_name": null,
                "history_query": {
                    "event": "card_discarded",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &no_discard),
            Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CardsDiscarded {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
                },
            })
        );
    }

    #[test]
    fn rejects_invalid_step_history_intervening_shapes() {
        let non_null_origin = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "card_arrived_graveyard",
                    "excluded_types": [],
                    "origin": "battlefield",
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 2,
                    "types_all": [],
                    "types_any": ["creature"],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(lower_step_history_intervening(6, &non_null_origin), None);

        let unknown_event = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 1,
                "counter_name": null,
                "history_query": {
                    "event": "card_arrived_exile",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(lower_step_history_intervening(6, &unknown_event), None);

        let max_player_amount = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 4,
                "counter_name": null,
                "history_query": {
                    "event": "player_lost_life",
                    "excluded_types": [],
                    "reduction": "max_player_amount",
                    "relation": "any_player",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &max_player_amount),
            Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::MaxPlayerLifeLost {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 4,
                },
            })
        );
        assert_eq!(lower_step_history_intervening(5, &max_player_amount), None);

        let max_player_amount_with_origin = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 4,
                "counter_name": null,
                "history_query": {
                    "event": "player_lost_life",
                    "excluded_types": [],
                    "origin": null,
                    "reduction": "max_player_amount",
                    "relation": "opponents",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &max_player_amount_with_origin),
            None
        );

        let max_player_amount_with_type = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 2,
                "counter_name": null,
                "history_query": {
                    "event": "player_lost_life",
                    "excluded_types": [],
                    "reduction": "max_player_amount",
                    "relation": "opponents",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": ["creature"],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(
            lower_step_history_intervening(6, &max_player_amount_with_type),
            None
        );

        let zero_at_least = json!({
            "field": "fixed_public_state_condition",
            "op": "truthy",
            "value": true,
            "condition": {
                "kind": "history_count_at_least",
                "amount": 0,
                "counter_name": null,
                "history_query": {
                    "event": "card_discarded",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 8,
            },
        });
        assert_eq!(lower_step_history_intervening(6, &zero_at_least), None);
    }

    #[test]
    fn lowers_and_rejects_unique_player_maximum_intervening() {
        let make_node = |param: &str, amount: i32, sv: i32| {
            json!({
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": true,
                "condition": {
                    "kind": "public_fact_at_least",
                    "amount": amount,
                    "counter_name": null,
                    "predicate": null,
                    "quantity": null,
                    "schema_version": sv,
                    "fact": "unique_player_maximum",
                    "fact_parameter": param,
                },
            })
        };

        for (param, expected) in [
            ("life", PlayerMaximumMetric::Life),
            ("hand_count", PlayerMaximumMetric::HandCount),
            ("creature_count", PlayerMaximumMetric::CreatureCount),
            (
                "subtype:wizard",
                PlayerMaximumMetric::Subtype {
                    subtype: "wizard".to_string(),
                },
            ),
        ] {
            let node = make_node(param, 1, 4);
            assert_eq!(
                lower_unique_player_maximum_intervening(6, &node),
                Some(InterveningCondition::Public {
                    condition: PublicCondition::UniquePlayerMaximum { metric: expected },
                })
            );
            assert_eq!(lower_unique_player_maximum_intervening(5, &node), None);
        }

        assert_eq!(
            lower_unique_player_maximum_intervening(6, &make_node("life", 2, 4)),
            None
        );
        assert_eq!(
            lower_unique_player_maximum_intervening(6, &make_node("life", 1, 5)),
            None
        );
        assert_eq!(
            lower_unique_player_maximum_intervening(6, &make_node("land_count", 1, 4)),
            None
        );
        assert_eq!(
            lower_unique_player_maximum_intervening(6, &make_node("subtype:Wizard", 1, 4)),
            None
        );
        assert_eq!(
            lower_unique_player_maximum_intervening(6, &make_node("subtype:", 1, 4)),
            None
        );
    }

    fn make_state_ability(event_condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            key: "test:state".into(),
            ability_id: "test:state".into(),
            face_id: Some("front".into()),
            event: "state.condition".into(),
            active_zone: "battlefield".into(),
            destination: None,
            trust_level: "trusted".into(),
            requires_arbiter: false,
            coverage: vec!["fixed-public-state-trigger".into()],
            capability_dependencies: vec![],
            effects: vec![json!({"op": "sacrifice_source"})],
            modes: vec![],
            handlers: vec![],
            target_schema: None,
            cost_schema: None,
            event_condition,
            trigger_limit: None,
            provenance: json!({}),
        }
    }

    #[test]
    fn lowers_state_condition_query_life_and_counter_triggers() {
        let no_swamps = json!({
            "field": "fixed_public_state_trigger",
            "op": "truthy",
            "value": true,
            "state_trigger": {
                "schema_version": 1,
                "condition": {
                    "amount": 0,
                    "counter_name": null,
                    "kind": "query_count_at_most",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": ["swamp"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["land"],
                            "types_any": [],
                            "zones": ["battlefield"],
                        },
                        "schema_version": 1,
                        "scope": "controller_zone",
                    },
                    "schema_version": 2,
                },
            },
        });
        let ab = make_state_ability(Some(no_swamps));
        assert!(matches!(
            lower_state_condition_subscription(6, &ab).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::StateCondition {
                        condition: PublicCondition::QuantityAtMost { maximum: 0, .. },
                    },
                    intervening: None,
                    ..
                }),
            })
        ));
        assert_eq!(lower_state_condition_subscription(5, &ab).unwrap(), None);

        let opal = json!({
            "all": [
                {
                    "field": "fixed_public_state_trigger",
                    "op": "truthy",
                    "value": true,
                    "state_trigger": {
                        "schema_version": 11,
                        "condition": {
                            "amount": 10,
                            "counter_name": null,
                            "kind": "controller_life_at_most",
                            "schema_version": 1,
                        },
                    },
                },
                {
                    "field": "fixed_public_state_condition",
                    "op": "truthy",
                    "value": true,
                    "condition": {
                        "amount": null,
                        "counter_name": null,
                        "kind": "source_matches_query",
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
                            "types_all": ["enchantment"],
                            "types_any": [],
                            "zones": ["battlefield"],
                        },
                        "quantity": null,
                        "schema_version": 2,
                    },
                },
            ],
        });
        assert!(matches!(
            lower_state_condition_subscription(6, &make_state_ability(Some(opal))).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::StateCondition {
                        condition: PublicCondition::ControllerLifeAtMost { maximum: 10 },
                    },
                    intervening: Some(InterveningCondition::Public {
                        condition: PublicCondition::ObjectMatches {
                            subject: ConditionSubject::Source,
                            ..
                        },
                    }),
                    ..
                }),
            })
        ));

        let reactor = json!({
            "field": "fixed_public_state_trigger",
            "op": "truthy",
            "value": true,
            "state_trigger": {
                "schema_version": 5,
                "condition": {
                    "amount": 20,
                    "counter_name": "charge",
                    "kind": "source_counter_at_least",
                    "schema_version": 1,
                },
            },
        });
        assert!(matches!(
            lower_state_condition_subscription(6, &make_state_ability(Some(reactor))).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::StateCondition {
                        condition: PublicCondition::SourceCounterAtLeast { minimum: 20, .. },
                    },
                    ..
                }),
            })
        ));
    }

    #[test]
    fn animation_state_conditions_require_exact_typed_witnesses() {
        let hand_empty = json!({
            "field": "fixed_public_state_trigger",
            "op": "truthy",
            "value": true,
            "state_trigger": {
                "schema_version": 9,
                "condition": {
                    "amount": 0,
                    "counter_name": null,
                    "kind": "any_player_hand_count_at_most",
                    "schema_version": 1,
                },
            },
        });
        assert_eq!(
            lower_state_condition_subscription(6, &make_state_ability(Some(hand_empty.clone()))).unwrap(),
            None
        );
        let mut hand_ability = make_state_ability(Some(hand_empty));
        hand_ability.capability_dependencies.push("trigger.state.fixed_public_condition".into());
        assert!(matches!(lower_state_condition_subscription(6, &hand_ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::StateCondition { condition: PublicCondition::AnyHandCountAtMost { maximum: 0 } },
                ..
            }) })));
        hand_ability.event_condition.as_mut().unwrap()["state_trigger"]["condition"]["counter_name"] = json!("charge");
        assert!(lower_state_condition_subscription(6, &hand_ability).unwrap().is_none());

        let opp_power = json!({
            "field": "fixed_public_state_trigger",
            "op": "truthy",
            "value": true,
            "state_trigger": {
                "schema_version": 8,
                "opponent_power_at_least": 4,
            },
        });
        assert_eq!(
            lower_state_condition_subscription(6, &make_state_ability(Some(opp_power.clone()))).unwrap(),
            None
        );
        let guard = json!({ "field":"fixed_public_state_condition", "op":"truthy", "value":true,
            "condition":{"amount":null,"counter_name":null,"kind":"source_matches_query",
                "predicate":{"types_all":["enchantment"],"zones":["battlefield"]},
                "quantity":null,"schema_version":2} });
        let mut opponent_ability = make_state_ability(Some(json!({"all":[opp_power,guard]})));
        opponent_ability.capability_dependencies = ["trigger.state.fixed_public_condition",
            "condition.creature.fixed_numeric_exists"].into_iter().map(str::to_owned).collect();
        assert!(matches!(lower_state_condition_subscription(6, &opponent_ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::StateCondition { condition: PublicCondition::QuantityAtLeast { quantity, minimum: 1, .. } },
                ..
            }) }) if quantity.predicate.controller == ControllerRelation::Opponent
                && quantity.predicate.types_all == [CardType::Creature]
                && quantity.predicate.power == Some(PowerBound::AtLeast(4))));
        let mut wrong_type = opponent_ability.clone();
        wrong_type.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["types_all"] = json!(["artifact"]);
        assert!(lower_state_condition_subscription(6, &wrong_type).unwrap().is_none());
        opponent_ability.event_condition.as_mut().unwrap()["all"][0]["state_trigger"]["controller"] = json!("any");
        assert!(lower_state_condition_subscription(6, &opponent_ability).unwrap().is_none());
    }
}
