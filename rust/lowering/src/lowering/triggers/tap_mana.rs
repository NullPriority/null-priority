//! Tap subscriptions, triggered mana production, and untap-on-spell-cast validation.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use _np_rules_native::game::artifacts::trigger::TriggerEvent;
use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, TapManaScope, Timing};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};
use super::super::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use super::super::input::AbilityIR;

use super::{COVERAGE_FRAGMENT, COVERAGE_GRANTED};
use super::common::{condition_opt, conjuncts, eligible_shell, exact_i32_value, has_modal_body, is_atom, json_exact_eq, non_null_opt, parse_live_limit};
use super::predicates::{PredicateAccumulator, PredicateFields, lower_spell_cast_predicate};
use super::spell_cast::lower_spell_cast_subscription;

const FIXED_TRIGGERED_MANA_EVENT: &str = "mana.tap.production";

const FIXED_TRIGGERED_MANA_FIELD: &str = "fixed_triggered_mana";

const SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY: &str = "mana.triggered.source_chosen_color";

const CHOSEN_COLOR_MANA_KIND: &str = "source_chosen_color_mana";

pub(super) fn lower_tap_subscription(schema_version: u16, ability: &AbilityIR) -> Option<AbilityKind> {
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

pub(super) fn lower_mana_tap_production(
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

pub(super) fn check_untap_on_spell_cast(schema_version: u16, ability: &AbilityIR) -> LoweringResult<()> {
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
        || lower_spell_cast_subscription(schema_version, ability)?.is_some()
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
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;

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
