//! Immutable result draws program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::Operation;
use crate::artifacts::TargetRequirement;
use crate::artifacts::TriggerEvent;
use crate::artifacts::instruction::DrawResultSource;
use crate::artifacts::trigger::PlayerRelation;
use crate::event_spec::Cardinality;
use crate::event_spec::SelfCombatDamageRecipient;
use crate::event_spec::SourceRoster;
use crate::event_spec::StepPlayer;
use crate::event_spec::Subscription;
use crate::event_spec::Timing;
use np_game_types::object::Zone;
use np_game_types::turn::Step;

pub fn valid(
    catalog: &impl MechanicsCatalog,
    ability: &AbilityDefinition,
    result: DrawResultSource,
) -> bool {
    if result == DrawResultSource::OtherCreatureDiedThisTurn {
        use crate::artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
        return catalog.schema_version() == 6 && !ability.has_mode_shape() && ability.target_groups.is_empty()
            && matches!(ability.kind, AbilityKind::Spell)
            && (ability.targets == [TargetRequirement::Creature]
                || matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                    if *predicate == (crate::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        ..Default::default()
                    })))
            && matches!(ability.instructions.as_slice(), [
                Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
                }},
                Operation::DrawFromResult { result:DrawResultSource::OtherCreatureDiedThisTurn },
            ]);
    }
    if catalog.schema_version() != 6
        || ability.has_mode_shape()
        || !ability.target_groups.is_empty()
        || ability.instructions != [Operation::DrawFromResult { result }]
    {
        return false;
    }
    if matches!(result, DrawResultSource::RevealedOpponentHand { .. }) {
        return matches!(ability.kind, AbilityKind::Spell)
            && ability.targets == [TargetRequirement::OpponentPlayer]
            && ability.costs.is_none();
    }
    let AbilityKind::Triggered {
        event:
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                intervening: None,
                limit: None,
                timing,
            }),
    } = &ability.kind
    else {
        return false;
    };
    ability.targets.is_empty()
        && ability.costs.is_none()
        && match result {
            DrawResultSource::CombatHitPlayers => matches!(
                timing,
                Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: false,
                }
            ),
            DrawResultSource::UpkeepSourceCounters => matches!(
                timing,
                Timing::Step {
                    step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false,
                }
            ),
            DrawResultSource::RevealedOpponentHand { .. } | DrawResultSource::OtherCreatureDiedThisTurn => false,
        }
}
