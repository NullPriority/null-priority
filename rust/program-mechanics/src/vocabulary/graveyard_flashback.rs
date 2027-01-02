//! Immutable graveyard flashback program contracts.

use crate::artifacts::Operation;
use crate::artifacts::cost::CastModeLimitCondition;
use crate::artifacts::cost::ModeId;
use crate::artifacts::instruction::CastPermissionGrant;
use crate::artifacts::instruction::OptionalHandRedrawPlan;

pub fn modal_grant_mode(ability: &crate::artifacts::AbilityDefinition) -> Option<ModeId> {
    if !matches!(ability.kind, crate::artifacts::AbilityKind::Spell)
        || ability.allow_repeat_modes || ability.effective_mode_bounds() != Some((1, 2))
        || !ability.costs.as_ref().and_then(|cost| cost.cast_mode_limit)
            .is_some_and(|limit| limit.condition == CastModeLimitCondition::ControlsCommander)
    {
        return None;
    }
    let [redraw, grant] = ability.modes.as_slice() else { return None; };
    if [redraw, grant].iter().any(|mode| !mode.targets.is_empty() || !mode.target_groups.is_empty())
        || !matches!(redraw.instructions.as_slice(), [Operation::OptionalWholeHandRedraw {
            plan: OptionalHandRedrawPlan::Table { draw: 5, damage_to_discarding_opponents: None },
        }])
        || !matches!(grant.instructions.as_slice(), [Operation::GrantCastPermission {
            grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target: None },
        }])
    {
        return None;
    }
    Some(grant.id)
}
