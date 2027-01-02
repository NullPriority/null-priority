//! Source and target contracts for optional results of a single public occurrence.

use super::{invalid_artifact, predicates::battlefield_only, AdmissionHost};
use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup};
use np_program_mechanics::artifacts::recipient::OptionalControlled;
use np_program_mechanics::artifacts::{AbilityDefinition, AbilityKind, CardType, ObjectPredicate, Operation,
    TargetRequirement, TriggerEvent};
use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
use np_game_types::object::Zone;
use np_game_types::error::Error;

pub(super) fn validate<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    parent: &Operation,
    optional: &OptionalControlled,
) -> Result<(), Error> {
    let invalid = || invalid_artifact("optional result requires its exact occurrence and target roles");
    let AbilityKind::Triggered { event } = &ability.kind else { return Err(invalid()); };
    if catalog.schema_version() < 6 || ability.has_mode_shape() || ability.costs.is_some()
        || ability.instructions.as_slice() != std::slice::from_ref(parent)
    {
        return Err(invalid());
    }
    let ordinary_timing = event.subscriptions().first().filter(|sub| {
        event.subscriptions().len() == 1 && sub.source == SourceRoster::Battlefield
            && sub.cardinality == Cardinality::EachMember && sub.limit.is_none() && sub.intervening.is_none()
    }).map(|sub| &sub.timing);
    let self_entry = *event == TriggerEvent::SelfEnteredBattlefield || matches!(ordinary_timing,
        Some(Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
            predicate, token: None, mana_value_at_most: None, equipped: None })
        if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
    );
    let exact = match optional.body.as_slice() {
        [Operation::DestroyForControllerTokens { .. }] =>
            self_entry && targets.is_empty() && matches!(groups, [group]
                if group.count == TargetCount::up_to(3)
                    && group.division.is_none() && group.division_spec.is_none()
                    && !group.distinct_controllers && !group.same_owner
                    && matches!(&group.requirement, TargetRequirement::Object { predicate }
                        if *predicate == (ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_none: vec![CardType::Creature],
                            ..Default::default()
                        }))),
        [Operation::DestroyAllWithFollowup { .. }] =>
            self_entry && groups.is_empty() && matches!(targets, [TargetRequirement::Object { predicate }]
                if *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    exclude_source: true, ..Default::default()
                })),
        [Operation::SetTargetBasicLandType { .. }] =>
            groups.is_empty() && matches!(targets, [TargetRequirement::Object { predicate }]
                if battlefield_only(predicate)
                    && (predicate.types_any == [CardType::Land] || predicate.types_all == [CardType::Land]))
                && matches!(ordinary_timing, Some(Timing::SelfCombatDamage {
                    recipient: np_program_mechanics::event_spec::SelfCombatDamageRecipient::Player, opponents_only: false,
                })),
        [Operation::ModifySelectionDynamic { .. }] =>
            targets.is_empty() && groups.is_empty() && (*event == TriggerEvent::SelfAttacked
                || matches!(ordinary_timing, Some(Timing::Attack { subject: AttackSubject::Source }))),
        _ => false,
    };
    if !exact {
        return Err(invalid());
    }
    Ok(())
}
