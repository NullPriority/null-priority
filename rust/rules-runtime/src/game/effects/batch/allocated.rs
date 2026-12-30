//! Bind declared damage shares to the existing canonical simultaneous batch.

use super::super::{amounts, bindings, invalid_state};
use super::{damage_proposals_from_targets, damage_source_or, damage_target_from_wire};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::allocated_damage::AllocatedDamage;
use crate::game::events::{DamageProposal, DamageSource, DamageTarget};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

/// The action owner supplies the exact original group and a positionally
/// retained current validity result. No vanished target donates its share.
pub(crate) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operand: &AllocatedDamage,
) -> Result<Vec<DamageProposal>, Error> {
    let receipt = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("allocated damage has no actual spell declaration"))?;
    if receipt.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(receipt.ability.as_str())
    {
        return Err(invalid_state(
            "allocated damage does not belong to this cast receipt",
        ));
    }
    let ability = super::super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("allocated damage has no bound ability"))?;
    let group = ability
        .target_groups
        .iter()
        .find(|item| item.id == operand.group())
        .ok_or_else(|| invalid_state("allocated damage missing its authored target group"))?;
    let announced = crate::game::actions::bound_group(
        &receipt.declaration.target_groups,
        &entry.object.targets,
        group.id,
    )?;
    let view = bindings::target_context(entry);
    let surviving = announced
        .iter()
        .map(|target| {
            if !crate::game::actions::target_is_legal(
                state,
                catalog,
                view,
                &group.requirement,
                target,
            )? {
                return Ok(None);
            }
            damage_target_from_wire(*target, "allocated damage has a non-damageable target")
                .map(Some)
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let count = u16::try_from(surviving.len())
        .map_err(|_| invalid_state("announced target group exceeds its compiled limit"))?;
    let doses = operand.doses(&receipt.declaration, count, |amount| {
        amounts::magnitude(state, catalog, entry, amount)
    })?;
    let source = damage_source_or(state, catalog, entry, || {
        invalid_state("allocated damage lost its exact source facts")
    })?;
    Ok(proposals(source, &surviving, &doses))
}

fn proposals(
    source: DamageSource,
    surviving: &[Option<DamageTarget>],
    doses: &[u32],
) -> Vec<DamageProposal> {
    damage_proposals_from_targets(
        source,
        surviving
            .iter()
            .zip(doses)
            .filter_map(|(receiver, &amount)| receiver.map(|target| (target, amount))),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::events::DamageKeywords;
    use crate::game::state::SeatId;

    #[test]
    fn invalid_target_drops_its_share_without_rebalancing() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let target = DamageTarget::Player(SeatId(2));
        let proposed = proposals(source, &[None, Some(target)], &[1, 2]);
        assert_eq!(proposed.len(), 1);
        assert_eq!(proposed[0].target, target);
        assert_eq!(proposed[0].amount, 2);
        assert!(proposals(source, &[None, None], &[1, 2]).is_empty());
    }
}
