//! Immutable ninjutsu program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardType;
use crate::artifacts::CombatStateFilter;
use crate::artifacts::ControllerRelation;
use crate::artifacts::activation::ActivationAccess;
use crate::artifacts::activation::ActivationResult;
use crate::artifacts::activation::ActivationSpec;
use crate::artifacts::selected_cost::PayerAccess;
use crate::artifacts::selected_cost::SelectedCost;
use crate::artifacts::selected_cost::SelectedOperation;
use crate::artifacts::selected_cost::SourceRelation;
use np_game_types::object::Zone;

pub fn is_ninjutsu_activation(spec: &ActivationSpec) -> bool {
    if !matches!(
        spec.access,
        ActivationAccess::HandOwner | ActivationAccess::HandOrCommandOwner
    ) || spec.result != ActivationResult::Stack
        || spec.cost.tap_source
        || spec.cost.sacrifice_source
        || spec.cost.exile_source
        || spec.cost.discard_source
        || spec.cost.life_payment > 0
        || spec.cost.energy_payment > 0
        || spec.cost.loyalty_delta.is_some()
        || spec.cost.crew_power.is_some()
        || spec.cost.station.is_some()
    {
        return false;
    }
    let Some(SelectedCost {
        operation: SelectedOperation::ReturnToOwnerHand,
        access: PayerAccess::ControlledBattlefield,
        source_relation: SourceRelation::Another,
        count: 1,
        predicate: Some(predicate),
    }) = &spec.cost.selected_cost
    else {
        return false;
    };
    predicate.zones == [Zone::Battlefield]
        && predicate.controller == ControllerRelation::Any
        && predicate.owner.is_none()
        && predicate.types_all == [CardType::Creature]
        && predicate.combat_state == Some(CombatStateFilter::UnblockedAttacking)
}

pub fn ability_is_ninjutsu(ability: &AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation } if is_ninjutsu_activation(activation))
}
