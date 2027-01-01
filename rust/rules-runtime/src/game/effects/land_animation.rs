//! Admission and resolution of a land's own temporary creature form.

use super::{EffectProgress, bindings, completed, invalid_state};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, ActivationResult, ActivationTiming, CardType,
    Catalog, CostSpec, Keyword, ManaColor, Operation, TargetGroup, TargetRequirement,
    instruction::LandAnimationBase,
};
use crate::game::layers::{self, Duration};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State, Zone};
use crate::game::wire::Error;

pub(super) fn admit(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
    base: LandAnimationBase,
) -> Result<bool, Error> {
    operation.validate()?;
    let AbilityKind::Activated { activation } = &ability.kind else {
        return Ok(false);
    };
    if catalog.schema_version() < 6
        || !catalog
            .face_for_ability(&ability.id)
            .is_some_and(|face| face.has_type(CardType::Land))
        || activation.access != ActivationAccess::BattlefieldController
        || activation.result != ActivationResult::Stack
        || activation.timing != ActivationTiming::Priority
        || activation.cost.reserves_source()
        || activation.cost.has_non_mana_payment()
        || activation.spend_restriction.is_some()
        || !activation.requirements.is_empty()
        || !targets.is_empty()
        || !groups.is_empty()
        || ability.has_mode_shape()
        || instructions != std::slice::from_ref(operation)
    {
        return Ok(false);
    }
    Ok(match base {
        LandAnimationBase::PaidX => {
            activation.cost.costs_mana()
                && ability.costs.as_ref()
                    == Some(&CostSpec {
                        x_units: 1,
                        x_min: 1,
                        ..Default::default()
                    })
        }
        LandAnimationBase::GreatestOwnedCommanderManaValue => {
            activation.cost.costs_mana() && ability.costs.is_none()
        }
    })
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    base: LandAnimationBase,
    color: ManaColor,
    subtype: &str,
    keywords: &[Keyword],
) -> Result<EffectProgress, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(completed(false));
    };
    let base = match base {
        LandAnimationBase::PaidX => {
            let paid = bindings::paid_announced_x(state, catalog, entry)?;
            if paid == 0 {
                return Err(invalid_state(
                    "paid source land animation cannot announce zero",
                ));
            }
            paid
        }
        LandAnimationBase::GreatestOwnedCommanderManaValue => {
            greatest_owned_commander_mana_value(state, catalog, entry.object.controller)?
        }
    };
    let base = i32::try_from(base)
        .map_err(|_| invalid_state("land animation base exceeds signed range"))?;
    let changed = layers::set_source_characteristics_for_duration(
        state,
        catalog,
        source,
        Some(base),
        Some(base),
        Some(vec![CardType::Creature]),
        Some(vec![color]),
        Some(vec![subtype.into()]),
        keywords.to_vec(),
        true,
        true,
        false,
        Duration::UntilEndOfTurn,
    )?;
    Ok(completed(changed))
}

fn greatest_owned_commander_mana_value(
    state: &State,
    catalog: &Catalog,
    owner: SeatId,
) -> Result<u32, Error> {
    use crate::game::state::FaceState;
    let mut greatest = 0;
    for card in state.cards().filter(|card| {
        card.owner == owner && card.commander.is_some() && card.zone != Zone::Outside
    }) {
        let amount = if card.face_down {
            0
        } else if matches!(card.zone, Zone::Battlefield | Zone::Stack) && !card.phased_out {
            layers::current_characteristics(state, catalog, card.reference())?
                .and_then(|facts| facts.mana_value)
                .ok_or_else(|| invalid_state("live commander lacks a mana value"))?
        } else {
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("owned commander has no registered definition"))?;
            let face = if card.zone == Zone::Battlefield {
                card.face_state()
            } else {
                FaceState::Front
            };
            layers::printed_mana_value_for_face(definition, face, card.zone)
        };
        greatest = greatest.max(amount);
    }
    Ok(greatest)
}

pub(super) fn admits_combat_step(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;
    matches!(
        ability.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
                timing: Timing::Step {
                    step: Step::BeginningCombat,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false
                },
            })
        }
    )
}

pub(super) fn admit_announced(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    groups: &[TargetGroup],
    operation: &Operation,
) -> Result<bool, Error> {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    operation.validate()?;
    Ok(catalog.schema_version() >= 6
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && targets.is_empty()
        && instructions == std::slice::from_ref(operation)
        && admits_combat_step(ability)
        && matches!(groups, [group] if *group == TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Land], ..Default::default()
            }}, TargetCount::up_to(1)
        )))
}

pub(super) fn execute_announced(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &crate::game::artifacts::quantity::AmountExpr,
    subtype: &str,
    keywords: &[Keyword],
) -> Result<EffectProgress, Error> {
    use crate::game::wire::Target;
    let subject = match bindings::bound_target_group(entry, 0)? {
        [] => return Ok(completed(false)),
        [Target::Object { object }] => *object,
        _ => {
            return Err(invalid_state(
                "targeted land animation changed its declared cohort",
            ));
        }
    };
    if bindings::legal_target_object(state, catalog, entry, 0)? != Some(subject) {
        return Ok(completed(false));
    }
    let base = super::amounts::signed_value(state, catalog, entry, amount)?;
    let changed = layers::set_source_characteristics_for_duration(
        state,
        catalog,
        subject,
        Some(base),
        Some(base),
        Some(vec![CardType::Creature]),
        None,
        Some(vec![subtype.into()]),
        keywords.to_vec(),
        true,
        false,
        false,
        Duration::UntilEndOfTurn,
    )?;
    Ok(completed(changed))
}
