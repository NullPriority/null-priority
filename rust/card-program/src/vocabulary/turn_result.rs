//! Immutable turn result program contracts.

use crate::artifacts::Operation;
use crate::artifacts::RecipientRef;

pub fn is_targeted_untap_skip_and_tap(
    ability: &crate::artifacts::AbilityDefinition,
    targets: &[crate::artifacts::TargetRequirement],
    groups: &[crate::artifacts::action_targets::TargetGroup],
    instructions: &[Operation],
) -> bool {
    use crate::artifacts::{AbilityKind, TriggerEvent};
    use crate::artifacts::action_targets::TargetGroup;
    use crate::artifacts::instruction::TurnSkipScope;
    use crate::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use np_game_types::turn::SkippableBoundary;

    !ability.has_mode_shape() && targets.is_empty()
        && groups == TargetGroup::player_and_permanents_for_untap_skip()
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
            if subscription.source == SourceRoster::Battlefield && subscription.cardinality == Cardinality::EachMember
                && subscription.limit.is_none() && subscription.intervening.is_none()
                && matches!(&subscription.timing, Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
                }))
        && matches!(instructions, [
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                boundary: SkippableBoundary::UntapStep, count: 1, scope: TurnSkipScope::Next,
            },
            Operation::TapAnnouncedPermanentsOfTargetPlayer,
        ])
}
