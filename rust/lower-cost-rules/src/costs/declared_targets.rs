//! Strict spell-price terms tied to recipients at announcement.
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::additional::{
    self, TargetedCasterRelation, TargetedCostSubject, TargetedFixedCostModifierSpec,
};
use super::{FIXED_SPELL_COST_REDUCTION_EVENT, TARGETED_FIXED_GENERIC_CAPABILITY, closed_carrier};
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate;
use np_card_program::artifacts::action_targets::{AffectedSpellController, CastPriceRule};
use np_card_program::artifacts::{CastCostModifier, ControllerRelation, ObjectPredicate};
use np_game_types::object::Zone;
use serde_json::{Value, json};

fn spell_query(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<ObjectPredicate> {
    lower_object_predicate(
        raw,
        &[Zone::Stack],
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        false,
        false,
    )
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    spec: &TargetedFixedCostModifierSpec,
) -> LoweringResult<Option<CastCostModifier>> {
    let mut modifier = CastCostModifier {
        rule: None,
        predicate: ObjectPredicate {
            zones: vec![Zone::Stack],
            ..Default::default()
        },
        generic_reduction: 0,
        generic_increase: 0,
        affected_controller: AffectedSpellController::SourceController,
        quantity: None,
        applies_to_self: false,
        condition: None,
        target_condition: None,
    };
    let (active_zone, capability) = match spec {
        TargetedFixedCostModifierSpec::V3 {
            subject: TargetedCostSubject::Source,
            caster_relation: TargetedCasterRelation::SourceController,
            generic: -2,
            target_schema_json: None,
        } => {
            modifier.generic_reduction = 2;
            modifier.target_condition = Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                is_source: true,
                ..Default::default()
            });
            (
                "battlefield",
                "casting.cost.battlefield_target_generic_reduction",
            )
        }
        TargetedFixedCostModifierSpec::V4 {
            subject: TargetedCostSubject::PublicTarget,
            caster_relation,
            generic,
            spell_predicate_json,
            target_subject_json,
        } => {
            modifier.predicate = spell_query(ctx, spell_predicate_json)?;
            let target = target_subject_json;
            let predicate = &target["predicate"];
            if target.as_object().is_none_or(|map| map.len() != 3) || predicate.is_null() {
                return Err(LoweringError::native(
                    "public target price requires three exact subject fields",
                ));
            }
            match (
                caster_relation,
                generic,
                target["relation"].as_str(),
                target["controller_relation"].as_str(),
            ) {
                (
                    TargetedCasterRelation::SourceOpponents,
                    1..=65535,
                    Some("query"),
                    Some("source_controller"),
                ) => {
                    modifier.affected_controller = AffectedSpellController::Opponents;
                    modifier.generic_increase = *generic as u16;
                    modifier.target_condition = Some(lower_object_predicate(
                        predicate,
                        &[Zone::Battlefield],
                        ControllerRelation::ContextController,
                        false,
                        ctx.schema_version,
                        false,
                        false,
                    )?);
                }
                (
                    TargetedCasterRelation::SourceController,
                    -65535..=-1,
                    Some("attached"),
                    Some("any"),
                ) => {
                    if lower_object_predicate(
                        predicate,
                        &[Zone::Battlefield],
                        ControllerRelation::Any,
                        false,
                        ctx.schema_version,
                        false,
                        false,
                    )? != (ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..Default::default()
                    }) {
                        return Err(LoweringError::native(
                            "attached price cannot ignore a separate target predicate",
                        ));
                    }
                    modifier.generic_reduction = (-generic) as u16;
                    modifier.rule = Some(CastPriceRule::AuraOnAttachedObject);
                }
                _ => {
                    return Err(LoweringError::native(
                        "unsupported public target price relation",
                    ));
                }
            }
            ("battlefield", "casting.cost.public_target_subject")
        }
        TargetedFixedCostModifierSpec::V5 {
            subject: TargetedCostSubject::DistinctTargets,
            caster_relation,
            counted_targets,
            generic,
            spell_predicate_json,
        } => {
            modifier.predicate = spell_query(ctx, spell_predicate_json)?;
            let creatures_only = match counted_targets.as_str() {
                "all" => false,
                "creatures" => true,
                _ => return Err(LoweringError::native("unsupported count of spell targets")),
            };
            match (caster_relation, generic) {
                (TargetedCasterRelation::SourceController, -1) => modifier.generic_reduction = 1,
                (TargetedCasterRelation::SourceOpponents, 1) => {
                    modifier.generic_increase = 1;
                    modifier.affected_controller = AffectedSpellController::Opponents;
                }
                _ => return Err(LoweringError::native("unsupported per-target adjustment")),
            }
            modifier.rule = Some(CastPriceRule::DistinctTargets { creatures_only });
            ("battlefield", "casting.cost.distinct_target_generic")
        }
        TargetedFixedCostModifierSpec::V7 {
            subject: TargetedCostSubject::SpellTarget,
            mana_reduction,
            target_schema_json,
        } if *target_schema_json
            == json!({
                "categories":["spell"],"count":1,"source_exclusion":true,
                "types_any":["instant","sorcery"],"zones":["stack"]
            }) =>
        {
            modifier.applies_to_self = true;
            modifier.generic_reduction = mana_reduction.generic;
            let mut reduction = [0; 5];
            if mana_reduction.colored[5] != 0 {
                return Err(LoweringError::native(
                    "stack target reduction cannot reduce colorless pips",
                ));
            }
            for (amount, raw) in reduction.iter_mut().zip(mana_reduction.colored) {
                *amount = u8::try_from(raw).map_err(|_| {
                    LoweringError::native("stack target reduction exceeds its bound")
                })?;
            }
            modifier.rule = Some(CastPriceRule::InstantOrSorceryTargetColors { reduction });
            ("all", "casting.cost.self_target_generic_reduction")
        }
        _ => return Ok(None),
    };
    closed_carrier(
        ability,
        &[additional::TARGETED_FIXED_COST_HANDLER_ID],
        Some(FIXED_SPELL_COST_REDUCTION_EVENT),
        Some(active_zone),
        &[TARGETED_FIXED_GENERIC_CAPABILITY, capability],
    )?
    .ok_or_else(|| LoweringError::native("missing exact declared price carrier"))?;
    modifier.validate().map_err(LoweringError::native)?;
    Ok(Some(modifier))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};

    #[test]
    fn attached_aura_reduction_preserves_both_the_spell_and_attachment_roles() {
        let query = |subtypes, zones| {
            json!({
                "colors_all":[], "colors_any":[], "controller":null, "exclude_ref":null,
                "excluded_types":[], "include_phased_out":false, "keywords_all":[],
                "known_to_actor":null, "owner":null, "subtypes_all":subtypes, "supertypes_all":[],
                "tapped":null, "token":null, "types_all":[], "types_any":[], "zones":zones
            })
        };
        let handler = json!({
            "schema_version":1, "handler_id":"modification.cast-cost.targeted-fixed.v1",
            "event":"cast.cost.modify", "modifier": {
                "schema_version":4, "subject":"public_target", "caster_relation":"source_controller",
                "generic":-3, "spell_predicate":query(json!(["aura"]), json!([])),
                "target_subject": {"controller_relation":"any", "relation":"attached",
                    "predicate":query(json!([]), json!(["battlefield"]))}
            }
        });
        let ability = AbilityIR {
            event: "cast.cost.modify".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            handlers: vec![handler],
            capability_dependencies: vec![
                "casting.cost.public_target_subject".into(),
                "casting.cost.targeted_fixed_generic".into(),
            ],
            ..Default::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let applies = |ability: &AbilityIR| {
            let parsed = additional::parse_targeted_fixed_cost_handler(
                6,
                ability.handlers[0].as_object().unwrap(),
            )?;
            lower(&ctx, ability, &parsed)
        };
        let native = applies(&ability).unwrap().unwrap();
        assert_eq!(native.rule, Some(CastPriceRule::AuraOnAttachedObject));
        assert_eq!(native.generic_reduction, 3);
        assert_eq!(native.predicate.subtypes_all, ["aura"]);
        let mut wrong = ability.clone();
        wrong.handlers[0]["modifier"]["target_subject"]["predicate"]["types_any"] =
            json!(["creature"]);
        assert!(applies(&wrong).is_err());
        wrong = ability;
        wrong.handlers[0]["modifier"]["spell_predicate"]["subtypes_all"] = json!([]);
        assert!(applies(&wrong).is_err());
    }
}
