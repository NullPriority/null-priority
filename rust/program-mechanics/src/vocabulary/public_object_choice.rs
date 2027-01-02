//! Immutable public object choice program contracts.

use crate::artifacts::invalid_artifact;
use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::Operation;
use crate::artifacts::TargetRequirement;
use crate::artifacts::TriggerEvent;
use crate::artifacts::action_targets::TargetGroup;
use crate::artifacts::instruction::PublicObjectChoice;
use crate::event_spec as events;
use np_game_types::error::Error;
use np_game_types::object::Zone;
use np_game_types::turn as scheduler;

pub fn is_land_return_or_discard(operation: &Operation) -> bool {
    use crate::artifacts::{ApnapAction, ApnapZone, ObjectPredicate, RecipientRef};
    matches!(operation, Operation::ChooseOption { player:RecipientRef::Controller, target:None, options }
        if matches!(options.as_slice(), [discard, land]
            if matches!(land.as_slice(), [Operation::ChoosePublicObject { choice:PublicObjectChoice::ControlledLandToHand }])
                && matches!(discard.as_slice(), [Operation::ChooseCardsApnap { selection }]
                    if selection.players == RecipientRef::Controller && selection.action == ApnapAction::Discard
                        && selection.zone == ApnapZone::Hand && selection.count == 1 && selection.hidden
                        && selection.count_expr.is_none() && selection.minimum.is_none() && selection.alternative_discard.is_none()
                        && selection.predicate == (ObjectPredicate { zones:vec![Zone::Hand], ..Default::default() }))))
}

pub fn allows_land_return_branch(
    ability: &AbilityDefinition, targets: &[TargetRequirement], operation: &Operation,
) -> bool {
    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
        && targets.is_empty() && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [Operation::Draw { amount:2 }, choice]
            if is_land_return_or_discard(choice)
                && matches!(choice, Operation::ChooseOption { options, .. }
                    if options.iter().any(|branch| branch.as_slice() == std::slice::from_ref(operation))))
}

pub fn admit(
    catalog: &impl MechanicsCatalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[TargetGroup], choice: PublicObjectChoice,
) -> Result<(), Error> {
    use PublicObjectChoice::*;
    if choice == ControlledLandToHand {
        return if catalog.schema_version() >= 6 && groups.is_empty()
            && allows_land_return_branch(ability, targets, &Operation::ChoosePublicObject { choice })
        {
            Ok(())
        } else {
            Err(invalid_artifact("Untargeted land return needs its drawn-card discard alternative"))
        };
    }
    let exact_frame = match choice {
        ControlledLandToHand => false,
        ControlledCreatureIndestructible => matches!(ability.kind, AbilityKind::Spell)
            && ability.has_mode_shape() && ability.costs.as_ref().is_some_and(|cost| cost.has_mode_mana_prices())
            && targets.is_empty(),
        EquippedCreatureTapState => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == crate::artifacts::ActivationAccess::BattlefieldController
                && matches!(activation.result, crate::artifacts::ActivationResult::Stack))
            && !ability.has_mode_shape() && targets.is_empty(),
        OwnedFaceUpArtifactToHand => matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.cost.loyalty_delta.is_some_and(|delta| delta < 0))
            && !ability.has_mode_shape() && targets.is_empty(),
        GreatestPowerDestroyEachOpponent => matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            && !ability.has_mode_shape() && targets.is_empty(),
        ControllerDamageRedirection => matches!(ability.kind, AbilityKind::Spell)
            && !ability.has_mode_shape() && targets.is_empty(),
        OpponentLoneBlocker => matches!(ability.kind, AbilityKind::Spell)
            && !ability.has_mode_shape() && targets == [TargetRequirement::OpponentPlayer],
        LeastPowerDestroy => targets.is_empty() && !ability.has_mode_shape()
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
                if subscription.source == events::SourceRoster::Battlefield
                    && subscription.cardinality == events::Cardinality::EachMember
                    && subscription.limit.is_none() && subscription.intervening.is_none()
                    && matches!(&subscription.timing, events::Timing::Step {
                        step: scheduler::Step::Upkeep,
                        player: events::StepPlayer::Controller(crate::artifacts::trigger::PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    })),
        GreatestPowerExileTargetOpponent => matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SagaChapter { .. } })
            && !ability.has_mode_shape() && targets == [TargetRequirement::OpponentPlayer],
    };
    if catalog.schema_version() < 6 || !exact_frame || !groups.is_empty()
        || !matches!(instructions, [Operation::ChoosePublicObject { choice: authored }] if *authored == choice)
    {
        return Err(invalid_artifact("Public object choice lost its source or target contract"));
    }
    Ok(())
}
