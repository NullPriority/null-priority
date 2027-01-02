//! Immutable activation program contracts.

use crate::artifacts::AbilityKind;
use crate::artifacts::ActivationResult;

pub fn stack_activation(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Activated { activation } | AbilityKind::GrantedEquip { activation }
            if activation.result == ActivationResult::Stack
    )
}
