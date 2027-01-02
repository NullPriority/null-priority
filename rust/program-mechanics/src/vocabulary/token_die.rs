//! Immutable token die program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::Operation;
use crate::artifacts::TargetGroup;
use crate::artifacts::TargetRequirement;
use crate::artifacts::TriggerEvent;
use crate::artifacts::token_die::D20TokenResult;
use crate::event_spec::Cardinality;
use crate::event_spec::SelfCombatDamageRecipient;
use crate::event_spec::SourceRoster;
use crate::event_spec::Subscription;
use crate::event_spec::Timing;

pub fn admits(
    catalog: &impl MechanicsCatalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[TargetGroup], operation: &Operation, token: &str,
    result: D20TokenResult,
) -> bool {
    let trigger_matches = match result {
        D20TokenResult::FaceValue => matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only: false },
                cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
            })
        }),
        D20TokenResult::ThreeBands => matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }),
    };
    catalog.schema_version() == 6 && !ability.has_mode_shape() && ability.costs.is_none()
        && targets.is_empty() && groups.is_empty() && trigger_matches
        && instructions == std::slice::from_ref(operation)
        && catalog.token_at_instruction_root(token, &ability.id, 0).is_some_and(|definition|
            result != D20TokenResult::ThreeBands
                || (definition.card_types == [CardType::Artifact] && definition.subtypes == ["treasure"]))
}

pub fn admits_self_combat_draw(ability:&AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,
            timing:Timing::SelfCombatDamage {recipient:SelfCombatDamageRecipient::Player,opponents_only:false},
            cardinality:Cardinality::EachMember,limit:None,intervening:None,
        }),
    })
}
