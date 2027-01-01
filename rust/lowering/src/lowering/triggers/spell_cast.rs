//! Spell cast, keyword spell-cast, qualified spell-cast query, and cast-or-copy trigger lowerers.

pub(crate) mod extort;
pub(crate) mod extort_s01_remaining;

use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::artifacts::object_predicate::{ObjectPredicate, SeatRelation};
use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{EventTimePhase, InterveningCondition, SourceRoster, SubjectRelation, Timing};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};
use super::super::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;
use super::super::predicates::{parse_card_type, parse_zone};

use super::common::{all_exact, build_subscription, condition_opt, conjuncts, controller_clause, eligible_shell, exact_i32_value, exact_nonneg_i32_value, has_modal_body, is_atom, is_truthy_atom, json_exact_eq, non_null_opt, parse_live_limit, source_object_clause};
use super::intervening::{lower_fixed_public_intervening, lower_turn_history_public_fact_intervening};
use super::{COVERAGE_BATCH, COVERAGE_INTERVENING, COVERAGE_PUBLIC_STATE_INTERVENING};
use super::predicates::lower_spell_cast_clauses;

/// Bind an expend threshold to committed mana spent casting spells.
pub(super) fn lower_expend_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    let invalid = || LoweringError::native("unsupported spell.mana_paid threshold subscription");
    if schema_version < 6
        || ability.event != "spell.mana_paid"
        || !ability.has_capability("trigger.event.expend")
        || ability.has_coverage(super::COVERAGE_MULTI_EVENT)
        || !eligible_shell(ability, &["battlefield"], true, true, false, false, false, true)
        || !ability.modes.is_empty()
    {
        return Err(invalid());
    }
    let threshold = condition_opt(ability).and_then(expend_threshold).ok_or_else(invalid)?;
    build_subscription(
        SourceRoster::Battlefield, Timing::Expend { threshold }, false, None, None,
    )
}

pub(super) fn expend_threshold(condition: &Value) -> Option<u32> {
    let clauses = condition
        .get("all")
        .and_then(Value::as_array)
        .filter(|rows| {
            rows.len() == 3
                && condition.as_object().is_some_and(|map| has_exact_keys(map, &["all"]))
        })?;
    let threshold = clauses
        .iter()
        .find(|row| row.get("field").and_then(Value::as_str) == Some("mana_before"))
        .and_then(|row| row.get("value"))
        .and_then(Value::as_u64)
        .and_then(|value| u32::try_from(value).ok())
        .filter(|value| *value != 0)?;
    let expected = [
        json!({"field":"player","op":"eq","value":"$source.controller"}),
        json!({"field":"mana_before","op":"lt","value":threshold}),
        json!({"field":"mana_after","op":"gte","value":threshold}),
    ];
    expected.iter().all(|atom| clauses.iter().any(|row| row == atom)).then_some(threshold)
}

/// V6-only fallback lowering for `spell.cast` observer triggers
/// (`TriggerEvent::SpellCastObserved`):
/// - Heroic: `controller == $source.controller` and `targets contains_any [$source.ref]`
/// - `caster_spell_number`: `caster_spell_number == N` or `>= N` (N >= 1) with optional
///   `controller eq/ne $source.controller`, `controller ne $active_player`, and
///   `active_player eq/ne $source.controller`
/// - Turn/active-player filters alone (`active_player eq/ne $source.controller`,
///   `controller ne $active_player`) with optional `controller eq/ne $source.controller`
pub(super) fn lower_spell_cast_observed(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let has_intervening = ability.has_coverage(COVERAGE_INTERVENING);
    if schema_version < 6
        || ability.event != "spell.cast"
        || ability.active_zone != "battlefield"
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }

    let source_controller = Value::String("$source.controller".to_string());
    let active_player_ref = Value::String("$active_player".to_string());
    let source_targets = json!(["$source.ref"]);

    let mut caster: Option<PlayerRelation> = None;
    let mut targets_source = false;
    let mut spell_number: Option<u32> = None;
    let mut spell_number_min: Option<u32> = None;
    let mut off_turn = false;
    let mut caster_not_active_player = false;
    let mut caster_is_active_player = false;
    let mut own_turn = false;

    for clause in clauses {
        if let Some(value) = is_atom(clause, "controller", "eq") {
            if json_exact_eq(value, &active_player_ref) {
                if caster_is_active_player || caster_not_active_player {
                    return Ok(None);
                }
                caster_is_active_player = true;
            } else if caster.is_none() && json_exact_eq(value, &source_controller) {
                caster = Some(PlayerRelation::Controller);
            } else {
                return Ok(None);
            }
        } else if let Some(value) = is_atom(clause, "controller", "ne") {
            if json_exact_eq(value, &source_controller) {
                if caster.is_some() {
                    return Ok(None);
                }
                caster = Some(PlayerRelation::Opponent);
            } else if json_exact_eq(value, &active_player_ref) {
                if caster_not_active_player || caster_is_active_player {
                    return Ok(None);
                }
                caster_not_active_player = true;
            } else {
                return Ok(None);
            }
        } else if let Some(value) = is_atom(clause, "targets", "contains_any") {
            if targets_source || !json_exact_eq(value, &source_targets) {
                return Ok(None);
            }
            targets_source = true;
        } else if let Some(value) = is_atom(clause, "caster_spell_number", "eq") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if spell_number.is_some() || spell_number_min.is_some() || n < 1 {
                return Ok(None);
            }
            spell_number = Some(n);
        } else if let Some(value) = is_atom(clause, "caster_spell_number", "gte") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if spell_number.is_some() || spell_number_min.is_some() || n < 1 {
                return Ok(None);
            }
            spell_number_min = Some(n);
        } else if let Some(value) = is_atom(clause, "active_player", "ne") {
            if off_turn || own_turn || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            off_turn = true;
        } else if let Some(value) = is_atom(clause, "active_player", "eq") {
            if off_turn || own_turn || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            own_turn = true;
        } else {
            return Ok(None);
        }
    }

    let is_heroic = targets_source
        && caster == Some(PlayerRelation::Controller)
        && spell_number.is_none()
        && spell_number_min.is_none()
        && !off_turn
        && !caster_not_active_player
        && !caster_is_active_player
        && !own_turn;
    let is_spell_number = !targets_source
        && (spell_number.is_some_and(|n| n >= 1) || spell_number_min.is_some_and(|n| n >= 1));
    let is_turn_filter = !targets_source
        && (off_turn || caster_not_active_player || caster_is_active_player || own_turn);
    if !is_heroic && !is_spell_number && !is_turn_filter {
        return Ok(None);
    }
    if has_intervening && (is_heroic || is_spell_number || !is_turn_filter) {
        return Ok(None);
    }

    let event = TriggerEvent::SpellCastObserved {
        caster: caster.unwrap_or(PlayerRelation::Any),
        targets_source,
        spell_number,
        spell_number_min,
        off_turn,
        caster_not_active_player,
        caster_is_active_player,
        own_turn,
    };
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(AbilityKind::Triggered { event }))
}

pub(super) fn exact_keyword_spell_cast_handler(
    ability: &AbilityIR,
    handler_id: &str,
    keyword_kind: &str,
) -> bool {
    ability.handlers.len() == 1
        && json_exact_eq(
            &ability.handlers[0],
            &json!({
                "event": "spell.cast",
                "handler_id": handler_id,
                "schema_version": 1,
                "fragment": {
                    "kind": "spell_cast_keyword_trigger",
                    "value": {
                        "amount": 1,
                        "kind": keyword_kind,
                        "schema_version": 1,
                    },
                },
            }),
        )
}

/// Lower the exact `ability.trigger.prowess.v1` battlefield envelope directly
/// to `TriggerEvent::Prowess` while keeping each printed instance separate so
/// multi-prowess permanents stack distinct triggers (CR 702.108b).
pub(super) fn lower_keyword_spell_cast_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast" || ability.handlers.len() != 1 {
        return Ok(None);
    }
    let handler_id = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str);
    if handler_id == Some("ability.trigger.commander-cast-copy.v1") {
        return Err(LoweringError::native(
            "commander-cast-copy trigger (ability.trigger.commander-cast-copy.v1) fails closed: missing TriggerEvent/Timing commander_cast_copy variant and Quantity commander_cast_count field in rules-runtime AST",
        ));
    }
    if ability.active_zone != "battlefield" || handler_id != Some("ability.trigger.prowess.v1") {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "prowess keyword trigger (TriggerEvent::Prowess) requires schema-v6",
        ));
    }
    let expected_condition = [
        controller_clause(),
        json!({"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}),
    ];
    let expected_effect = json!({
        "card": "$source.zone_object",
        "op": "modify_stats_until_end_of_turn",
        "power": 1,
        "toughness": 1,
    });
    if !exact_keyword_spell_cast_handler(ability, "ability.trigger.prowess.v1", "prowess")
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.destination.is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
        || !all_exact(&conjuncts(condition_opt(ability)), &expected_condition)
        || ability.effects.len() != 1
        || !json_exact_eq(&ability.effects[0], &expected_effect)
    {
        return Err(LoweringError::native(
            "malformed prowess spell.cast trigger envelope",
        ));
    }
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::Prowess,
    }))
}

pub(in crate::lowering) fn self_cast_land_search(ability: &AbilityIR) -> bool {
    ability.event == "spell.cast" && ability.active_zone == "stack"
        && ability.handlers.is_empty() && ability.modes.is_empty()
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none() && ability.destination.is_none()
        && !ability.requires_arbiter
        && all_exact(&conjuncts(condition_opt(ability)), &[controller_clause(), source_object_clause()])
        && ["library.search.fixed_to_battlefield", "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast", "trigger.placement.apnap"].into_iter()
            .all(|cap| ability.has_capability(cap))
        && ability.effects == [json!({"op":"search","zone":"library","count":{"minimum":1,"maximum":1},
            "selector":{"types":["land"]},"destination":"battlefield","shuffle_after":true})]
}

pub(in crate::lowering) fn self_kicked_cast_land_exile(ability: &AbilityIR) -> bool {
    ability.event == "spell.cast" && ability.active_zone == "stack"
        && ability.has_coverage(COVERAGE_INTERVENING)
        && ability.handlers.is_empty() && ability.modes.is_empty()
        && ability.cost_schema.is_none() && ability.trigger_limit.is_none() && ability.destination.is_none()
        && !ability.requires_arbiter
        && all_exact(&conjuncts(condition_opt(ability)), &[
            controller_clause(), source_object_clause(), json!({"field":"kicked","op":"truthy","value":true}),
        ])
        && ["casting.kicker.fixed_mana", "permanent.exile.effect", "target.revalidate_resolution",
            "trigger.condition.source_spell_kicked", "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast", "trigger.placement.apnap"].into_iter()
            .all(|cap| ability.has_capability(cap))
        && ability.target_schema.as_ref() == Some(&json!({
            "categories":["permanent"],"count":1,"types_any":["land"],"zones":["battlefield"]
        }))
        && ability.effects == [json!({"op":"exile_permanent","card":"$target.0"})]
}

pub(super) fn lower_self_spell_cast(schema_version: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "self spell.cast trigger (TriggerEvent::SelfSpellCast) requires schema-v6",
        ));
    }
    use _np_rules_native::game::artifacts::TriggerEvent;
    if crate::lowering::choose_option::top_library_cast::plan(ability)
        == Some(_np_rules_native::game::artifacts::instruction::TopLibraryCast::RevealFourSharedName)
    {
        return Ok(AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast });
    }
    if self_kicked_cast_land_exile(ability) {
        return Ok(AbilityKind::Triggered { event: TriggerEvent::SelfKickedSpellCast });
    }
    let prior_cast_clause = json!({"field":"caster_spell_number","op":"gte","value":2});
    if conjuncts(condition_opt(ability)).iter().any(|node| **node == prior_cast_clause) {
        let required = [
            "condition.history.fixed_public_query", "stack.copy.cast_event_spell",
            "trigger.condition.fixed_public_state", "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
        ];
        let copy_self = json!({"op":"copy_stack_item","stack":"$context.stack",
            "copy_source":"$context.event_spell_copy_source","retain_targets_only":true});
        if ability.active_zone != "stack" || ability.event != "spell.cast"
            || !ability.has_coverage(COVERAGE_INTERVENING) || ability.has_coverage(COVERAGE_BATCH)
            || !ability.handlers.is_empty() || !ability.modes.is_empty()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || ability.destination.is_some()
            || !required.iter().all(|cap| ability.has_capability(cap))
            || !all_exact(&conjuncts(condition_opt(ability)),
                &[controller_clause(), source_object_clause(), prior_cast_clause])
            || ability.effects != [copy_self]
        {
            return Err(LoweringError::native("prior-cast copy requires its precise self cast and ordered receipt"));
        }
        return Ok(AbilityKind::Triggered { event: TriggerEvent::SelfSpellCastAfterPriorCast });
    }
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield", "stack"],
        !allow_modal,
        true,
        false,
        false,
        false,
        false,
    ) {
        return Err(LoweringError::native(
            "self spell.cast trigger carries unsupported zone, limit, batch, or intervening modifiers",
        ));
    }
    let cond = condition_opt(ability);
    let valid_cond = match cond {
        None => true,
        Some(c) => {
            json_exact_eq(c, &source_object_clause())
                || all_exact(
                    &conjuncts(Some(c)),
                    &[controller_clause(), source_object_clause()],
                )
        }
    };
    if !valid_cond {
        return Err(LoweringError::native(
            "self spell.cast trigger requires no condition or exact card == $source.ref (optionally with controller == $source.controller)",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::SelfSpellCast,
    })
}

struct QualifiedSpellCastQuery {
    count: u32,
    origin: Option<Zone>,
    minimum_colors: Option<u8>,
    types_all: Vec<CardType>,
    types_any: Vec<CardType>,
    excluded_types: Vec<CardType>,
}

fn parse_card_type_list(value: &Value) -> Option<Vec<CardType>> {
    let arr = value.as_array()?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let ty = parse_card_type(item.as_str()?).ok()?;
        if out.contains(&ty) {
            return None;
        }
        out.push(ty);
    }
    Some(out)
}

fn parse_qualified_spell_cast_query(node: &Value) -> Option<QualifiedSpellCastQuery> {
    let map = node.as_object()?;
    let (minimum_colors, expected_keys) = match exact_i32_value(map.get("schema_version")?)? {
        1 => (
            None,
            &["field", "op", "query", "schema_version", "value"][..],
        ),
        2 => {
            let min = map
                .get("minimum_colors")?
                .as_u64()
                .and_then(|raw| u8::try_from(raw).ok())
                .filter(|&n| (1..=5).contains(&n))?;
            (
                Some(min),
                &[
                    "field",
                    "minimum_colors",
                    "op",
                    "query",
                    "schema_version",
                    "value",
                ][..],
            )
        }
        _ => return None,
    };
    if !has_exact_keys(map, expected_keys)
        || map.get("field")?.as_str()? != "qualified_spell_cast_number"
        || map.get("op")?.as_str()? != "eq"
    {
        return None;
    }
    let count = map
        .get("value")?
        .as_u64()
        .and_then(|raw| u32::try_from(raw).ok())?;
    if count < 1 {
        return None;
    }
    let query = map.get("query")?.as_object()?;
    let qsv = exact_i32_value(query.get("schema_version")?)?;
    let origin = match qsv {
        1 => {
            if !has_exact_keys(
                query,
                &[
                    "event",
                    "excluded_types",
                    "reduction",
                    "relation",
                    "schema_version",
                    "types_all",
                    "types_any",
                ],
            ) {
                return None;
            }
            None
        }
        2 => {
            if !has_exact_keys(
                query,
                &[
                    "event",
                    "excluded_types",
                    "origin",
                    "reduction",
                    "relation",
                    "schema_version",
                    "types_all",
                    "types_any",
                ],
            ) {
                return None;
            }
            Some(parse_zone(query.get("origin")?.as_str()?).ok()?)
        }
        _ => return None,
    };
    if query.get("event")?.as_str()? != "spell_cast"
        || query.get("reduction")?.as_str()? != "count"
        || query.get("relation")?.as_str()? != "controller"
    {
        return None;
    }
    Some(QualifiedSpellCastQuery {
        count,
        origin,
        minimum_colors,
        types_all: parse_card_type_list(query.get("types_all")?)?,
        types_any: parse_card_type_list(query.get("types_any")?)?,
        excluded_types: parse_card_type_list(query.get("excluded_types")?)?,
    })
}

pub(super) fn parse_event_time_phase(name: &str) -> Option<EventTimePhase> {
    match name {
        "beginning" => Some(EventTimePhase::Beginning),
        "precombat_main" => Some(EventTimePhase::PrecombatMain),
        "combat" => Some(EventTimePhase::Combat),
        "postcombat_main" => Some(EventTimePhase::PostcombatMain),
        "ending" => Some(EventTimePhase::Ending),
        _ => None,
    }
}

fn same_card_type_set(a: &[CardType], b: &[CardType]) -> bool {
    a.len() == b.len() && a.iter().all(|ty| b.contains(ty))
}

fn lower_source_renowned_intervening(
    schema_version: u16,
    node: &Value,
) -> Option<InterveningCondition> {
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
    let cond = map.get("condition")?.as_object()?;
    if !has_exact_keys(
        cond,
        &[
            "amount",
            "counter_name",
            "fact",
            "fact_parameter",
            "kind",
            "predicate",
            "quantity",
            "schema_version",
        ],
    ) || exact_i32_value(cond.get("schema_version")?)? != 4
        || cond.get("kind")?.as_str()? != "public_fact_at_least"
        || cond.get("fact")?.as_str()? != "source_renowned"
        || exact_i32_value(cond.get("amount")?)? != 1
        || !cond.get("counter_name")?.is_null()
        || !cond.get("fact_parameter")?.is_null()
        || !cond.get("predicate")?.is_null()
        || !cond.get("quantity")?.is_null()
    {
        return None;
    }
    Some(InterveningCondition::SourceRenowned)
}

fn qualified_spell_cast_query_matches(
    query: &QualifiedSpellCastQuery,
    predicate: &ObjectPredicate,
    from_zone: Option<Zone>,
    exclude_from_zone: Option<Zone>,
    creature_target_controllers: bool,
    kicked: bool,
    subject: SubjectRelation,
    has_extra_filters: bool,
    allow_single_type_alias: bool,
) -> bool {
    let baseline = ObjectPredicate {
        zones: vec![Zone::Stack],
        controller: predicate.controller,
        types_all: predicate.types_all.clone(),
        types_any: predicate.types_any.clone(),
        types_none: predicate.types_none.clone(),
        minimum_color_count: query.minimum_colors,
        ..ObjectPredicate::default()
    };
    let types_match = (same_card_type_set(&predicate.types_all, &query.types_all)
        && same_card_type_set(&predicate.types_any, &query.types_any))
        || (allow_single_type_alias
            && predicate.types_all.is_empty()
            && query.types_any.is_empty()
            && predicate.types_any.len() == 1
            && query.types_all == predicate.types_any);
    subject == SubjectRelation::Any
        && from_zone == query.origin
        && exclude_from_zone.is_none()
        && !creature_target_controllers
        && !kicked
        && !has_extra_filters
        && predicate == &baseline
        && types_match
        && same_card_type_set(&predicate.types_none, &query.excluded_types)
}

/// A command-zone card is an object with its own exact incarnation. An emblem
/// has a separate identity and must never enter this observer roster.
pub(super) fn lower_command_cast(
    schema_version: u16, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != "spell.cast"
        || !eligible_shell(ability, &["command"], true, false, false, false, true, true)
        || !ability.has_capability("trigger.event.eminence_source_present")
        || ability.has_capability("object.emblem.compiled_abilities")
        || !ability.has_coverage("command-or-battlefield-intervening-trigger")
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        || !ability.modes.is_empty()
        || !matches!(ability.effects.as_slice(), [body] if body.get("op").and_then(Value::as_str) == Some("create_token")
            && body.get("controller").and_then(Value::as_str) == Some("$controller")
            && body.get("quantity").and_then(Value::as_u64) == Some(1))
    {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    let Some(subtype) = clauses.iter()
        .find_map(|c| is_atom(c, "subtypes", "contains_any"))
        .and_then(Value::as_array)
        .and_then(|a| if let [v] = a.as_slice() { v.as_str() } else { None })
        .filter(|s| !s.is_empty() && s.trim() == *s)
    else { return Ok(None) };
    let guard = json!({
        "field":"fixed_public_state_condition","op":"truthy","value":true,"condition":{
            "schema_version":2,"kind":"source_matches_query","amount":null,"counter_name":null,
            "quantity":null,"predicate":{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],
                "types_any":[],"zones":["command"]
            }
        }
    });
    if !all_exact(&clauses, &[
        controller_clause(),
        json!({"field":"object_id","op":"ne","value":"$source.object_id"}),
        json!({"field":"subtypes","op":"contains_any","value":[subtype]}),
        guard,
    ]) {
        return Ok(None);
    }
    let timing = Timing::other_subtype_spell_by_controller(subtype);
    build_subscription(
        SourceRoster::Command, timing, false, None,
        Some(InterveningCondition::SourceInZone { zone: Zone::Command }),
    ).map(Some)
}

/// Match the typed colored-cast/counter envelope and preserve the live
/// intervening condition at both discovery and resolution.
fn lower_colored_cast_counter_threshold(
    schema_version: u16,
    ability: &AbilityIR,
    condition: &Value,
) -> LoweringResult<AbilityKind> {
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::quantity::{
        PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use super::super::predicates::parse_color;

    let invalid = || LoweringError::native("invalid colored spell cast and source counter threshold");
    let body = condition.get("source_threshold_cast_counter").ok_or_else(invalid)?;
    let color = body.get("color").and_then(Value::as_str)
        .filter(|color| matches!(*color, "W" | "U" | "B" | "R" | "G"))
        .ok_or_else(invalid)?;
    let bound = body.get("bound").and_then(Value::as_u64)
        .and_then(|bound| i32::try_from(bound).ok()).filter(|bound| *bound > 0)
        .ok_or_else(invalid)?;
    if schema_version < 6
        || !eligible_shell(ability, &["battlefield"], true, false, false, false, true, true)
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_coverage("source-pinned-colored-cast-counter-threshold-v1")
        || !ability.has_capability("trigger.condition.source_cast_counter_below")
        || !ability.has_capability("counter.producer.fixed_effect")
        || !ability.modes.is_empty()
        || ability.effects.as_slice() != [json!({
            "amount":1, "card":"$source.zone_object", "counter":"+1/+1",
            "op":"place_counters", "source":"$source"
        })]
        || condition != &json!({
            "field":"source_threshold_cast_counter", "op":"truthy", "value":true,
            "source_threshold_cast_counter":{"bound":bound, "color":color, "schema_version":1}
        })
    {
        return Err(invalid());
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::colored_cast_by_controller(parse_color(color)?),
        false,
        None,
        Some(InterveningCondition::Public {
            condition: PublicCondition::QuantityAtMost {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceCounter { counter: CounterKind::PlusOnePlusOne },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                maximum: bound - 1,
            },
        }),
    )
}

pub(super) fn lower_spell_cast_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    if schema_version >= 6 && crate::lowering::choose_option::top_library_cast::plan(ability)
        == Some(_np_rules_native::game::artifacts::instruction::TopLibraryCast::RevealAtHandCastManaValue)
    {
        use _np_rules_native::game::artifacts::instruction::TopLibraryCast;
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(TopLibraryCast::hand_cast_subscription()),
        }));
    }
    if let Some(condition) = condition_opt(ability)
        && condition.get("field").and_then(Value::as_str) == Some("source_threshold_cast_counter")
    {
        return lower_colored_cast_counter_threshold(schema_version, ability, condition).map(Some);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let clauses = conjuncts(condition_opt(ability));
    let intervening_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (c.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition"))
                .then_some(i)
        })
        .collect();
    if intervening_indices.len() > 1 {
        return Ok(None);
    }
    let has_unresolved_intervening =
        intervening_indices.is_empty() && ability.has_coverage(COVERAGE_INTERVENING);
    let intervening = if let Some(&idx) = intervening_indices.first() {
        if schema_version < 6
            || !ability.has_coverage(COVERAGE_INTERVENING)
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        {
            return Ok(None);
        }
        let Some(guard) = lower_fixed_public_intervening(schema_version, clauses[idx])
            .or_else(|| lower_turn_history_public_fact_intervening(schema_version, clauses[idx]))
            .or_else(|| lower_source_renowned_intervening(schema_version, clauses[idx]))
        else {
            return Ok(None);
        };
        Some(guard)
    } else {
        None
    };
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let other_object = json!({"field": "object_id", "op": "ne", "value": "$source.object_id"});
    let other_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (json_exact_eq(c, &other_card) || json_exact_eq(c, &other_object)).then_some(i)
        })
        .collect();
    if other_indices.len() > 1 {
        return Ok(None);
    }
    let mut from_zone: Option<Zone> = None;
    let mut exclude_from_zone: Option<Zone> = None;
    let mut qualified_spell_cast_number: Option<u32> = None;
    let mut qualified_query: Option<QualifiedSpellCastQuery> = None;
    let mut creature_target_controllers = false;
    let mut kicked = false;
    let mut matches_source_chosen_color = false;
    let mut creature_target_controlled_by_source = false;
    let mut zero_mana_spent = false;
    let mut no_colored_mana_spent = false;
    let mut paid_with_treasure_mana = false;
    let mut own_turn = false;
    let mut off_turn = false;
    let mut phases: Vec<EventTimePhase> = Vec::new();
    let mut matches_source_chosen_creature_type = false;
    let mut has_adventure = false;
    let mut min_mana_spent: Option<u32> = None;
    let mut qualified_spell_cast_number_ne: Option<u32> = None;
    let mut cast_mana_value_matches_source_counter: Option<String> = None;
    let mut cast_mana_value_exceeds_source_controller_experience = false;
    let mut opposing_noncreature_cast_below_source_power = false;
    let mut cast_paid_mana_exceeds_source_power = false;
    let mut source_attacking_at_controller_cast = false;
    let mut controller_cast_creature_spell_power_min: Option<u32> = None;
    let mut has_x_cost = false;
    let mut caster_x_cost_spell_number: Option<u32> = None;
    let mut first_x_cost_spell_this_turn = false;
    let mut owner: Option<SeatRelation> = None;
    let source_controller = Value::String("$source.controller".to_string());
    let context_colors_ref = Value::String("$context.colors".to_string());
    let context_subtypes_ref = Value::String("$context.subtypes".to_string());
    let source_controller_targets = json!(["$source.controller"]);
    let mut remaining: Vec<&Value> = Vec::new();
    for (i, clause) in clauses.iter().copied().enumerate() {
        if other_indices.contains(&i) || intervening_indices.contains(&i) {
            continue;
        }
        if clause.get("field").and_then(Value::as_str)
            == Some("increment_paid_mana_exceeds_source_size")
        {
            let expected = json!({
                "field": "increment_paid_mana_exceeds_source_size", "op": "truthy"
            });
            let counter = json!({
                "op": "place_counters", "card": "$source.zone_object",
                "counter": "+1/+1", "amount": 1, "source": "$source"
            });
            if schema_version < 6 || ability.active_zone != "battlefield"
                || !ability.has_coverage("increment")
                || !has_unresolved_intervening
                || ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
                || condition_opt(ability) != Some(&expected)
                || raw_limit.is_some()
                || !ability.handlers.is_empty()
                || !ability.modes.is_empty()
                || non_null_opt(&ability.target_schema).is_some()
                || ability.effects.as_slice() != [counter]
            {
                return Err(LoweringError::native("unsupported increment_paid_mana_exceeds_source_size shape"));
            }
            return build_subscription(
                SourceRoster::Battlefield, Timing::increment_cast(), false, None, None,
            ).map(Some);
        }
        if let Some(value) = is_atom(clause, "owner", "eq") {
            if schema_version < 6 || owner.is_some() || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            owner = Some(SeatRelation::ContextController);
            continue;
        }
        if let Some(value) = is_atom(clause, "owner", "ne") {
            if schema_version < 6 || owner.is_some() || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            owner = Some(SeatRelation::Opponent);
            continue;
        }
        if let Some(value) = is_atom(clause, "source_annotation.chosen_color", "in") {
            if schema_version < 6
                || matches_source_chosen_color
                || !json_exact_eq(value, &context_colors_ref)
            {
                return Ok(None);
            }
            matches_source_chosen_color = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "creature_target_controllers", "contains_any") {
            if schema_version < 6
                || creature_target_controlled_by_source
                || !json_exact_eq(value, &source_controller_targets)
            {
                return Ok(None);
            }
            creature_target_controlled_by_source = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "mana_spent_total", "eq") {
            if schema_version < 6
                || zero_mana_spent
                || exact_nonneg_i32_value(value) != Some(0)
            {
                return Ok(None);
            }
            zero_mana_spent = true;
            continue;
        }
        if is_truthy_atom(clause, "no_colored_mana_spent", true) {
            if schema_version < 6 || no_colored_mana_spent {
                return Ok(None);
            }
            no_colored_mana_spent = true;
            continue;
        }
        if is_truthy_atom(clause, "cast_paid_with_treasure_mana", true) {
            if schema_version < 6 || paid_with_treasure_mana {
                return Ok(None);
            }
            paid_with_treasure_mana = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "source_annotation.chosen_creature_type", "in") {
            if schema_version < 6
                || matches_source_chosen_creature_type
                || !json_exact_eq(value, &context_subtypes_ref)
            {
                return Ok(None);
            }
            matches_source_chosen_creature_type = true;
            continue;
        }
        if is_truthy_atom(clause, "has_adventure", true) {
            if schema_version < 6 || has_adventure {
                return Ok(None);
            }
            has_adventure = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "mana_spent_total", "gte") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if schema_version < 6 || min_mana_spent.is_some() || n < 1 {
                return Ok(None);
            }
            min_mana_spent = Some(n);
            continue;
        }
        if let Some(value) = is_atom(clause, "active_player", "eq") {
            if schema_version < 6 || own_turn || off_turn || !json_exact_eq(value, &source_controller)
            {
                return Ok(None);
            }
            own_turn = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "active_player", "ne") {
            if schema_version < 6 || own_turn || off_turn || !json_exact_eq(value, &source_controller)
            {
                return Ok(None);
            }
            off_turn = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "phase", "eq") {
            let Some(phase) = value.as_str().and_then(parse_event_time_phase) else {
                return Ok(None);
            };
            if schema_version < 6 || !phases.is_empty() {
                return Ok(None);
            }
            phases.push(phase);
            continue;
        }
        if let Some(value) = is_atom(clause, "phase", "in") {
            let Some(arr) = value.as_array() else {
                return Ok(None);
            };
            if schema_version < 6 || !phases.is_empty() || arr.is_empty() {
                return Ok(None);
            }
            for item in arr {
                let Some(phase) = item.as_str().and_then(parse_event_time_phase) else {
                    return Ok(None);
                };
                if phases.contains(&phase) {
                    return Ok(None);
                }
                phases.push(phase);
            }
            continue;
        }
        if let Some(value) = is_atom(clause, "from", "eq").or_else(|| is_atom(clause, "origin", "eq"))
        {
            let Some(zone) = value.as_str().and_then(|s| parse_zone(s).ok()) else {
                return Ok(None);
            };
            if from_zone.is_some() {
                return Ok(None);
            }
            from_zone = Some(zone);
            continue;
        }
        if let Some(value) = is_atom(clause, "from", "ne").or_else(|| is_atom(clause, "origin", "ne"))
        {
            let Some(zone) = value.as_str().and_then(|s| parse_zone(s).ok()) else {
                return Ok(None);
            };
            if exclude_from_zone.is_some() {
                return Ok(None);
            }
            exclude_from_zone = Some(zone);
            continue;
        }
        if is_truthy_atom(clause, "kicked", true) {
            if kicked {
                return Ok(None);
            }
            kicked = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "creature_target_controllers", "count_gte") {
            if creature_target_controllers || exact_nonneg_i32_value(value) != Some(1) {
                return Ok(None);
            }
            creature_target_controllers = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "qualified_spell_cast_number", "eq") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if qualified_spell_cast_number.is_some() || qualified_query.is_some() || n < 1 {
                return Ok(None);
            }
            qualified_spell_cast_number = Some(n);
            continue;
        }
        if let Some(parsed) = parse_qualified_spell_cast_query(clause) {
            if (parsed.minimum_colors.is_some() && schema_version < 6)
                || qualified_spell_cast_number.is_some()
                || qualified_spell_cast_number_ne.is_some()
                || qualified_query.is_some()
            {
                return Ok(None);
            }
            qualified_spell_cast_number = Some(parsed.count);
            qualified_query = Some(parsed);
            continue;
        }
        if let Some(map) = clause.as_object()
            && map.len() == 1
            && let Some(inner) = map.get("not")
            && let Some(parsed) = parse_qualified_spell_cast_query(inner)
        {
            if schema_version < 6
                || qualified_spell_cast_number.is_some()
                || qualified_spell_cast_number_ne.is_some()
                || qualified_query.is_some()
            {
                return Ok(None);
            }
            qualified_spell_cast_number_ne = Some(parsed.count);
            qualified_query = Some(parsed);
            continue;
        }
        if clause.get("field").and_then(Value::as_str)
            == Some("cast_mana_value_matches_source_counter")
        {
            let Some(map) = clause.as_object() else {
                return Ok(None);
            };
            if schema_version < 6
                || cast_mana_value_matches_source_counter.is_some()
                || !has_exact_keys(
                    map,
                    &["counter", "field", "op", "schema_version", "value"],
                )
                || exact_i32_value(map.get("schema_version").unwrap()) != Some(1)
                || map.get("op").and_then(Value::as_str) != Some("truthy")
                || map.get("value").and_then(Value::as_bool) != Some(true)
            {
                return Ok(None);
            }
            let Some(counter) = map
                .get("counter")
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty())
            else {
                return Ok(None);
            };
            cast_mana_value_matches_source_counter = Some(counter.to_string());
            continue;
        }
        if is_truthy_atom(
            clause,
            "cast_mana_value_exceeds_source_controller_experience",
            true,
        ) {
            if schema_version < 6 || cast_mana_value_exceeds_source_controller_experience {
                return Ok(None);
            }
            cast_mana_value_exceeds_source_controller_experience = true;
            continue;
        }
        if is_truthy_atom(clause, "opposing_noncreature_cast_below_source_power", true) {
            if schema_version < 6 || opposing_noncreature_cast_below_source_power {
                return Ok(None);
            }
            opposing_noncreature_cast_below_source_power = true;
            continue;
        }
        if is_truthy_atom(clause, "cast_paid_mana_exceeds_source_power", true) {
            if schema_version < 6 || cast_paid_mana_exceeds_source_power {
                return Ok(None);
            }
            cast_paid_mana_exceeds_source_power = true;
            continue;
        }
        if is_truthy_atom(clause, "source_attacking_at_controller_cast", true) {
            if schema_version < 6 || source_attacking_at_controller_cast {
                return Ok(None);
            }
            source_attacking_at_controller_cast = true;
            continue;
        }
        if is_truthy_atom(clause, "controller_cast_creature_with_power_five", true) {
            if schema_version < 6
                || controller_cast_creature_spell_power_min.is_some()
                || clauses.len() != 1
                || !ability.has_capability("trigger.event.controller_creature_spell_growth")
            {
                return Ok(None);
            }
            controller_cast_creature_spell_power_min = Some(5);
            continue;
        }
        if let Some(value) = is_atom(clause, "controller_cast_creature_spell_power", "gte") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if schema_version < 6 || controller_cast_creature_spell_power_min.is_some() {
                return Ok(None);
            }
            controller_cast_creature_spell_power_min = Some(n);
            continue;
        }
        if is_truthy_atom(clause, "has_x_cost", true) {
            if schema_version < 6 || has_x_cost {
                return Ok(None);
            }
            has_x_cost = true;
            continue;
        }
        if let Some(value) = is_atom(clause, "caster_x_cost_spell_number", "eq") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if schema_version < 6 || caster_x_cost_spell_number.is_some() || n < 1 {
                return Ok(None);
            }
            caster_x_cost_spell_number = Some(n);
            continue;
        }
        if let Some(value) = is_atom(clause, "first_x_cost_spell_this_turn", "eq") {
            if schema_version < 6
                || value.as_bool() != Some(true)
                || first_x_cost_spell_this_turn
                || has_x_cost
                || caster_x_cost_spell_number.is_some()
            {
                return Ok(None);
            }
            first_x_cost_spell_this_turn = true;
            has_x_cost = true;
            caster_x_cost_spell_number = Some(1);
            continue;
        }
        remaining.push(clause);
    }
    if has_unresolved_intervening
        && (ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
            || !(zero_mana_spent
                || paid_with_treasure_mana
                || min_mana_spent.is_some()
                || cast_paid_mana_exceeds_source_power))
    {
        return Ok(None);
    }
    let Some(mut predicate) = lower_spell_cast_clauses(&remaining, schema_version) else {
        return Ok(None);
    };
    // Leave ordinary v4-v6 spell.cast (no limit, no card != $source.ref, no intervening,
    // no from_zone/exclude_from_zone/kicked/qualified_spell_cast_number/creature_target_controllers
    // or v6 cast-time filters) to TriggerEvent::SpellCast, and leave pure own_turn/off_turn
    // without spell characteristic predicates to TriggerEvent::SpellCastObserved.
    let predicate_has_spell_filters = predicate
        != ObjectPredicate {
            zones: vec![Zone::Stack],
            controller: predicate.controller,
            ..ObjectPredicate::default()
        };
    let has_extra_filters = matches_source_chosen_color
        || matches_source_chosen_creature_type
        || creature_target_controlled_by_source
        || zero_mana_spent
        || no_colored_mana_spent
        || paid_with_treasure_mana
        || has_adventure
        || min_mana_spent.is_some()
        || qualified_spell_cast_number_ne.is_some()
        || cast_mana_value_matches_source_counter.is_some()
        || cast_mana_value_exceeds_source_controller_experience
        || opposing_noncreature_cast_below_source_power
        || cast_paid_mana_exceeds_source_power
        || source_attacking_at_controller_cast
        || controller_cast_creature_spell_power_min.is_some()
        || has_x_cost
        || caster_x_cost_spell_number.is_some()
        || !phases.is_empty()
        || owner.is_some();
    let has_turn_with_predicate = (own_turn || off_turn) && predicate_has_spell_filters;
    if raw_limit.is_none()
        && other_indices.is_empty()
        && intervening.is_none()
        && from_zone.is_none()
        && exclude_from_zone.is_none()
        && !kicked
        && qualified_spell_cast_number.is_none()
        && !creature_target_controllers
        && !has_extra_filters
        && !has_turn_with_predicate
    {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    let subject = if other_indices.is_empty() {
        SubjectRelation::Any
    } else {
        SubjectRelation::Other
    };
    if first_x_cost_spell_this_turn {
        use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
        match predicate.controller {
            ControllerRelation::Any => predicate.controller = ControllerRelation::ContextController,
            ControllerRelation::ContextController => {}
            _ => return Ok(None),
        }
    }
    if let Some(owner_rel) = owner {
        if predicate.owner.is_some() {
            return Ok(None);
        }
        predicate.owner = Some(owner_rel);
    }
    if let Some(min_colors) = qualified_query.as_ref().and_then(|q| q.minimum_colors) {
        if predicate.minimum_color_count.is_some() {
            return Ok(None);
        }
        predicate.minimum_color_count = Some(min_colors);
    }
    if predicate.validate().is_err() {
        return Ok(None);
    }
    let has_non_ordinal_extra_filters = matches_source_chosen_color
        || matches_source_chosen_creature_type
        || creature_target_controlled_by_source
        || zero_mana_spent
        || no_colored_mana_spent
        || paid_with_treasure_mana
        || has_adventure
        || min_mana_spent.is_some()
        || cast_mana_value_matches_source_counter.is_some()
        || cast_mana_value_exceeds_source_controller_experience
        || opposing_noncreature_cast_below_source_power
        || cast_paid_mana_exceeds_source_power
        || source_attacking_at_controller_cast
        || controller_cast_creature_spell_power_min.is_some()
        || has_x_cost
        || caster_x_cost_spell_number.is_some()
        || !phases.is_empty()
        || owner.is_some();
    if let Some(query) = &qualified_query
        && !qualified_spell_cast_query_matches(
            query,
            &predicate,
            from_zone,
            exclude_from_zone,
            creature_target_controllers,
            kicked,
            subject,
            has_non_ordinal_extra_filters || own_turn || off_turn,
            qualified_spell_cast_number_ne.is_some(),
        )
    {
        return Ok(None);
    }
    if has_x_cost && !first_x_optional_copy(ability) && ability.effects.iter().any(|effect| {
        let is_event_copy = |node: &Value| {
            node.get("op").and_then(Value::as_str) == Some("copy_stack_item")
                && node.get("copy_source").and_then(Value::as_str)
                    == Some("$context.event_spell_copy_source")
        };
        is_event_copy(effect) || (effect.get("op").and_then(Value::as_str) == Some("offer_optional_effect")
            && effect.get("effects").and_then(Value::as_array)
                .is_some_and(|children| children.iter().any(is_event_copy)))
    }) {
        return Err(LoweringError::native("X spell copy requires an authenticated copied X declaration"));
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SpellCast {
            subject,
            predicate,
            from_zone,
            exclude_from_zone,
            qualified_spell_cast_number,
            creature_target_controllers,
            kicked,
            matches_source_chosen_color,
            creature_target_controlled_by_source,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent,
            no_colored_mana_spent,
            paid_with_treasure_mana,
            own_turn,
            off_turn,
            phases,
            matches_source_chosen_creature_type,
            has_adventure,
            min_mana_spent,
            qualified_spell_cast_number_ne,
            cast_mana_value_matches_source_counter,
            cast_mana_value_exceeds_source_controller_experience,
            opposing_noncreature_cast_below_source_power,
            cast_paid_mana_exceeds_source_power,
            source_attacking_at_controller_cast,
            controller_cast_creature_spell_power_min,
            has_x_cost,
            caster_x_cost_spell_number,
        },
        false,
        limit,
        intervening,
    )
    .map(Some)
}

fn first_x_optional_copy(ability: &AbilityIR) -> bool {
    ability.template_id() == Some("first-x-cost-spell-optional-copy-v1")
        && ["effect.choice.optional_fixed", "stack.copy.cast_event_spell",
            "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
            "target.revalidate_resolution"].into_iter().all(|cap| ability.has_capability(cap))
        && ability.event_condition.as_ref() == Some(&json!({
            "field":"first_x_cost_spell_this_turn","op":"eq","value":true
        }))
        && ability.effects == [json!({"op":"offer_optional_effect","player":"$controller","effects":[{
            "op":"copy_stack_item","stack":"$context.stack","copy_source":"$context.event_spell_copy_source"
        }]})]
}

pub(super) fn lower_spell_cast_or_copy_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast_or_copy" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let mut subject = SubjectRelation::Any;
    let mut saw_subject = false;
    let mut copies_only = false;
    let mut saw_copied = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if json_exact_eq(clause, &other_card) {
            if saw_subject {
                return Ok(None);
            }
            subject = SubjectRelation::Other;
            saw_subject = true;
        } else if is_truthy_atom(clause, "copied_from_stack", true) {
            if saw_copied {
                return Ok(None);
            }
            copies_only = true;
            saw_copied = true;
        } else {
            remaining.push(clause);
        }
    }
    let Some(predicate) = lower_spell_cast_clauses(&remaining, schema_version) else {
        return Ok(None);
    };
    if predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SpellCastOrCopy {
            subject,
            predicate,
            copies_only,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
    use _np_rules_native::game::artifacts::quantity::PublicCondition;

    fn base_ability(event: &str, active_zone: &str, condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            ability_id: "test:spell_cast".to_string(),
            active_zone: active_zone.to_string(),
            event: event.to_string(),
            event_condition: condition,
            effects: vec![json!({"op": "draw", "player": "controller", "count": 1})],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn colored_cast_counter_threshold_preserves_the_guard_and_rejects_wrong_operands() {
        let mut ability = base_ability("spell.cast", "battlefield", Some(json!({
            "field":"source_threshold_cast_counter","op":"truthy","value":true,
            "source_threshold_cast_counter":{"bound":3,"color":"R","schema_version":1},
        })));
        ability.effects = vec![json!({
            "amount":1,"card":"$source.zone_object","counter":"+1/+1",
            "op":"place_counters","source":"$source",
        })];
        ability.coverage = [
            super::super::COVERAGE_FRAGMENT, COVERAGE_INTERVENING,
            "source-pinned-colored-cast-counter-threshold-v1"
        ].map(str::to_owned).to_vec();
        ability.capability_dependencies = [
            "trigger.condition.source_cast_counter_below", "counter.producer.fixed_effect",
        ].map(str::to_owned).to_vec();
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            lower_spell_cast_subscription(6, &ability).unwrap()
        else { panic!("missing colored cast subscription") };
        assert!(matches!(sub.timing, Timing::SpellCast { predicate, .. }
            if predicate.colors_any == [_np_rules_native::game::artifacts::ManaColor::Red]));
        assert!(matches!(sub.intervening,
            Some(InterveningCondition::Public { condition: PublicCondition::QuantityAtMost { maximum: 2, .. } })));
        assert!(lower_spell_cast_subscription(5, &ability).is_err());
        let mut bad = ability.clone();
        bad.effects[0]["counter"] = json!("charge");
        assert!(lower_spell_cast_subscription(6, &bad).is_err());
        ability.event_condition.as_mut().unwrap()["source_threshold_cast_counter"]["bound"] = json!(0);
        assert!(lower_spell_cast_subscription(6, &ability).is_err());
    }

    #[test]
    fn controller_cast_creature_growth_requires_the_exact_power_five_atom() {
        use crate::lowering::input::{CardProgram, CardRecord};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = crate::lowering::context::LoweringContext::new(&record, &program, 6);
        let mut ability = base_ability("spell.cast", "battlefield", Some(json!({
            "field":"controller_cast_creature_with_power_five", "op":"truthy", "value":true
        })));
        ability.capability_dependencies.push("trigger.event.controller_creature_spell_growth".into());
        ability.effects = vec![
            json!({"op":"place_counters","card":"$source.zone_object","counter":"+1/+1","amount":1,"source":"$source"}),
            json!({"op":"untap","card":"$source.zone_object"}),
        ];
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            super::super::lower_trigger(&ctx, &ability).unwrap()
        else { panic!("expected the creature spell power trigger"); };
        assert!(matches!(sub.timing, Timing::SpellCast {
            controller_cast_creature_spell_power_min: Some(5), ..
        }));
        let mut bad = ability.clone();
        bad.event_condition.as_mut().unwrap()["value"] = json!(false);
        assert!(super::super::lower_trigger(&ctx, &bad).unwrap().is_none());
        ability.capability_dependencies.clear();
        assert!(super::super::lower_trigger(&ctx, &ability).unwrap().is_none());
    }

    #[test]
    fn expend_requires_one_exact_controller_mana_crossing() {
        let condition = json!({"all": [
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"mana_before","op":"lt","value":4},
            {"field":"mana_after","op":"gte","value":4},
        ]});
        let mut ability = base_ability("spell.mana_paid", "battlefield", Some(condition.clone()));
        ability.coverage.push(super::super::COVERAGE_FRAGMENT.into());
        ability.capability_dependencies.push("trigger.event.expend".into());
        let AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } =
            lower_expend_subscription(6, &ability).unwrap()
        else { panic!("expected expend subscription"); };
        assert_eq!(sub.timing, Timing::Expend { threshold: 4 });
        assert!(lower_expend_subscription(5, &ability).is_err());
        for (index, field, value) in [
            (0usize, "value", json!("$active_player")),
            (1, "op", json!("lte")),
            (2, "value", json!(8)),
            (2, "extra", json!(null)),
        ] {
            let mut bad = condition.clone();
            bad["all"][index][field] = value;
            ability.event_condition = Some(bad);
            assert!(lower_expend_subscription(6, &ability).is_err());
        }
        ability.event_condition = Some(condition);
        ability.trigger_limit = Some(json!({"amount": 1}));
        assert!(lower_expend_subscription(6, &ability).is_err());
    }

    #[test]
    fn first_x_optional_copy_requires_its_exact_authored_shape() {
        let mut ability = base_ability(
            "spell.cast", "battlefield",
            Some(json!({"field":"first_x_cost_spell_this_turn","op":"eq","value":true})),
        );
        assert!(lower_spell_cast_subscription(6, &ability).unwrap().is_some());
        let copy = json!({"op":"copy_stack_item","stack":"$context.stack",
                          "copy_source":"$context.event_spell_copy_source"});
        ability.effects = vec![copy.clone()];
        assert!(lower_spell_cast_subscription(6, &ability).is_err());
        ability.effects = vec![json!({
            "op":"offer_optional_effect","player":"$controller","effects":[copy]
        })];
        assert!(lower_spell_cast_subscription(6, &ability).is_err());
        ability.provenance = json!({"template_id":"first-x-cost-spell-optional-copy-v1"});
        ability.capability_dependencies.extend(["effect.choice.optional_fixed", "stack.copy.cast_event_spell",
            "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
            "target.revalidate_resolution"].into_iter().map(str::to_owned));
        assert!(lower_spell_cast_subscription(6, &ability).unwrap().is_some());
        ability.effects[0]["player"] = json!("$opponent");
        assert!(lower_spell_cast_subscription(6, &ability).is_err());
    }

    #[test]
    fn commander_cast_copy_fails_closed_with_missing_ast_error() {
        let mut ability = base_ability("spell.cast", "stack", None);
        ability.effects.clear();
        ability.handlers = vec![json!({
            "event": "spell.cast",
            "handler_id": "ability.trigger.commander-cast-copy.v1",
            "schema_version": 1,
        })];
        let err = lower_keyword_spell_cast_trigger(6, &ability).unwrap_err();
        assert!(err.to_string().contains("commander_cast_copy"));
        assert!(err.to_string().contains("commander_cast_count"));
    }

    #[test]
    fn increment_paid_mana_exceeds_source_size_requires_exact_intervening_counter() {
        let mut ability = base_ability(
            "spell.cast", "battlefield",
            Some(json!({"field":"increment_paid_mana_exceeds_source_size","op":"truthy"})),
        );
        let check = |ab: &AbilityIR| lower_spell_cast_subscription(6, ab);
        assert!(check(&ability).is_err());
        ability.coverage = vec!["increment".into(), COVERAGE_INTERVENING.into()];
        ability.effects = vec![json!({
            "op":"place_counters","card":"$source.zone_object","counter":"+1/+1",
            "amount":1,"source":"$source"
        })];
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            check(&ability).unwrap() else { panic!("expected Increment") };
        assert_eq!(sub.timing, Timing::increment_cast());
        assert!(matches!(sub.timing, Timing::SpellCast {
            increment_paid_mana_exceeds_source_size: true,
            predicate: ObjectPredicate { controller: ControllerRelation::ContextController, .. }, ..
        }));
        assert!(lower_spell_cast_subscription(5, &ability).is_err());
        let mut bad = ability.clone();
        bad.effects[0]["amount"] = json!(2);
        assert!(check(&bad).is_err());
        let mut bad = ability.clone();
        bad.event_condition.as_mut().unwrap()["value"] = json!(false);
        assert!(check(&bad).is_err());
        let mut bad = ability.clone();
        bad.active_zone = "graveyard".into();
        assert!(check(&bad).is_err());
        ability.coverage.pop();
        assert!(check(&ability).is_err());
    }

    #[test]
    fn spell_cast_owner_filter_lowers_with_v6_gate_and_rejects_invalid() {
        let nonowned = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                    {"field": "owner", "op": "ne", "value": "$source.controller"},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(5, &nonowned).unwrap().is_none());
        match lower_spell_cast_subscription(6, &nonowned).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast { predicate, .. } => {
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                    assert_eq!(predicate.owner, Some(SeatRelation::Opponent));
                    assert_eq!(predicate.types_none, vec![CardType::Creature]);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let owned = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &owned).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast { predicate, .. } => {
                    assert_eq!(predicate.controller, ControllerRelation::Any);
                    assert_eq!(predicate.owner, Some(SeatRelation::ContextController));
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let duplicate = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "ne", "value": "$source.controller"},
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(6, &duplicate).unwrap().is_none());

        let bad_target = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "owner", "op": "ne", "value": "$active_player"})),
        );
        assert!(lower_spell_cast_subscription(6, &bad_target).unwrap().is_none());
    }

    #[test]
    fn spell_cast_qualified_number_v2_minimum_colors_lowers_and_validates() {
        let multicolored = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "qualified_spell_cast_number",
                "minimum_colors": 2,
                "op": "eq",
                "query": {
                    "event": "spell_cast",
                    "excluded_types": [],
                    "reduction": "count",
                    "relation": "controller",
                    "schema_version": 1,
                    "types_all": [],
                    "types_any": [],
                },
                "schema_version": 2,
                "value": 1,
            })),
        );
        assert!(lower_spell_cast_subscription(5, &multicolored).unwrap().is_none());
        match lower_spell_cast_subscription(6, &multicolored).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    qualified_spell_cast_number,
                    predicate,
                    ..
                } => {
                    assert_eq!(qualified_spell_cast_number, Some(1));
                    assert_eq!(predicate.controller, ControllerRelation::Any);
                    assert_eq!(predicate.minimum_color_count, Some(2));
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        for bad_min in [0, 6] {
            let bad = base_ability(
                "spell.cast",
                "battlefield",
                Some(json!({
                    "field": "qualified_spell_cast_number",
                    "minimum_colors": bad_min,
                    "op": "eq",
                    "query": {
                        "event": "spell_cast",
                        "excluded_types": [],
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 1,
                        "types_all": [],
                        "types_any": [],
                    },
                    "schema_version": 2,
                    "value": 1,
                })),
            );
            assert!(lower_spell_cast_subscription(6, &bad).unwrap().is_none());
        }

        let missing_query = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "qualified_spell_cast_number",
                "minimum_colors": 2,
                "op": "eq",
                "schema_version": 2,
                "value": 1,
            })),
        );
        assert!(lower_spell_cast_subscription(6, &missing_query).unwrap().is_none());
    }

    #[test]
    fn spell_cast_object_id_ne_lowers_to_subject_other() {
        let ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "object_id", "op": "ne", "value": "$source.object_id"},
                    {"field": "subtypes", "op": "contains_any", "value": ["vampire"]},
                ]
            })),
        );
        let lowered = lower_spell_cast_subscription(6, &ability).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    subject,
                    predicate,
                    ..
                } => {
                    assert_eq!(subject, SubjectRelation::Other);
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                    assert_eq!(predicate.subtypes_any, vec!["vampire".to_string()]);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn spell_cast_origin_ne_lowers_to_exclude_from_zone() {
        let ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "origin", "op": "ne", "value": "hand"},
                ]
            })),
        );
        let lowered = lower_spell_cast_subscription(6, &ability).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    exclude_from_zone, ..
                } => {
                    assert_eq!(exclude_from_zone, Some(Zone::Hand));
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn spell_cast_qualified_number_and_intervening_lower() {
        let mut ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "controller", "op": "ne", "value": "$source.controller"},
                        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                        {
                            "field": "qualified_spell_cast_number",
                            "op": "eq",
                            "schema_version": 1,
                            "value": 1,
                            "query": {
                                "event": "spell_cast",
                                "excluded_types": ["creature"],
                                "reduction": "count",
                                "relation": "controller",
                                "schema_version": 1,
                                "types_all": [],
                                "types_any": [],
                            },
                        },
                    ]},
                ]
            })),
        );
        let lowered = lower_spell_cast_subscription(6, &ability).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    qualified_spell_cast_number,
                    predicate,
                    ..
                } => {
                    assert_eq!(qualified_spell_cast_number, Some(1));
                    assert_eq!(predicate.controller, ControllerRelation::Opponent);
                    assert_eq!(predicate.types_none, vec![CardType::Creature]);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        ability.event_condition = Some(json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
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
            ]
        }));
        ability.coverage = vec![
            COVERAGE_INTERVENING.to_string(),
            COVERAGE_PUBLIC_STATE_INTERVENING.to_string(),
        ];
        let lowered = lower_spell_cast_subscription(6, &ability).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert!(sub.intervening.is_some());
                assert!(matches!(sub.timing, Timing::SpellCast { .. }));
            }
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn spell_cast_matches_source_chosen_color_lowers_and_v6_gates() {
        let solo = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "source_annotation.chosen_color", "op": "in", "value": "$context.colors"})),
        );
        assert!(lower_spell_cast_subscription(5, &solo).unwrap().is_none());
        let lowered = lower_spell_cast_subscription(6, &solo).unwrap().unwrap();
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    matches_source_chosen_color,
                    predicate,
                    ..
                } => {
                    assert!(matches_source_chosen_color);
                    assert_eq!(predicate.controller, ControllerRelation::Any);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let owned = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_annotation.chosen_color", "op": "in", "value": "$context.colors"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &owned).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    matches_source_chosen_color,
                    predicate,
                    ..
                } => {
                    assert!(matches_source_chosen_color);
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }
    }

    #[test]
    fn spell_cast_creature_target_controlled_by_source_lowers_and_rejects_malformed() {
        let ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "creature_target_controllers", "op": "contains_any", "value": ["$source.controller"]},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(5, &ability).unwrap().is_none());
        match lower_spell_cast_subscription(6, &ability).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    creature_target_controlled_by_source,
                    creature_target_controllers,
                    predicate,
                    ..
                } => {
                    assert!(creature_target_controlled_by_source);
                    assert!(!creature_target_controllers);
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let bad = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "creature_target_controllers", "op": "contains_any", "value": ["$opponent"]})),
        );
        assert!(lower_spell_cast_subscription(6, &bad).unwrap().is_none());
    }

    #[test]
    fn spell_cast_zero_mana_spent_lowers_with_intervening_flag() {
        let mut solo = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "mana_spent_total", "op": "eq", "value": 0})),
        );
        solo.coverage = vec![COVERAGE_INTERVENING.to_string()];
        assert!(lower_spell_cast_subscription(5, &solo).unwrap().is_none());
        match lower_spell_cast_subscription(6, &solo).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert!(sub.intervening.is_none());
                assert!(matches!(
                    sub.timing,
                    Timing::SpellCast {
                        zero_mana_spent: true,
                        ..
                    }
                ));
            }
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut opp = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "mana_spent_total", "op": "eq", "value": 0},
                ]
            })),
        );
        opp.coverage = vec![COVERAGE_INTERVENING.to_string()];
        match lower_spell_cast_subscription(6, &opp).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    zero_mana_spent,
                    predicate,
                    ..
                } => {
                    assert!(zero_mana_spent);
                    assert_eq!(predicate.controller, ControllerRelation::Opponent);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let nonzero = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "mana_spent_total", "op": "eq", "value": 1})),
        );
        assert!(lower_spell_cast_subscription(6, &nonzero).unwrap().is_none());

        solo.coverage.push(COVERAGE_PUBLIC_STATE_INTERVENING.to_string());
        assert!(lower_spell_cast_subscription(6, &solo).unwrap().is_none());
    }

    #[test]
    fn spell_cast_no_colored_mana_spent_lowers_and_rejects_false() {
        let ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "no_colored_mana_spent", "op": "eq", "value": true})),
        );
        assert!(lower_spell_cast_subscription(5, &ability).unwrap().is_none());
        match lower_spell_cast_subscription(6, &ability).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    no_colored_mana_spent: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        let bad = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "no_colored_mana_spent", "op": "eq", "value": false})),
        );
        assert!(lower_spell_cast_subscription(6, &bad).unwrap().is_none());
    }

    #[test]
    fn spell_cast_paid_with_treasure_mana_lowers_with_intervening_flag() {
        let mut ability = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "cast_paid_with_treasure_mana", "op": "truthy", "value": true},
                ]
            })),
        );
        ability.coverage = vec![COVERAGE_INTERVENING.to_string()];
        assert!(lower_spell_cast_subscription(5, &ability).unwrap().is_none());
        match lower_spell_cast_subscription(6, &ability).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    paid_with_treasure_mana,
                    predicate,
                    ..
                } => {
                    assert!(paid_with_treasure_mana);
                    assert_eq!(predicate.controller, ControllerRelation::ContextController);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let dup = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "cast_paid_with_treasure_mana", "op": "truthy", "value": true},
                    {"field": "cast_paid_with_treasure_mana", "op": "truthy", "value": true},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(6, &dup).unwrap().is_none());
    }

    #[test]
    fn spell_cast_turn_phase_chosen_type_adventure_and_min_spent_lower() {
        // Pure off-turn without spell predicate stays delegated to SpellCastObserved.
        let dream_spoilers = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "active_player", "op": "ne", "value": "$source.controller"},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(6, &dream_spoilers).unwrap().is_none());

        // Turn + spell color predicate (Eyes of the Wisent shape).
        let eyes = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "colors", "op": "contains_any", "value": ["U"]},
                    {"field": "active_player", "op": "eq", "value": "$source.controller"},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(5, &eyes).unwrap().is_none());
        match lower_spell_cast_subscription(6, &eyes).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    own_turn,
                    off_turn,
                    predicate,
                    ..
                } => {
                    assert!(own_turn);
                    assert!(!off_turn);
                    assert_eq!(predicate.controller, ControllerRelation::Opponent);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        // Phase eq and phase in (Zuko / Dovin's Acuity shapes).
        let combat_cast = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "phase", "op": "eq", "value": "combat"},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &combat_cast).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast { phases, .. } => {
                    assert_eq!(phases, vec![EventTimePhase::Combat]);
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        let main_instant = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant"]},
                    {"field": "active_player", "op": "eq", "value": "$source.controller"},
                    {"field": "phase", "op": "in", "value": ["precombat_main", "postcombat_main"]},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &main_instant).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::SpellCast {
                    own_turn, phases, ..
                } => {
                    assert!(own_turn);
                    assert_eq!(
                        phases,
                        vec![EventTimePhase::PrecombatMain, EventTimePhase::PostcombatMain]
                    );
                }
                other => panic!("unexpected timing: {other:?}"),
            },
            other => panic!("unexpected kind: {other:?}"),
        }

        // Duplicate or unknown phase rejected.
        let dup_phase = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "phase", "op": "in", "value": ["combat", "combat"]})),
        );
        assert!(lower_spell_cast_subscription(6, &dup_phase).unwrap().is_none());

        // Chosen creature type + Adventure + min_mana_spent.
        let chosen_type = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_annotation.chosen_creature_type", "op": "in", "value": "$context.subtypes"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(5, &chosen_type).unwrap().is_none());
        match lower_spell_cast_subscription(6, &chosen_type).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    matches_source_chosen_creature_type: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        let adv = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "has_adventure", "op": "truthy", "value": true},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &adv).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    has_adventure: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        let mut spent4 = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                    {"field": "mana_spent_total", "op": "gte", "value": 4},
                ]
            })),
        );
        spent4.coverage = vec![COVERAGE_INTERVENING.to_string()];
        match lower_spell_cast_subscription(6, &spent4).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    min_mana_spent: Some(4),
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        let spent0 = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "mana_spent_total", "op": "gte", "value": 0})),
        );
        assert!(lower_spell_cast_subscription(6, &spent0).unwrap().is_none());
    }

    #[test]
    fn spell_cast_w8_envelope_lowers_all_11_shapes_and_fails_closed() {
        // 1. Chalice of the Void
        let chalice = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "counter": "charge",
                "field": "cast_mana_value_matches_source_counter",
                "op": "truthy",
                "schema_version": 1,
                "value": true,
            })),
        );
        assert!(lower_spell_cast_subscription(5, &chalice).unwrap().is_none());
        match lower_spell_cast_subscription(6, &chalice).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    cast_mana_value_matches_source_counter: Some(ref c),
                    ..
                } if c == "charge"
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 2. Mizzix of the Izmagnus
        let mizzix = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                    {"field": "cast_mana_value_exceeds_source_controller_experience", "op": "truthy", "value": true},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(5, &mizzix).unwrap().is_none());
        match lower_spell_cast_subscription(6, &mizzix).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    cast_mana_value_exceeds_source_controller_experience: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 3. Pollywog Prodigy
        let pollywog = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "opposing_noncreature_cast_below_source_power",
                "op": "truthy",
                "value": true,
            })),
        );
        match lower_spell_cast_subscription(6, &pollywog).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    opposing_noncreature_cast_below_source_power: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 4. Liberator, Urza's Battlethopter (carries intervening_condition coverage)
        let mut liberator = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "cast_paid_mana_exceeds_source_power",
                "op": "truthy",
                "value": true,
            })),
        );
        liberator.coverage = vec![COVERAGE_INTERVENING.to_string()];
        match lower_spell_cast_subscription(6, &liberator).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    cast_paid_mana_exceeds_source_power: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 5. Fire Lord Azula
        let azula = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "source_attacking_at_controller_cast",
                "op": "eq",
                "value": true,
            })),
        );
        match lower_spell_cast_subscription(6, &azula).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    source_attacking_at_controller_cast: true,
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 6. Monstrous Vortex
        let vortex = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "controller_cast_creature_spell_power",
                "op": "gte",
                "value": 5,
            })),
        );
        match lower_spell_cast_subscription(6, &vortex).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    controller_cast_creature_spell_power_min: Some(5),
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 7. Ichneumon Druid (negated qualified_spell_cast_number with single-type alias)
        let druid = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "controller", "op": "ne", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["instant"]},
                    ]},
                    {"not": {
                        "field": "qualified_spell_cast_number",
                        "op": "eq",
                        "query": {
                            "event": "spell_cast",
                            "excluded_types": [],
                            "reduction": "count",
                            "relation": "controller",
                            "schema_version": 1,
                            "types_all": ["instant"],
                            "types_any": [],
                        },
                        "schema_version": 1,
                        "value": 1,
                    }},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &druid).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    qualified_spell_cast_number_ne: Some(1),
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 8. Scab-Clan Berserker (SourceRenowned intervening on spell.cast)
        let mut berserker = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "controller", "op": "ne", "value": "$source.controller"},
                        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                    ]},
                    {
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "fact": "source_renowned",
                            "fact_parameter": null,
                            "kind": "public_fact_at_least",
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4,
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                    },
                ]
            })),
        );
        berserker.coverage = vec![
            COVERAGE_INTERVENING.to_string(),
            COVERAGE_PUBLIC_STATE_INTERVENING.to_string(),
        ];
        match lower_spell_cast_subscription(6, &berserker).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert_eq!(
                sub.intervening,
                Some(InterveningCondition::Public {
                    condition: PublicCondition::SourceRenowned,
                }),
            ),
            other => panic!("unexpected kind: {other:?}"),
        }

        // 9-11. has_x_cost (Matterbending Mage / Zaxara) + caster_x_cost_spell_number (Nev)
        let nev = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "has_x_cost", "op": "truthy", "value": true},
                    {"field": "caster_x_cost_spell_number", "op": "eq", "value": 1},
                ]
            })),
        );
        match lower_spell_cast_subscription(6, &nev).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    has_x_cost: true,
                    caster_x_cost_spell_number: Some(1),
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }

        // Negative fail-closed checks
        let x_num_without_x = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_x_cost_spell_number", "op": "eq", "value": 1})),
        );
        assert!(lower_spell_cast_subscription(6, &x_num_without_x).is_err());

        let zero_x_num = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "has_x_cost", "op": "truthy", "value": true},
                    {"field": "caster_x_cost_spell_number", "op": "eq", "value": 0},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(6, &zero_x_num).unwrap().is_none());

        let bad_counter = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "counter": "",
                "field": "cast_mana_value_matches_source_counter",
                "op": "truthy",
                "schema_version": 1,
                "value": true,
            })),
        );
        assert!(lower_spell_cast_subscription(6, &bad_counter).unwrap().is_none());

        // first_x_cost_spell_this_turn (Owlin Spiralmancer)
        let owlin = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "first_x_cost_spell_this_turn", "op": "eq", "value": true})),
        );
        match lower_spell_cast_subscription(6, &owlin).unwrap().unwrap() {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert!(matches!(
                sub.timing,
                Timing::SpellCast {
                    has_x_cost: true,
                    caster_x_cost_spell_number: Some(1),
                    predicate: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        ..
                    },
                    ..
                }
            )),
            other => panic!("unexpected kind: {other:?}"),
        }
        assert!(lower_spell_cast_subscription(5, &owlin).unwrap().is_none());
        let owlin_false = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "first_x_cost_spell_this_turn", "op": "eq", "value": false})),
        );
        assert!(lower_spell_cast_subscription(6, &owlin_false).unwrap().is_none());
        let owlin_opp = base_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "first_x_cost_spell_this_turn", "op": "eq", "value": true},
                ]
            })),
        );
        assert!(lower_spell_cast_subscription(6, &owlin_opp).unwrap().is_none());
    }

    #[test]
    fn command_cast_binds_another_controller_spell_and_rechecks_source_zone() {
        let mut ab = base_ability("spell.cast", "command", Some(json!({
          "all": [
            {
              "all": [
                {
                  "field": "controller",
                  "op": "eq",
                  "value": "$source.controller"
                },
                {
                  "field": "object_id",
                  "op": "ne",
                  "value": "$source.object_id"
                },
                {
                  "field": "subtypes",
                  "op": "contains_any",
                  "value": [
                    "vampire"
                  ]
                }
              ]
            },
            {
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
                  "types_all": [],
                  "types_any": [],
                  "zones": [
                    "command"
                  ]
                },
                "quantity": null,
                "schema_version": 2
              },
              "field": "fixed_public_state_condition",
              "op": "truthy",
              "value": true
            }
          ]
        })));
        ab.effects = vec![json!({"op":"create_token","controller":"$controller","quantity":1})];
        ab.coverage = vec!["current_ability_fragment_required".into(), COVERAGE_INTERVENING.into(),
            COVERAGE_PUBLIC_STATE_INTERVENING.into(), "command-or-battlefield-intervening-trigger".into()];
        ab.capability_dependencies = vec!["trigger.event.eminence_source_present".into()];
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(mut sub) }) =
            lower_command_cast(6, &ab).unwrap() else { panic!("expected command observer") };
        assert_eq!(sub.source, SourceRoster::Command);
        assert_eq!(sub.intervening, Some(InterveningCondition::SourceInZone { zone: Zone::Command }));
        assert!(matches!(&sub.timing, Timing::SpellCast {
            subject: SubjectRelation::Other, predicate, increment_paid_mana_exceeds_source_size: false, ..
        } if predicate.subtypes_any == ["vampire"]));
        sub.source = SourceRoster::Battlefield;
        assert!(sub.validate().is_err());
        assert!(lower_command_cast(5, &ab).unwrap().is_none());
        let mut bad = ab.clone();
        bad.capability_dependencies.push("object.emblem.compiled_abilities".into());
        assert!(lower_command_cast(6, &bad).unwrap().is_none());
        ab.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["zones"] = json!(["battlefield"]);
        assert!(lower_command_cast(6, &ab).unwrap().is_none());
    }
}
