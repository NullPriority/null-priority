//! Immutable attack milestone program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::Operation;
use crate::artifacts::TriggerEvent;
use crate::event_spec::AttackSubject;
use crate::event_spec::Cardinality;
use crate::event_spec::SourceRoster;
use crate::event_spec::Subscription;
use crate::event_spec::Timing;

pub fn valid(catalog: &impl MechanicsCatalog, ability: &AbilityDefinition) -> bool {
    catalog.schema_version() == 6
        && ability.instructions == [Operation::WinOnAttackTotals]
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && !ability.has_mode_shape()
        && ability.costs.is_none()
        && matches!(
            &ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked
                    | TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::Source
                        },
                        cardinality: Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }),
            }
        )
}
