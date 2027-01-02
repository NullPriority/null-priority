//! Immutable child cast program contracts.

use crate::artifacts::AbilityDefinition;

pub fn supports_declarations(ability: &AbilityDefinition) -> bool {
    use crate::artifacts::target_plan::is_distinct_tap_state_pair;
    use crate::artifacts::{Operation, TargetGroup};

    let cipher_pair = ability.targets.is_empty()
        && ability.target_groups.as_slice() == TargetGroup::distinct_permanent_pair().as_slice()
        && matches!(ability.instructions.last(), Some(Operation::EncodeCipher))
        && is_distinct_tap_state_pair(&ability.instructions);
    !ability.has_mode_shape()
        && (ability.target_groups.is_empty() || cipher_pair)
        && supports_price(ability, false)
}

pub fn supports_price(ability: &AbilityDefinition, ordinary_mana_choices: bool) -> bool {
    ability.costs.as_ref().is_none_or(|cost| {
        cost.objects.is_empty()
            && cost.kicker_object.is_none()
            && cost.payment_modifiers.is_empty()
            && cost.random_discard == 0
            && !cost.announced_x_objects
            && !cost.has_announced_x_life()
            && cost.gift.is_none()
            && (ordinary_mana_choices || (cost.kicker.is_none() && cost.entwine.is_none()))
            && cost.addons.is_empty()
            && cost.conspire.is_empty()
            && cost.casualty.is_empty()
            && cost.replicate.is_none()
            && cost.bargain.is_none()
            && cost.paid_entry_copy.is_none()
            && cost.mode_mana_prices.is_none()
            && cost.escalate.is_none()
    })
}
