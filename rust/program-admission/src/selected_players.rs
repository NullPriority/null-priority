//! Admission for the exact announced-player hand results.
use super::{invalid_artifact, AdmissionHost};
use np_program_mechanics::artifacts::action_targets::TargetCount;
use np_program_mechanics::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ApnapAction, ApnapZone, ControllerRelation,
    ObjectPredicate, Operation, RecipientRef, TargetGroup, TargetRequirement,
};
use np_game_types::object::Zone;
use np_game_types::error::Error;

pub(super) fn validate<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    let (group, requirement) = match operation {
        Operation::ChooseCardsApnap { selection }
            if matches!(selection.players, RecipientRef::AnnouncedPlayerSet { .. }) =>
        {
            let RecipientRef::AnnouncedPlayerSet { group } = &selection.players else {
                unreachable!()
            };
            let expected = AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    reduction: QueryReduction::MaximumManaValue,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        ..Default::default()
                    },
                },
                read: ObjectRead::Current,
            };
            if ability.instructions.as_slice() != std::slice::from_ref(operation)
                || selection.zone != ApnapZone::Hand
                || selection.action != ApnapAction::Discard
                || selection.count != 1
                || selection.count_expr.as_ref() != Some(&expected)
                || selection.minimum.is_some()
                || selection.alternative_discard.is_some()
                || !selection.hidden
                || selection.predicate
                    != (ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..Default::default()
                    })
            {
                return Err(invalid_artifact(
                    "selected-player discard requires its exact caster maximum and private chooser",
                ));
            }
            (*group, TargetRequirement::Player)
        }
        Operation::DiscardHands {
            players: RecipientRef::AnnouncedPlayerSet { group },
            random_count: None,
        } => {
            if !matches!(ability.instructions.as_slice(), [first, Operation::DrawFor {
                recipient: RecipientRef::AnnouncedPlayerSet { group: draw_group }, amount: 7,
            }, Operation::Draw { amount: 1 }] if first == operation && draw_group == group)
            {
                return Err(invalid_artifact(
                    "whole-hand discard requires its independent fixed draw for the same targets",
                ));
            }
            (*group, TargetRequirement::OpponentPlayer)
        }
        Operation::DiscardHands {
            players: RecipientRef::AnnouncedPlayerSet { .. },
            ..
        } => {
            return Err(invalid_artifact(
                "selected players do not admit random whole-hand discard",
            ));
        }
        _ => return Ok(()),
    };
    if catalog.schema_version() < 6
        || !targets.is_empty()
        || ability.has_mode_shape()
        || !matches!(ability.kind, AbilityKind::Spell)
        || !matches!(groups, [target] if target.id.0 == group
            && *target == TargetGroup::new(target.id, requirement, TargetCount::AnyNumber { minimum: 0 }))
    {
        return Err(invalid_artifact(
            "selected player results require their exact announced player group",
        ));
    }
    Ok(())
}
