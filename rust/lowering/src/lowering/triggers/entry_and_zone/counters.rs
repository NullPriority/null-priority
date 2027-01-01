use serde::{Deserialize, Serialize};
#[cfg(test)]
use serde_json::Map;
use serde_json::Value;

#[cfg(test)]
use crate::lowering::context::{LoweringResult, err, exact_bool, exact_str, exact_u64};
#[cfg(test)]
use crate::lowering::instructions::control_stack_turns::counterspell::{
    CONTEXT_CARD_BINDING, CONTEXT_CARD_ZCC_BINDING, check_map_exact_keys, require_schema_v6,
};
use crate::lowering::triggers::common::{
    conjuncts, exact_i32_value, is_atom, parse_normalized_counter_name,
};

/// The legacy entry envelope omits its source relation. Recover that relation
/// only from the captured self-entry clause and its closed counter effect.
pub(in crate::lowering) fn lower_self_entry_counter_adjustment(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    ability: &crate::lowering::input::AbilityIR,
) -> crate::lowering::context::LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    use crate::lowering::context::LoweringError;
    use crate::lowering::triggers::common::{battlefield_predicate, build_subscription, eligible_shell};
    use _np_rules_native::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use serde_json::json;

    if !ability.has_coverage("etb-each-kind-counter-adjust") {
        return Ok(None);
    }
    let oracle = ctx.face
        .map(|face| face.oracle_text.as_str())
        .filter(|oracle| !oracle.is_empty())
        .unwrap_or(ctx.record.oracle_text.as_str());
    let clause = ability.source_line().and_then(|line| line.checked_sub(1))
        .and_then(|line| oracle.lines().nth(line as usize));
    if ctx.schema_version != 6 || ability.event != "permanent.enter"
        || ability.template_id() != Some("etb-each-kind-counter-adjust-v1")
        || clause != Some("When this creature enters, for each kind of counter on target permanent, put another counter of that kind on it or remove one from it.")
        || !eligible_shell(ability, &["battlefield"], true, true, false, false, false, true)
        || ability.event_condition.as_ref().is_some_and(|condition| !condition.is_null())
        || !ability.modes.is_empty()
        || ability.target_schema.as_ref() != Some(&json!({
            "categories":["permanent"],"count":1,"zones":["battlefield"]
        }))
        || ability.effects.as_slice() != [json!({
            "op":"adjust_each_counter_kind_on_target","schema_version":1,
            "source":"$source","target":"$target.0"
        })]
        || !["counter.producer.target_each_kind_increment", "counter.removal.fixed_effect",
            "counter.placement.quantity_replacement", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(LoweringError::native("each-kind counter adjustment requires its printed self-entry clause"));
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
            predicate: battlefield_predicate(), token: None, mana_value_at_most: None, equipped: None },
        false, None, None,
    ).map(Some)
}

#[cfg(test)]
#[test]
fn counter_adjustment_binds_the_printed_self_entry_instead_of_any_arrival() {
    use crate::lowering::context::LoweringContext;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
    use _np_rules_native::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use serde_json::json;

    let mut record = CardRecord {
        oracle_text: "When this creature enters, for each kind of counter on target permanent, put another counter of that kind on it or remove one from it.".into(),
        ..Default::default()
    };
    let program = CardProgram::default();
    let mut ability = AbilityIR {
        event: "permanent.enter".into(), active_zone: "battlefield".into(),
        target_schema: Some(json!({"categories":["permanent"],"count":1,"zones":["battlefield"]})),
        provenance: json!({"template_id":"etb-each-kind-counter-adjust-v1","source_span":{"line":1}}),
        coverage: ["current_ability_fragment_required", "etb-each-kind-counter-adjust"]
            .into_iter().map(String::from).collect(),
        capability_dependencies: [
            "counter.producer.target_each_kind_increment", "counter.removal.fixed_effect",
            "counter.placement.quantity_replacement", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "target.revalidate_resolution",
        ].into_iter().map(String::from).collect(),
        effects: vec![json!({"op":"adjust_each_counter_kind_on_target","schema_version":1,
            "source":"$source","target":"$target.0"})],
        ..Default::default()
    };
    let lower = |record: &CardRecord, ability: &AbilityIR|
        crate::lowering::triggers::lower_trigger(&LoweringContext::new(record,&program,6),ability);
    assert!(matches!(lower(&record, &ability).unwrap(), Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    }) if sub.source == SourceRoster::Battlefield && matches!(sub.timing, Timing::Zone {
        transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
    })));
    ability.effects[0]["target"] = json!("$target.1");
    assert!(lower(&record, &ability).is_err());
    ability.effects[0]["target"] = json!("$target.0");
    record.oracle_text = record.oracle_text.replace("this creature", "another creature");
    assert!(lower(&record, &ability).is_err());
}

#[cfg(test)]
const RETURN_GY_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
];
#[cfg(test)]
const REANIMATE_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
    "controller",
    "entry_counter",
    "source",
    "tapped",
];

// ---------------------------------------------------------------------------
// 2. expected_zone_change_counter LKI bindings
// ---------------------------------------------------------------------------

/// Opcode carrying `expected_zone_change_counter` LKI verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ZoneChangeCounterOp {
    ReturnGraveyardCardToOwnerHand,
    Reanimate,
}

/// Strictly typed specification for context-card LKI zone-change-counter instructions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ZoneChangeCounterSpec {
    pub(crate) op: ZoneChangeCounterOp,
    pub(crate) inner_schema_version: u64,
    pub(crate) card_binding: String,
    pub(crate) expected_zcc_binding: String,
    pub(crate) controller: Option<String>,
    pub(crate) source: Option<String>,
    pub(crate) tapped: Option<bool>,
}

/// Validates and lowers `return_graveyard_card_to_owner_hand` or `reanimate` instructions
/// carrying `expected_zone_change_counter` (`schema_version >= 6`).
#[cfg(test)]
pub(crate) fn lower_expected_zone_change_counter_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<ZoneChangeCounterSpec> {
    require_schema_v6(schema_version, "expected_zone_change_counter instruction")?;
    let op_str = map
        .get("op")
        .ok_or_else(|| err("missing `op` on LKI instruction"))?;
    let op_str = exact_str(op_str, "lki.op")?;
    match op_str {
        "return_graveyard_card_to_owner_hand" => {
            check_map_exact_keys(map, RETURN_GY_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "lki.schema_version")?;
            if inner_sv != 2 {
                return Err(err(format!(
                    "{op_str} with expected_zone_change_counter requires inner schema_version == 2"
                )));
            }
            let card = exact_str(&map["card"], "lki.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "lki.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI return_graveyard_card_to_owner_hand requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: None,
                source: None,
                tapped: None,
            })
        }
        "reanimate" => {
            check_map_exact_keys(map, REANIMATE_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "reanimate.schema_version")?;
            if inner_sv != 2 {
                return Err(err(
                    "reanimate with expected_zone_change_counter requires inner schema_version == 2",
                ));
            }
            let card = exact_str(&map["card"], "reanimate.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "reanimate.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI reanimate requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            if !map["entry_counter"].is_null() {
                return Err(err(
                    "LKI reanimate currently admits only null entry_counter",
                ));
            }
            let controller = exact_str(&map["controller"], "reanimate.controller")?;
            let source = exact_str(&map["source"], "reanimate.source")?;
            let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::Reanimate,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: Some(controller.to_string()),
                source: Some(source.to_string()),
                tapped: Some(tapped),
            })
        }
        other => Err(err(format!(
            "unsupported expected_zone_change_counter op `{other}`"
        ))),
    }
}

/// Returns `Some(true)` for per-counter placement triggers (`counter.single_put`),
/// `Some(false)` for one-or-more batch placement triggers (`counter.put`,
/// `counter.placed`, `counter.added`), and `None` for any other event.
pub(crate) fn counter_put_is_per_counter(event: &str) -> Option<bool> {
    match event {
        "counter.single_put" => Some(true),
        "counter.put" | "counter.placed" | "counter.added" => Some(false),
        _ => None,
    }
}

/// Strictly typed threshold-crossing specification for `counter.committed_transition.v1`
/// triggers (`before < threshold && after >= threshold` on `$source.ref`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CounterThresholdTransition {
    pub(crate) counter: String,
    pub(crate) threshold: u32,
}

/// Parses a `counter.committed_transition.v1` condition requiring exact source identity,
/// normalized counter name, and matching `before < K && after >= K` bounds (`K >= 1`).
pub(crate) fn parse_counter_threshold_condition(
    condition: &Value,
) -> Option<CounterThresholdTransition> {
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return None;
    }
    let mut seen_card = false;
    let mut seen_identity = false;
    let mut counter: Option<String> = None;
    let mut before_lt: Option<u32> = None;
    let mut after_gte: Option<u32> = None;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "eq") {
            if seen_card || val.as_str() != Some("$source.ref") {
                return None;
            }
            seen_card = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "card_object_identity", "eq") {
            if seen_identity || val.as_str() != Some("$source.logical_object_id") {
                return None;
            }
            seen_identity = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "counter", "eq") {
            if counter.is_some() {
                return None;
            }
            counter = Some(parse_normalized_counter_name(val.as_str()?)?);
            continue;
        }
        if let Some(val) = is_atom(clause, "before", "lt") {
            if before_lt.is_some() {
                return None;
            }
            let threshold = u32::try_from(exact_i32_value(val)?).ok()?;
            if threshold == 0 {
                return None;
            }
            before_lt = Some(threshold);
            continue;
        }
        if let Some(val) = is_atom(clause, "after", "gte") {
            if after_gte.is_some() {
                return None;
            }
            let threshold = u32::try_from(exact_i32_value(val)?).ok()?;
            if threshold == 0 {
                return None;
            }
            after_gte = Some(threshold);
            continue;
        }
        return None;
    }

    if !seen_card || !seen_identity {
        return None;
    }
    let threshold = before_lt?;
    if after_gte != Some(threshold) {
        return None;
    }
    Some(CounterThresholdTransition {
        counter: counter?,
        threshold,
    })
}

/// Extra placement qualifiers carried on `counter.put` / `counter.single_put` envelopes
/// beyond the base permanent predicate and counter kind.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct CounterPutQualifier {
    pub(crate) placing_controller: bool,
    pub(crate) any_counter_kind: bool,
    pub(crate) amount_gte_one: bool,
    pub(crate) excluded_subtypes: Vec<String>,
}

/// Extracts `counter.put` / `counter.single_put` qualifiers (`placing_player`,
/// `counter_kind_index == 1`, `amount >= 1`, and negated `subtypes` `contains_any`),
/// returning the remaining clauses for standard predicate lowering.
pub(crate) fn extract_counter_put_qualifiers<'a>(
    clauses: &[&'a Value],
) -> Option<(CounterPutQualifier, Vec<&'a Value>)> {
    let mut qualifier = CounterPutQualifier::default();
    let mut rest = Vec::new();
    for &clause in clauses {
        if let Some(val) = is_atom(clause, "placing_player", "eq") {
            if qualifier.placing_controller || val.as_str() != Some("$source.controller") {
                return None;
            }
            qualifier.placing_controller = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "counter_kind_index", "eq") {
            if qualifier.any_counter_kind || exact_i32_value(val) != Some(1) {
                return None;
            }
            qualifier.any_counter_kind = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "amount", "gte") {
            if qualifier.amount_gte_one || exact_i32_value(val) != Some(1) {
                return None;
            }
            qualifier.amount_gte_one = true;
            continue;
        }
        if let Some(map) = clause.as_object() {
            if map.len() == 1 {
                if let Some(inner) = map.get("not") {
                    if let Some(vals) =
                        is_atom(inner, "subtypes", "contains_any").and_then(Value::as_array)
                    {
                        if vals.is_empty() {
                            return None;
                        }
                        for entry in vals {
                            let subtype = entry.as_str()?.trim().to_ascii_lowercase();
                            if subtype.is_empty() {
                                return None;
                            }
                            if !qualifier.excluded_subtypes.contains(&subtype) {
                                qualifier.excluded_subtypes.push(subtype);
                            }
                        }
                        continue;
                    }
                }
            }
        }
        rest.push(clause);
    }
    Some((qualifier, rest))
}

/// Bind the exact committed amount to one optional result without charging
/// its usage when the trigger is published.
pub(crate) fn optional_event_result(
    version: u16,
    ability: &crate::lowering::input::AbilityIR,
) -> Option<(_np_rules_native::game::events::Timing, _np_rules_native::game::artifacts::Operation)> {
    use _np_rules_native::game::artifacts::{CardType, ControllerRelation, CounterKind,
        ObjectPredicate, Operation, RecipientRef, trigger::{LifeDirection, PlayerRelation}};
    use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use _np_rules_native::game::artifacts::recipient::OptionalControlled;
    use _np_rules_native::game::events::{SubjectRelation, Timing};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    if version < 6 || !super::super::common::eligible_shell(
        ability, &["battlefield"], true, false, true, false, false, true,
    ) || !ability.modes.is_empty() || ![
        "effect.choice.optional_fixed", "quantity_expression.scalar_effect_amount",
        "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.usage.once_per_turn_optional_result",
    ].iter().all(|cap| ability.has_capability(cap)) {
        return None;
    }
    let [outer] = ability.effects.as_slice() else { return None };
    let [child] = outer.get("effects")?.as_array()?.as_slice() else { return None };
    if *outer != json!({"op":"offer_optional_effect","player":"$controller","effects":[child]}) {
        return None;
    }
    let raw_amount = json!({"kind":"scalar_effect_amount","schema_version":1,
        "origin":"committed_event_amount","coefficient":1,"binding_id":null,
        "characteristic":null,"history_fact":null});
    let amount = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    let any = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let condition = ability.event_condition.as_ref()?;
    let limit = |version| ability.trigger_limit.as_ref() == Some(&json!({
        "kind":"optional_result_once_per_turn","schema_version":version,
    }));
    let (timing, body) = match ability.event.as_str() {
        "counter.put" if limit(3) && ability.has_capability("trigger.event.normalized_counter_placement")
            && ability.has_capability("quantity_expression.declared_effect_amount") => {
            let shape = |subject: Value| json!({"all":[
                {"field":"placing_player","op":"eq","value":"$source.controller"},
                {"field":"counter","op":"eq","value":"+1/+1"}, subject,
                {"field":"amount","op":"gte","value":1},
            ]});
            let creature = json!({"field":"types","op":"contains_any","value":["creature"]});
            let (subject, predicate, body) = if *child == json!({
                "op":"draw","count":raw_amount,"player":"$controller","private":true,
            }) && ability.has_capability("zone.draw.library_to_hand") {
                let body = Operation::DrawAmount { amount };
                if *condition == shape(json!({"field":"card","op":"eq","value":"$source.ref"})) {
                    (SubjectRelation::Source, any, body)
                } else if *condition == shape(json!({"all":[creature,
                    {"field":"controller","op":"eq","value":"$source.controller"}]})) {
                    (SubjectRelation::Any, ObjectPredicate {
                        types_any: vec![CardType::Creature], controller: ControllerRelation::ContextController, ..any
                    }, body)
                } else {
                    return None;
                }
            } else if *child == json!({"op":"life","delta":raw_amount,"player":"$controller"})
                && ability.has_capability("life.change.effect") && *condition == shape(creature)
            {
                (SubjectRelation::Any, ObjectPredicate { types_any: vec![CardType::Creature], ..any },
                    Operation::GainLifeAmount { amount, recipient: RecipientRef::Controller })
            } else {
                return None;
            };
            (Timing::CounterPlaced { subject, predicate, counter: Some("+1/+1".into()),
                per_counter: false, threshold: None, actor_controller: true }, body)
        }
        "life.gained" if limit(9) && *condition == json!({
                "field":"player","op":"eq","value":"$source.controller"})
            && ["trigger.event.normalized_life_gain", "counter.producer.fixed_permanent_set_effect",
                "counter.placement.quantity_replacement"].iter().all(|cap| ability.has_capability(cap)) =>
        {
            let expected = json!({"op":"place_counters_on_set","source":"$source","counter":"+1/+1",
                "amount":raw_amount,"set":{"controller_relation":"actor","exclude_source":false,
                    "target_controller":null,"query":{"zones":["battlefield"],"types_all":["creature"],
                    "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                    "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                    "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_any":[]}}});
            if *child != expected {
                return None;
            }
            (Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain },
                Operation::PlaceCountersOnSetAmount {
                    predicate: ObjectPredicate { controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature], ..any },
                    kind: CounterKind::PlusOnePlusOne, amount,
                })
        }
        _ => return None,
    };
    Some((timing, Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller, body: vec![body],
    }}))
}

pub(crate) fn event_counter_quantity(
    version: u16, ability: &crate::lowering::input::AbilityIR,
) -> Option<(_np_rules_native::game::artifacts::AbilityKind,
    _np_rules_native::game::artifacts::instruction::EventPlusOneCounterAmount)>
{
    use _np_rules_native::game::artifacts::{AbilityKind, DamageDealtFilter, DamageRecipientFilter,
        DamageSourceRelation, TriggerEvent};
    use _np_rules_native::game::artifacts::instruction::EventPlusOneCounterAmount;
    use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
    use serde_json::json;

    if version < 6 || !super::super::common::eligible_shell(
        ability, &["battlefield"], true, false, false, false, false, true,
    ) || !ability.modes.is_empty() || !["counter.producer.fixed_effect",
        "counter.producer.fixed_event_trigger", "trigger.placement.apnap"]
        .iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let [effect] = ability.effects.as_slice() else { return None };
    let condition = ability.event_condition.as_ref()?;
    match ability.event.as_str() {
        "spell.cast" if ability.has_capability("counter.producer.current_or_last_known_cast_spell_colors")
            && ability.has_capability("trigger.event.normalized_spell_cast")
            && *condition == json!({"field":"controller","op":"eq","value":"$source.controller"})
            && *effect == json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                "counter":"+1/+1","amount":1,"cast_spell_color_counter_version":1}) =>
        {
            Some((AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::any_spell_cast_by_controller(),
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) }, EventPlusOneCounterAmount::CastSpellColors))
        }
        "damage.dealt.self" if ability.has_capability("trigger.combat_damage.player_self_plus_one_counters_per_land_controlled")
            && ability.has_capability("trigger.event.normalized_damage")
            && *condition == json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"},
            ]})
            && *effect == json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                "counter":"+1/+1","amount":1,"combat_damaged_player_maximum":"per_land"}) =>
        {
            Some((AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
                filter: DamageDealtFilter { source_relation: DamageSourceRelation::Source,
                    combat_only: Some(true), recipient: DamageRecipientFilter::Player, ..Default::default() },
                batch: false, limit: None, intervening: None,
            }}, EventPlusOneCounterAmount::DamagedPlayerLands))
        }
        _ => None,
    }
}

/// Strictly typed exile `counter.removed` specification (`zone == "exile"`,
/// `card == "$source.ref"`, normalized counter kind, optional `removing_player == "$source.owner"`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CounterRemovedExileSpec {
    pub(crate) counter: String,
    pub(crate) owner_only: bool,
}

pub(crate) fn exile_owner_time_surveil(ability: &crate::lowering::input::AbilityIR) -> bool {
    ability.event == "counter.removed" && ability.active_zone == "exile"
        && ability.modes.is_empty() && ability.target_schema.is_none()
        && ability.trigger_limit.is_none() && ability.handlers.is_empty()
        && ["trigger.exile_time_removed_by_owner.surveil_1",
            "trigger.event.normalized_counter_removal", "trigger.placement.apnap",
            "library.surveil.fixed_controller"]
            .iter().all(|cap| ability.has_capability(cap))
        && ability.effects.as_slice() == [serde_json::json!({
            "op":"surveil","count":1,"player":"$controller",
        })]
        && ability.event_condition.as_ref().and_then(parse_counter_removed_exile_condition)
            .is_some_and(|spec| spec.counter == "time" && spec.owner_only)
}

/// Parses an exile self-card `counter.removed` trigger condition (e.g. time counters
/// removed from an exiled card).
pub(crate) fn parse_counter_removed_exile_condition(
    condition: &Value,
) -> Option<CounterRemovedExileSpec> {
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return None;
    }
    let mut seen_card = false;
    let mut seen_exile = false;
    let mut counter: Option<String> = None;
    let mut owner_only = false;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "eq") {
            if seen_card || val.as_str() != Some("$source.ref") {
                return None;
            }
            seen_card = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "zone", "eq") {
            if seen_exile || val.as_str() != Some("exile") {
                return None;
            }
            seen_exile = true;
            continue;
        }
        if let Some(val) =
            is_atom(clause, "counter_name", "eq").or_else(|| is_atom(clause, "counter", "eq"))
        {
            if counter.is_some() {
                return None;
            }
            counter = Some(parse_normalized_counter_name(val.as_str()?)?);
            continue;
        }
        if let Some(val) = is_atom(clause, "removing_player", "eq") {
            if owner_only || val.as_str() != Some("$source.owner") {
                return None;
            }
            owner_only = true;
            continue;
        }
        return None;
    }

    if !seen_card || !seen_exile {
        return None;
    }
    Some(CounterRemovedExileSpec {
        counter: counter?,
        owner_only,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_expected_zone_change_counter_return_and_reanimate() {
        let ret = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter"
        });
        let spec = lower_expected_zone_change_counter_ext(6, ret.as_object().unwrap()).unwrap();
        assert_eq!(spec.op, ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand);
        assert_eq!(spec.inner_schema_version, 2);

        let rean = json!({
            "op": "reanimate",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "controller": "$controller",
            "entry_counter": null,
            "source": "$stack",
            "tapped": false
        });
        let rspec = lower_expected_zone_change_counter_ext(6, rean.as_object().unwrap()).unwrap();
        assert_eq!(rspec.op, ZoneChangeCounterOp::Reanimate);
        assert_eq!(rspec.tapped, Some(false));
        assert!(lower_expected_zone_change_counter_ext(5, ret.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_counter_threshold_condition_parsing_and_rejections() {
        let valid = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "counter", "op": "eq", "value": "hour"},
                {"field": "before", "op": "lt", "value": 12},
                {"field": "after", "op": "gte", "value": 12}
            ]
        });
        assert_eq!(
            parse_counter_threshold_condition(&valid),
            Some(CounterThresholdTransition {
                counter: "hour".to_string(),
                threshold: 12,
            })
        );

        let mismatched = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "counter", "op": "eq", "value": "+1/+1"},
                {"field": "before", "op": "lt", "value": 9},
                {"field": "after", "op": "gte", "value": 10}
            ]
        });
        assert!(parse_counter_threshold_condition(&mismatched).is_none());

        let zero_threshold = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                {"field": "counter", "op": "eq", "value": "plan"},
                {"field": "before", "op": "lt", "value": 0},
                {"field": "after", "op": "gte", "value": 0}
            ]
        });
        assert!(parse_counter_threshold_condition(&zero_threshold).is_none());

        let missing_identity = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "counter", "op": "eq", "value": "hour"},
                {"field": "before", "op": "lt", "value": 12},
                {"field": "after", "op": "gte", "value": 12}
            ]
        });
        assert!(parse_counter_threshold_condition(&missing_identity).is_none());
    }

    #[test]
    fn test_counter_put_qualifiers_and_per_counter_mode() {
        assert_eq!(counter_put_is_per_counter("counter.single_put"), Some(true));
        assert_eq!(counter_put_is_per_counter("counter.put"), Some(false));
        assert_eq!(counter_put_is_per_counter("counter.placed"), Some(false));
        assert_eq!(counter_put_is_per_counter("counter.removed"), None);

        let cond = json!({
            "all": [
                {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                {"field": "counter_kind_index", "op": "eq", "value": 1},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"not": {"field": "subtypes", "op": "contains_any", "value": ["kree"]}},
                {"field": "amount", "op": "gte", "value": 1}
            ]
        });
        let flat = conjuncts(Some(&cond));
        let (qual, rest) = extract_counter_put_qualifiers(&flat).unwrap();
        assert!(qual.placing_controller);
        assert!(qual.any_counter_kind);
        assert!(qual.amount_gte_one);
        assert_eq!(qual.excluded_subtypes, vec!["kree".to_string()]);
        assert_eq!(rest.len(), 2);
    }

    #[test]
    fn test_counter_removed_exile_condition() {
        let owner_cond = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "zone", "op": "eq", "value": "exile"},
                {"field": "counter", "op": "eq", "value": "time"},
                {"field": "removing_player", "op": "eq", "value": "$source.owner"}
            ]
        });
        assert_eq!(
            parse_counter_removed_exile_condition(&owner_cond),
            Some(CounterRemovedExileSpec {
                counter: "time".to_string(),
                owner_only: true,
            })
        );

        let any_remover = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "zone", "op": "eq", "value": "exile"},
                {"field": "counter", "op": "eq", "value": "time"}
            ]
        });
        assert_eq!(
            parse_counter_removed_exile_condition(&any_remover),
            Some(CounterRemovedExileSpec {
                counter: "time".to_string(),
                owner_only: false,
            })
        );

        let wrong_zone = json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "zone", "op": "eq", "value": "battlefield"},
                {"field": "counter", "op": "eq", "value": "time"}
            ]
        });
        assert!(parse_counter_removed_exile_condition(&wrong_zone).is_none());
    }
}
