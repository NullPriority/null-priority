//! Tap subscriptions, triggered mana production, and untap-on-spell-cast validation.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::{AbilityKind, CardType};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use np_card_program::artifacts::trigger::TriggerEvent;
use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, TapManaScope, Timing};
use np_game_types::object::Zone;
use serde_json::{Value, json};
use np_lowering_input::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use np_lowering_input::input::AbilityIR;

use super::{COVERAGE_FRAGMENT, COVERAGE_GRANTED};
use super::common::{condition_opt, conjuncts, eligible_shell, exact_i32_value, has_modal_body, is_atom, json_exact_eq, non_null_opt, parse_live_limit};
use super::predicates::{PredicateAccumulator, PredicateFields, lower_spell_cast_predicate};
use super::spell_cast::lower_spell_cast_subscription;

const FIXED_TRIGGERED_MANA_EVENT: &str = "mana.tap.production";

const FIXED_TRIGGERED_MANA_FIELD: &str = "fixed_triggered_mana";

const SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY: &str = "mana.triggered.source_chosen_color";

const CHOSEN_COLOR_MANA_KIND: &str = "source_chosen_color_mana";

const SOURCE_MANA_TAP_OPPONENT_TOKEN: &str = "trigger.event.source_tap_for_mana_opponent_token";

/// This producer couples exactly one mandatory opponent target to the fixed
/// derivative. Normal target placement and token lowering retain their authority.
fn is_source_mana_tap_opponent_token(ability: &AbilityIR) -> bool {
    ability.event == "permanent.tapped_for_mana"
        && ability.template_id() == Some("fixed-source-mana-tap-opponent-token-v1")
        && [
            SOURCE_MANA_TAP_OPPONENT_TOKEN,
            "target.revalidate_resolution",
            "token.creation.fixed_definition",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ].iter().all(|capability| ability.has_capability(capability))
        && non_null_opt(&ability.target_schema).is_some_and(|target| json_exact_eq(target,
            &json!({"categories":["player"], "count":1, "player_relation":"opponent", "zones":["player"]})))
        && matches!(ability.effects.as_slice(), [effect] if json_exact_eq(effect, &json!({
            "op": "create_token",
            "target": "$target.0",
            "name": "Spirit Token",
            "quantity": 1,
            "characteristics": {
                "colors": [], "literal_token_name_version": 1, "power": "1",
                "toughness": "1", "type_line": "Token Creature — Spirit"
            }
        })))
}

/// Qualified mana taps require actual positive production, unlike ordinary tap costs.
fn lower_qualified_tap(ability: &AbilityIR) -> Option<AbilityKind> {
    let targeted_token = is_source_mana_tap_opponent_token(ability);
    if (ability.has_capability(SOURCE_MANA_TAP_OPPONENT_TOKEN) && !targeted_token)
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || !ability.modes.is_empty()
        || !eligible_shell(ability, &["battlefield"], true, targeted_token, false, false, false, true)
    {
        return None;
    }
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    let mut subject = SubjectRelation::Any;
    let mana_scope = match ability.event.as_str() {
        "permanent.tapped_for_mana" => {
            if !(targeted_token || ability.has_capability("trigger.event.source_tap_for_mana"))
                || !json_exact_eq(condition_opt(ability)?, &json!({"all": [
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "player", "op": "eq", "value": "$source.controller"}
                ]}))
            {
                return None;
            }
            // A native paid mana tap commits only under the activating source
            // controller. Source matching uses the committed incarnation.
            subject = SubjectRelation::Source;
            predicate.controller = ControllerRelation::ContextController;
            TapManaScope::PositivePaidMana
        }
        "land.tapped_for_mana" => {
            predicate.types_all.push(CardType::Land);
            if let Some(condition) = condition_opt(ability) {
                if is_atom(condition, "player", "eq").and_then(Value::as_str) == Some("$source.controller") {
                    predicate.controller = ControllerRelation::ContextController;
                } else if is_atom(condition, "player", "ne").and_then(Value::as_str) == Some("$source.controller") {
                    predicate.controller = ControllerRelation::Opponent;
                } else if is_atom(condition, "land_island", "eq").and_then(Value::as_bool) == Some(true) {
                    predicate.subtypes_all.push("island".into());
                } else if is_atom(condition, "land_basic", "eq").and_then(Value::as_bool) == Some(false) {
                    predicate.supertypes_none.push("basic".into());
                } else if json_exact_eq(condition, &json!({"all": [
                    {"field": "land_mountain", "op": "eq", "value": true},
                    {"field": "player_is_source_opponent", "op": "eq", "value": true}
                ]})) {
                    predicate.controller = ControllerRelation::Opponent;
                    predicate.subtypes_all.push("mountain".into());
                } else {
                    return None;
                }
            }
            TapManaScope::PositivePaidMana
        }
        "permanent.tap" => {
            if !json_exact_eq(condition_opt(ability)?, &json!({"all": [
                {"all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "ne", "value": "$source.controller"}
                ]},
                {"field": "declared_attacker", "op": "eq", "value": false}
            ]})) {
                return None;
            }
            predicate.controller = ControllerRelation::Opponent;
            predicate.types_all.push(CardType::Creature);
            TapManaScope::ExceptAttackDeclaration
        }
        _ => return None,
    };
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Tap {
            subject,
            predicate,
            becomes_tapped: true,
            mana_scope,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    subscription.validate().ok()?;
    Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) })
}

pub fn power_cost_contributor_subscription(ability: &AbilityIR) -> Option<Subscription> {
    if ability.event != "permanent.tap" || ability.requires_arbiter || ability.trust_level != "trusted"
        || !eligible_shell(ability, &["battlefield"], true, false, false, false, false, true)
        || !ability.modes.is_empty() || ability.effects.len() != 1
        || !["activation.crew.fixed_power", "trigger.result.crew_saddle_contributor_bonus",
            "resolution.event_object.fixed_result"].iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let condition = condition_opt(ability)?;
    let source = json!({"field":"card", "op":"eq", "value":"$source.ref"});
    let mana_scope = if !ability.has_capability("activation.saddle.fixed_power") && json_exact_eq(condition,
        &json!({"all":[source, {"field":"power_cost_kind", "op":"eq", "value":"crew"}]})) {
        TapManaScope::CrewPayment
    } else if ability.has_capability("activation.saddle.fixed_power") && json_exact_eq(condition,
        &json!({"all":[source, {"field":"power_cost_kind", "op":"in", "value":["crew","saddle"]},
            {"field":"main_phase_power_cost", "op":"eq", "value":true}]})) {
        TapManaScope::CrewOrSaddlePaymentInOwnMain
    } else {
        return None;
    };
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Tap {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            becomes_tapped: true,
            mana_scope,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    subscription.validate().ok()?;
    Some(subscription)
}

/// A fixed instruction accepting a tap state must share the exact
/// source-bound subscription lowered for placement.
pub fn is_self_tap_transition(schema: u16, ability: &AbilityIR, expected_tapped: bool) -> bool {
    schema >= 6 && matches!(
        lower_tap_subscription(schema, ability),
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
            if sub.limit.is_none() && sub.intervening.is_none()
                && matches!(sub.timing, Timing::Tap {
                    subject: SubjectRelation::Source, ref predicate, becomes_tapped, mana_scope: TapManaScope::AnyTap,
                } if becomes_tapped == expected_tapped
                    && *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))
    )
}

pub fn equipped_tap_damage_amount(ability: &AbilityIR) -> Option<u32> {
    let [effect] = ability.effects.as_slice() else { return None; };
    let amount = effect.get("amount")?.as_u64().and_then(|n| u32::try_from(n).ok()).filter(|&n| n > 0)?;
    (ability.event == "permanent.tap" && ability.active_zone == "battlefield"
        && ability.has_capability("damage.source.event_object_current_or_lki")
        && ability.event_condition.as_ref() == Some(&json!({
            "field":"source_attachment_target_ref","op":"eq","value":"$context.card"
        }))
        && effect == &json!({"op":"damage_each_opponent","amount":amount,
            "source":{"event":"permanent.tap","kind":"event_damage_source","schema_version":1}})).then_some(amount)
}

pub fn lower_tap_subscription(schema_version: u16, ability: &AbilityIR) -> Option<AbilityKind> {
    if ability.has_capability("trigger.result.crew_saddle_contributor_bonus") {
        return (schema_version >= 6).then(|| power_cost_contributor_subscription(ability))
            .flatten().map(|sub| AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) });
    }
    if schema_version >= 6
        && matches!(
            ability.event.as_str(),
            "land.tapped_for_mana" | "permanent.tapped_for_mana" | "permanent.tap"
        )
        && let Some(kind) = lower_qualified_tap(ability)
    {
        return Some(kind);
    }
    if schema_version < 4 {
        return None;
    }
    let becomes_tapped = match ability.event.as_str() {
        "permanent.tap" => true,
        "permanent.untap" => false,
        _ => return None,
    };
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        schema_version >= 6,
        false,
        false,
        false,
    ) {
        return None;
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return None;
    };
    if !(ability.has_coverage(COVERAGE_FRAGMENT)
        || (schema_version >= 6 && ability.has_coverage(COVERAGE_GRANTED)))
    {
        return None;
    }
    let condition = condition_opt(ability)?;
    let clauses = if schema_version >= 6 && json_exact_eq(condition, &json!({"all": []})) {
        Vec::new()
    } else {
        let clauses = conjuncts(Some(condition));
        if clauses.is_empty() {
            return None;
        }
        clauses
    };
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in clauses {
        if let Some(val) = is_atom(clause, "source_attachment_target_ref", "eq") {
            if schema_version < 6
                || val.as_str() != Some("$context.card")
                || acc.predicate.is_source_attached_object.is_some()
            {
                return None;
            }
            acc.predicate.is_source_attached_object = Some(true);
            if equipped_tap_damage_amount(ability).is_some() {
                acc.predicate.types_all.push(np_card_program::artifacts::CardType::Creature);
            }
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return None;
        }
    }
    if acc.predicate.validate().is_err() {
        return None;
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if acc.predicate.is_source_attached_object == Some(true)
        && subject == SubjectRelation::Source
    {
        return None;
    }
    if limit.is_some() && subject != SubjectRelation::Source {
        return None;
    }
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Tap {
            subject,
            predicate: acc.predicate,
            becomes_tapped,
            mana_scope: TapManaScope::AnyTap,
        },
        cardinality: Cardinality::EachMember,
        limit,
        intervening: None,
    };
    subscription.validate().ok()?;
    Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    })
}

pub fn lower_mana_tap_production(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != FIXED_TRIGGERED_MANA_EVENT {
        return Ok(None);
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        false,
        false,
        false,
        true,
        true,
        true,
    ) || ability.requires_arbiter
        || ability.trust_level != "trusted"
    {
        return Err(LoweringError::native(
            "mana.tap.production requires one trusted battlefield ability fragment",
        ));
    }
    let Some(cond_map) = condition_opt(ability).and_then(Value::as_object) else {
        return Err(LoweringError::native(
            "mana.tap.production lacks its exact fixed_triggered_mana envelope",
        ));
    };
    if !has_exact_keys(cond_map, &[FIXED_TRIGGERED_MANA_FIELD]) {
        return Err(LoweringError::native(
            "mana.tap.production lacks its exact fixed_triggered_mana envelope",
        ));
    }
    let spec = cond_map[FIXED_TRIGGERED_MANA_FIELD]
        .as_object()
        .ok_or_else(|| {
            LoweringError::native("invalid mana.tap.production descriptor: expected object")
        })?;
    if !has_exact_keys(
        spec,
        &[
            "schema_version",
            "scope",
            "subject",
            "output",
            "produced_color",
            "basic_only",
        ],
    ) {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    if exact_i32_value(&spec["schema_version"]) != Some(3)
        || !ability.has_capability(SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY)
        || spec["scope"].as_str() != Some("attached")
        || spec["subject"].as_str() != Some("forest")
        || spec["basic_only"].as_bool() != Some(false)
        || !spec["produced_color"].is_null()
    {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    let output = spec["output"].as_object().ok_or_else(|| {
        LoweringError::native("invalid mana.tap.production descriptor: output must be an object")
    })?;
    if !has_exact_keys(
        output,
        &[
            "kind",
            "schema_version",
            "amount",
            "fixed_alternative",
            "restriction",
        ],
    ) || output["kind"].as_str() != Some(CHOSEN_COLOR_MANA_KIND)
        || exact_i32_value(&output["schema_version"]) != Some(1)
        || exact_i32_value(&output["amount"]) != Some(1)
        || !output["fixed_alternative"].is_null()
        || !output["restriction"].is_null()
    {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    let rider = ImmediateManaRider::AttachedChosenColor {
        subject: ManaRiderSubject::Forest,
        amount: 1,
        include_colorless: false,
        snow_amount: 0,
        basic_only: false,
    };
    rider
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::ImmediateManaRider { rider }))
}

pub fn check_untap_on_spell_cast(
    schema_version: u16,
    ability: &AbilityIR,
    top_library_cast_plan: impl Fn(&AbilityIR) -> Option<np_card_program::artifacts::instruction::TopLibraryCast>,
) -> LoweringResult<()> {
    if schema_version < 6 || ability.event != "spell.cast" {
        return Ok(());
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        false,
        false,
        true,
        true,
        false,
    ) || ability.effects.len() != 1
    {
        return Ok(());
    }
    let effect = &ability.effects[0];
    let untap_zone_obj = json!({"op": "untap", "card": "$source.zone_object"});
    let untap_source = json!({"op": "untap", "card": "$source"});
    if !(json_exact_eq(effect, &untap_zone_obj) || json_exact_eq(effect, &untap_source)) {
        return Ok(());
    }
    // `lower_untap` supports both `$source` and `$source.zone_object` ->
    // `Operation::UntapSource` on v6+ battlefield triggers. Allow through only
    // when the `spell.cast` condition lowers losslessly.
    if lower_spell_cast_predicate(schema_version, condition_opt(ability)).is_some()
        || lower_spell_cast_subscription(schema_version, ability, top_library_cast_plan)?.is_some()
    {
        return Ok(());
    }
    Err(LoweringError::native(
        "untap-on-spell-cast trigger requires a supported V6 spell.cast predicate",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check_untap_on_spell_cast(schema_version: u16, ability: &AbilityIR) -> LoweringResult<()> {
        super::check_untap_on_spell_cast(schema_version, ability, |_| None)
    }

    fn make_tap_ability(
        event: &str,
        event_condition: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![json!({"op": "mill", "player": "$context.controller", "count": 1})],
            event_condition,
            ..AbilityIR::default()
        }
    }

    #[test]
    fn source_mana_tap_opponent_token_requires_exact_target_body_and_provenance() {
        let mut ability = make_tap_ability("permanent.tapped_for_mana", Some(json!({"all":[
            {"field":"card_object_identity","op":"eq","value":"$source.logical_object_id"},
            {"field":"player","op":"eq","value":"$source.controller"}
        ]})), &[COVERAGE_FRAGMENT]);
        ability.provenance = json!({"template_id":"fixed-source-mana-tap-opponent-token-v1"});
        ability.capability_dependencies = [
            SOURCE_MANA_TAP_OPPONENT_TOKEN, "target.revalidate_resolution",
            "token.creation.fixed_definition", "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "trigger.placement.apnap",
        ].map(str::to_owned).to_vec();
        ability.target_schema = Some(json!({
            "categories":["player"], "count":1, "player_relation":"opponent", "zones":["player"]
        }));
        ability.effects = vec![json!({
            "op":"create_token", "target":"$target.0", "name":"Spirit Token", "quantity":1,
            "characteristics": {"colors":[], "literal_token_name_version":1, "power":"1",
                "toughness":"1", "type_line":"Token Creature — Spirit"}
        })];
        assert!(matches!(lower_tap_subscription(6, &ability),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
                if matches!(sub.timing, Timing::Tap {
                    subject: SubjectRelation::Source, becomes_tapped: true,
                    mana_scope: TapManaScope::PositivePaidMana, ..
                })));
        assert!(lower_tap_subscription(5, &ability).is_none());

        let mut unrestricted = ability.clone();
        unrestricted.target_schema.as_mut().unwrap()["player_relation"] = json!("any");
        assert!(lower_tap_subscription(6, &unrestricted).is_none());

        let mut extra = ability.clone();
        extra.effects[0]["quantity"] = json!(2);
        assert!(lower_tap_subscription(6, &extra).is_none());

        ability.provenance = json!({});
        assert!(lower_tap_subscription(6, &ability).is_none());
    }

    #[test]
    fn power_cost_contributor_lowering_keeps_the_paid_source_and_main_phase_scope() {
        let source = json!({"field":"card","op":"eq","value":"$source.ref"});
        let kind = json!({"field":"power_cost_kind","op":"eq","value":"crew"});
        let mut ability = make_tap_ability("permanent.tap", Some(json!({"all":[source,kind]})),
            &[COVERAGE_FRAGMENT]);
        ability.capability_dependencies = [
            "activation.crew.fixed_power", "trigger.result.crew_saddle_contributor_bonus",
            "resolution.event_object.fixed_result",
        ].map(str::to_owned).to_vec();
        let expected = |scope| matches!(
            lower_tap_subscription(6, &ability),
            Some(AbilityKind::Triggered {event: TriggerEvent::Subscription(sub)})
                if matches!(sub.timing, Timing::Tap { subject: SubjectRelation::Source,
                    becomes_tapped: true, mana_scope, .. } if mana_scope == scope)
        );
        assert!(expected(TapManaScope::CrewPayment));
        assert!(lower_tap_subscription(5, &ability).is_none());
        ability.capability_dependencies.push("activation.saddle.fixed_power".into());
        ability.event_condition = Some(json!({"all":[source,
            {"field":"power_cost_kind","op":"in","value":["crew","saddle"]},
            {"field":"main_phase_power_cost","op":"eq","value":true}]}));
        let sub = power_cost_contributor_subscription(&ability).unwrap();
        assert!(matches!(sub.timing, Timing::Tap {
            subject: SubjectRelation::Source,
            mana_scope: TapManaScope::CrewOrSaddlePaymentInOwnMain, ..
        }));
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(false);
        assert!(lower_tap_subscription(6, &ability).is_none());
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!(true);
        ability.event_condition.as_mut().unwrap()["all"][0]["value"] = json!("$context.card");
        assert!(lower_tap_subscription(6, &ability).is_none());
    }

    #[test]
    fn land_mana_taps_require_positive_production_and_exact_qualifiers() {
        let cases = [
            (None, ControllerRelation::Any, None, false),
            (Some(json!({"field":"player","op":"eq","value":"$source.controller"})), ControllerRelation::ContextController, None, false),
            (Some(json!({"field":"player","op":"ne","value":"$source.controller"})), ControllerRelation::Opponent, None, false),
            (Some(json!({"field":"land_island","op":"eq","value":true})), ControllerRelation::Any, Some("island"), false),
            (Some(json!({"field":"land_basic","op":"eq","value":false})), ControllerRelation::Any, None, true),
            (Some(json!({"all":[
                {"field":"land_mountain","op":"eq","value":true},
                {"field":"player_is_source_opponent","op":"eq","value":true}
            ]})), ControllerRelation::Opponent, Some("mountain"), false),
        ];
        for (condition, controller, subtype, nonbasic) in cases {
            let ability = make_tap_ability("land.tapped_for_mana", condition, &[COVERAGE_FRAGMENT]);
            assert!(lower_tap_subscription(5, &ability).is_none());
            let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
                lower_tap_subscription(6, &ability) else { panic!("expected mana tap"); };
            let Timing::Tap { predicate, mana_scope, becomes_tapped: true, .. } = sub.timing
                else { panic!("expected committed tap"); };
            assert_eq!(mana_scope, TapManaScope::PositivePaidMana);
            assert_eq!(predicate.controller, controller);
            assert_eq!(predicate.types_all, [CardType::Land]);
            assert_eq!(predicate.subtypes_all.first().map(String::as_str), subtype);
            assert_eq!(predicate.supertypes_none.contains(&"basic".to_string()), nonbasic);
        }
        let mut untrusted = make_tap_ability("land.tapped_for_mana", None, &[COVERAGE_FRAGMENT]);
        untrusted.requires_arbiter = true;
        assert!(lower_tap_subscription(6, &untrusted).is_none());
        untrusted.requires_arbiter = false;
        untrusted.trust_level.clear();
        assert!(lower_tap_subscription(6, &untrusted).is_none());
        for condition in [
            json!({"field":"land_island","op":"eq","value":1}),
            json!({"field":"land_basic","op":"eq","value":false,"extra":true}),
            json!({"field":"land_tap_off_turn","op":"eq","value":true}),
            json!({"all":[]}),
        ] {
            let ability = make_tap_ability("land.tapped_for_mana", Some(condition), &[COVERAGE_FRAGMENT]);
            assert!(lower_tap_subscription(6, &ability).is_none());
        }
    }

    #[test]
    fn source_paid_mana_tap_binds_source_incarnation_and_activating_controller() {
        let condition = json!({"all": [
            {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
            {"field": "player", "op": "eq", "value": "$source.controller"}
        ]});
        let mut ability = make_tap_ability(
            "permanent.tapped_for_mana", Some(condition.clone()), &[COVERAGE_FRAGMENT],
        );
        ability.capability_dependencies.push("trigger.event.source_tap_for_mana".into());
        assert!(lower_tap_subscription(5, &ability).is_none());
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            lower_tap_subscription(6, &ability) else { panic!("expected source tap"); };
        assert!(matches!(sub.timing, Timing::Tap {
            subject: SubjectRelation::Source,
            predicate,
            becomes_tapped: true,
            mana_scope: TapManaScope::PositivePaidMana,
        } if predicate.controller == ControllerRelation::ContextController && predicate.types_all.is_empty()));

        for (index, other) in [(0, "$event.object_id"), (1, "$controller")] {
            let mut wrong = ability.clone();
            wrong.event_condition.as_mut().unwrap()["all"][index]["value"] = json!(other);
            assert!(lower_tap_subscription(6, &wrong).is_none());
        }
        ability.capability_dependencies.clear();
        assert!(lower_tap_subscription(6, &ability).is_none());
    }

    #[test]
    fn nondeclaration_tap_requires_exact_opponent_creature_filter() {
        let condition = json!({"all":[
            {"all":[
                {"field":"types","op":"contains_any","value":["creature"]},
                {"field":"controller","op":"ne","value":"$source.controller"}
            ]},
            {"field":"declared_attacker","op":"eq","value":false}
        ]});
        let mut ability = make_tap_ability("permanent.tap", Some(condition), &[COVERAGE_FRAGMENT]);
        assert!(matches!(lower_tap_subscription(6, &ability),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::Tap { mana_scope: TapManaScope::ExceptAttackDeclaration, predicate, .. },
                ..
            }) }) if predicate.controller == ControllerRelation::Opponent
                && predicate.types_all == [CardType::Creature]));
        ability.event_condition.as_mut().unwrap()["all"][1]["value"] = json!(0);
        assert!(lower_tap_subscription(6, &ability).is_none());
    }

    #[test]
    fn empty_all_tap_and_untap_subscriptions_are_v6_gated() {
        let freyalise = make_tap_ability(
            "permanent.tap",
            Some(json!({"all": []})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(5, &freyalise).is_none());
        assert_eq!(
            lower_tap_subscription(6, &freyalise),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                        becomes_tapped: true,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let mesmeric_orb = make_tap_ability(
            "permanent.untap",
            Some(json!({"all": []})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(5, &mesmeric_orb).is_none());
        assert_eq!(
            lower_tap_subscription(6, &mesmeric_orb),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                        becomes_tapped: false,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        // Nested empty `all` remains rejected.
        let nested_empty = make_tap_ability(
            "permanent.tap",
            Some(json!({"all": [{"all": []}]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(6, &nested_empty).is_none());
    }

    #[test]
    fn granted_self_tap_subscription_is_v6_gated() {
        let legolas = make_tap_ability(
            "permanent.tap",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
            &[COVERAGE_GRANTED],
        );
        assert!(lower_tap_subscription(5, &legolas).is_none());
        assert_eq!(
            lower_tap_subscription(6, &legolas),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                        becomes_tapped: true,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let missing_cov = make_tap_ability(
            "permanent.tap",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
            &[],
        );
        assert!(lower_tap_subscription(6, &missing_cov).is_none());
    }

    #[test]
    fn attached_tap_subscription_is_v6_gated() {
        let attached = make_tap_ability(
            "permanent.tap",
            Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card"
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(5, &attached).is_none());
        assert_eq!(
            lower_tap_subscription(6, &attached),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            is_source_attached_object: Some(true),
                            ..ObjectPredicate::default()
                        },
                        becomes_tapped: true,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            })
        );

        let wrong_ref = make_tap_ability(
            "permanent.tap",
            Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.source"
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(6, &wrong_ref).is_none());

        let duplicate = make_tap_ability(
            "permanent.tap",
            Some(json!({
                "all": [
                    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_tap_subscription(6, &duplicate).is_none());
    }

    #[test]
    fn check_untap_on_spell_cast_allows_supported_and_fails_closed() {
        let mut instant_sorcery = make_tap_ability(
            "spell.cast",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        instant_sorcery.effects = vec![json!({"op": "untap", "card": "$source.zone_object"})];
        assert!(check_untap_on_spell_cast(6, &instant_sorcery).is_ok());

        let mut source_ref = instant_sorcery.clone();
        source_ref.effects = vec![json!({"op": "untap", "card": "$source"})];
        assert!(check_untap_on_spell_cast(6, &source_ref).is_ok());

        let mut unsupported = make_tap_ability(
            "spell.cast",
            Some(json!({"field": "unsupported_custom_flag", "op": "eq", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        unsupported.effects = vec![json!({"op": "untap", "card": "$source.zone_object"})];
        let err = check_untap_on_spell_cast(6, &unsupported).unwrap_err();
        assert!(err.to_string().contains("untap-on-spell-cast"));

        // Non-untap single effect is untouched.
        let mut draw = unsupported.clone();
        draw.effects = vec![json!({"op": "draw", "player": "$source.controller", "count": 1})];
        assert!(check_untap_on_spell_cast(6, &draw).is_ok());
    }
}
