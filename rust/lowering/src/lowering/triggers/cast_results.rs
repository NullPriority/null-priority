//! Trusted cast-event adapters for fixed bodies over committed public facts.
use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::{CounterKind, Operation, TriggerEvent};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
use serde_json::json;

pub(in crate::lowering) fn lower(
    version: u16, ability: &AbilityIR,
) -> LoweringResult<Option<(TriggerEvent, Vec<Operation>)>> {
    let [effect] = ability.effects.as_slice() else { return Ok(None); };
    let op = effect["op"].as_str();
    if !matches!(op, Some("p2_b5_58_sahagin_trigger" | "p2_b6_38_tiller_of_flesh")) {
        return Ok(None);
    }
    let invalid = || LoweringError::native("fixed cast result differs from its checked event and body");
    if version != 6 || ability.event != "spell.cast" || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || !ability.has_coverage("current_ability_fragment_required")
        || !ability.modes.is_empty() || !ability.handlers.is_empty()
        || ability.event_condition.is_some() || ability.trigger_limit.is_some()
        || ability.target_schema.is_some() || ability.cost_schema.is_some() || ability.destination.is_some()
    {
        return Err(invalid());
    }
    let result = match op {
        Some("p2_b5_58_sahagin_trigger")
            if effect == &json!({"op":"p2_b5_58_sahagin_trigger","p2_b5_58_version":1,"player":"$controller"})
                && ability.template_id() == Some("p2-b5-58-sahagin-v1")
                && ability.capability_dependencies == ["trigger.sahagin.noncreature_four_mana_spent_counter_unblockable"] =>
        {
            (
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    timing: Timing::paid_noncreature_cast_by_controller(4), limit: None, intervening: None,
                }),
                vec![
                    Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 },
                    Operation::GrantSelfDeclarationRestriction { restriction: DeclarationRestriction::CantBeBlocked },
                ],
            )
        }
        Some("p2_b6_38_tiller_of_flesh")
            if effect == &json!({"op":"p2_b6_38_tiller_of_flesh","p2_b6_38_version":1,
                "player":"$controller","amount":2})
                && ability.template_id() == Some("p2-b6-38-tiller-of-flesh-v1")
                && ability.capability_dependencies == ["trigger.tiller_of_flesh.cast_spell_targets_permanent_incubate_2"] =>
        {
            (TriggerEvent::ControllerCastTargetingPermanent,
                vec![Operation::Incubate { amount: AmountExpr::Fixed(2), repetitions: 1 }])
        }
        _ => return Err(invalid()),
    };
    Ok(Some(result))
}
