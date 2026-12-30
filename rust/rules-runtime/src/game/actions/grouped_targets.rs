//! Shared authored target groups, exact occurrence allocation and quoted dependent lanes.

use std::collections::BTreeSet;

use super::payment::{QuoteDomainUpdate, invalid_selection, number_range_slot, single_number};
use super::targets::group_candidates;
use super::{TargetContext, choice_values};
use crate::game::artifacts::action_targets::{
    DamageShare, DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
};
use crate::game::artifacts::cost::{CostSlotId, DeclaredAddon};
use crate::game::events::Trigger;
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::locked_allocation::{
    AllocatedTarget, IssuedAllocation, QuantityRule, validate_locked_allocation,
};
use crate::game::scheduler::replies::ReplyCompleteness;
use crate::game::state::{SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DeclarationSlot {
    Mode,
    X,
    TargetGroup(TargetGroupId),
    DamageShare {
        group: TargetGroupId,
        occurrence: u16,
    },
    Addon(CostSlotId),
    PriceOption,
}

pub(super) fn parse_canonical_u16(value: &str) -> Option<u16> {
    if value.is_empty()
        || !value.bytes().all(|byte| byte.is_ascii_digit())
        || (value.len() > 1 && value.starts_with('0'))
    {
        return None;
    }
    value.parse().ok()
}

pub fn declaration_slot(slot: &str) -> Option<DeclarationSlot> {
    if slot == "mode" {
        return Some(DeclarationSlot::Mode);
    }
    if slot == "x" {
        return Some(DeclarationSlot::X);
    }
    if slot == "price_option" {
        return Some(DeclarationSlot::PriceOption);
    }
    if let Some(group) = slot.strip_prefix("target_group_") {
        return Some(DeclarationSlot::TargetGroup(TargetGroupId(
            parse_canonical_u16(group)?,
        )));
    }
    if let Some(addon) = slot.strip_prefix("addon_") {
        return Some(DeclarationSlot::Addon(CostSlotId(parse_canonical_u16(
            addon,
        )?)));
    }
    let (group, occurrence) = slot.strip_prefix("share_")?.split_once('_')?;
    Some(DeclarationSlot::DamageShare {
        group: TargetGroupId(parse_canonical_u16(group)?),
        occurrence: parse_canonical_u16(occurrence)?,
    })
}

fn target_slot(group: TargetGroupId) -> String {
    format!("target_group_{}", group.0)
}
fn share_slot(group: TargetGroupId, occurrence: u16) -> String {
    format!("share_{}_{occurrence}", group.0)
}
pub(super) fn addon_slot(slot: CostSlotId) -> String {
    format!("addon_{}", slot.0)
}

#[derive(Default)]
pub(super) struct GroupAnnouncement {
    pub targets: Vec<Target>,
    pub groups: Vec<DeclaredTargetGroup>,
    pub shares: Vec<DamageShare>,
}

pub(super) struct GroupQuote {
    pub next: Vec<ChoiceSlot>,
    pub updates: Vec<QuoteDomainUpdate>,
    pub complete: bool,
}

fn group_bounds(count: TargetCount, addons: &[DeclaredAddon]) -> Result<Option<(u16, u16)>, Error> {
    match count {
        TargetCount::Fixed(count) => Ok(Some((count, count))),
        TargetCount::Range { minimum, maximum } => Ok(Some((minimum, maximum))),
        TargetCount::PaidAddon { slot, base } => {
            let Some(addon) = addons.iter().find(|addon| addon.slot == slot) else {
                return Ok(None);
            };
            let count = u16::try_from(addon.repetitions)
                .ok()
                .and_then(|n| base.checked_add(n))
                .ok_or_else(|| invalid("Paid repetitions exceed legal target cardinality"))?;
            Ok(Some((count, count)))
        }
    }
}

fn group_floor(count: TargetCount) -> u16 {
    match count {
        TargetCount::Fixed(count) => count,
        TargetCount::Range { minimum, .. } => minimum,
        TargetCount::PaidAddon { base, .. } => base,
    }
}

fn controller(state: &State, target: Target) -> Option<SeatId> {
    let Target::Object { object } = target else {
        return None;
    };
    state.object(object).ok().map(|card| card.controller)
}

fn capacity(state: &State, group: &TargetGroup, options: &[Target]) -> u16 {
    let capacity = if group.distinct_controllers {
        options
            .iter()
            .filter_map(|&target| controller(state, target))
            .collect::<BTreeSet<_>>()
            .len()
    } else {
        options.len()
    };
    u16::try_from(capacity).unwrap_or(u16::MAX)
}

pub(super) fn addon_target_ceiling(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    groups: &[TargetGroup],
    slot: CostSlotId,
) -> Result<Option<u32>, Error> {
    let mut ceiling = None;
    for group in groups {
        if let TargetCount::PaidAddon {
            slot: requested,
            base,
        } = group.count
        {
            if requested != slot {
                continue;
            }
            let options = group_candidates(frame, context, None, &group.requirement)?;
            let remaining =
                u32::from(capacity(frame.state(), group, &options).saturating_sub(base));
            ceiling = Some(ceiling.map_or(remaining, |prior: u32| prior.min(remaining)));
        }
    }
    Ok(ceiling)
}

fn targets_choice(
    group: TargetGroupId,
    minimum: u16,
    maximum: u16,
    options: &[Target],
) -> ChoiceSlot {
    ChoiceSlot {
        id: target_slot(group),
        min: minimum,
        max: maximum,
        options: options
            .iter()
            .copied()
            .map(|target| ChoiceValue::Target { target })
            .collect(),
    }
}

fn share_choice(group: TargetGroupId, occurrence: u16, maximum: u32, required: bool) -> ChoiceSlot {
    number_range_slot(
        share_slot(group, occurrence),
        u16::from(required),
        1,
        maximum,
        Some(maximum),
    )
}

pub(super) fn group_slots(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut slots = Vec::new();
    for group in groups {
        let options = group_candidates(frame, context, trigger, &group.requirement)?;
        let minimum = group_floor(group.count);
        let capacity = capacity(frame.state(), group, &options);
        let maximum = match group.count {
            TargetCount::Fixed(count) => count.min(capacity),
            TargetCount::Range { maximum, .. } => maximum.min(capacity),
            TargetCount::PaidAddon { .. } => capacity,
        };
        if maximum < minimum {
            return Ok(None);
        }
        slots.push(targets_choice(group.id, minimum, maximum, &options));
        if let Some(total) = group.division {
            slots.extend(
                (0..maximum).map(|occurrence| share_choice(group.id, occurrence, total, false)),
            );
        }
    }
    Ok(Some(slots))
}

fn selected_targets(
    state: &State,
    group: &TargetGroup,
    options: &[Target],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let mut seen = BTreeSet::new();
    let mut controllers = BTreeSet::new();
    choice_values(selection, &target_slot(group.id))
        .iter()
        .map(|value| {
            let ChoiceValue::Target { target } = value else {
                return Err(invalid("Expected an issued group target"));
            };
            if !options.contains(target) || !seen.insert(*target) {
                return Err(invalid(
                    "A grouped target is repeated or outside the actual offered domain",
                ));
            }
            if group.distinct_controllers
                && controller(state, *target).is_none_or(|seat| !controllers.insert(seat))
            {
                return Err(invalid(
                    "This target group requires distinct current controllers",
                ));
            }
            Ok(*target)
        })
        .collect()
}

fn shares_in(
    group: &TargetGroup,
    count: u16,
    selection: &Selection,
) -> Result<Vec<Option<u32>>, Error> {
    for input in &selection.choices {
        if let Some(DeclarationSlot::DamageShare {
            group: id,
            occurrence,
        }) = declaration_slot(&input.slot)
        {
            if id == group.id && (group.division.is_none() || occurrence >= count) {
                return Err(invalid("A share names an inactive target occurrence"));
            }
        }
    }
    if group.division.is_none() {
        return Ok(Vec::new());
    }
    (0..count)
        .map(|occurrence| {
            match single_number(
                selection,
                &share_slot(group.id, occurrence),
                "A damage share must be one positive fixed quantity",
            )? {
                None => Ok(None),
                Some(value) if value > 0 => Ok(Some(value)),
                Some(_) => Err(invalid(
                    "A damage share must be one positive fixed quantity",
                )),
            }
        })
        .collect()
}

pub(super) fn quote_groups(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
    addons: &[DeclaredAddon],
    selection: &Selection,
) -> Result<GroupQuote, Error> {
    let mut quote = GroupQuote {
        next: Vec::new(),
        updates: Vec::new(),
        complete: true,
    };
    for group in groups {
        let Some((minimum, authored_maximum)) = group_bounds(group.count, addons)? else {
            if !choice_values(selection, &target_slot(group.id)).is_empty() {
                return Err(invalid("Choose the repeatable price before its targets"));
            }
            quote.complete = false;
            quote
                .updates
                .push(QuoteDomainUpdate::inactive(target_slot(group.id)));
            continue;
        };
        let options = group_candidates(frame, context, trigger, &group.requirement)?;
        let group_capacity = capacity(frame.state(), group, &options);
        let maximum = authored_maximum.min(group_capacity);
        let selected = selected_targets(frame.state(), group, &options, selection)?;
        let count =
            u16::try_from(selected.len()).map_err(|_| invalid("Target count out of range"))?;
        if maximum < minimum || count > maximum {
            return Err(invalid("Selected target count exceeds the authored group"));
        }
        let offered = targets_choice(group.id, minimum, maximum, &options);
        quote.updates.push(QuoteDomainUpdate::constrained(&offered));
        if count < minimum {
            quote.complete = false;
            quote.next.push(offered);
        }
        let Some(total) = group.division else {
            shares_in(group, count, selection)?;
            continue;
        };
        let shares = shares_in(group, count, selection)?;
        let assigned = shares
            .iter()
            .flatten()
            .try_fold(0u32, |sum, &value| sum.checked_add(value))
            .ok_or_else(|| invalid("Damage shares exceed the fixed total"))?;
        let missing = shares.iter().filter(|value| value.is_none()).count() as u32;
        let remaining = total
            .checked_sub(assigned)
            .filter(|rest| *rest >= missing)
            .ok_or_else(|| invalid("Damage shares cannot complete the fixed total"))?;
        let original_maximum = match group.count {
            TargetCount::Fixed(count) => count,
            TargetCount::Range { maximum, .. } => maximum,
            TargetCount::PaidAddon { .. } => {
                return Err(invalid("Division groups require fixed authored bounds"));
            }
        }
        .min(group_capacity);
        for occurrence in 0..original_maximum {
            if occurrence >= count {
                quote
                    .updates
                    .push(QuoteDomainUpdate::inactive(share_slot(group.id, occurrence)));
                continue;
            }
            let selected = shares[usize::from(occurrence)];
            let maximum = remaining - missing + selected.unwrap_or(1);
            let slot = share_choice(group.id, occurrence, maximum, true);
            quote.updates.push(QuoteDomainUpdate::constrained(&slot));
            if selected.is_none() {
                quote.next.push(slot);
            }
        }
        if missing != 0 || remaining != 0 {
            quote.complete = false;
        }
        if missing == 0 && remaining != 0 {
            if count >= maximum {
                return Err(invalid(
                    "The remaining division needs another target or a larger share",
                ));
            }
            if count >= minimum {
                quote
                    .next
                    .push(targets_choice(group.id, minimum, maximum, &options));
            }
        }
    }
    Ok(quote)
}

pub(super) fn announce_groups(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
    addons: &[DeclaredAddon],
    selection: &Selection,
) -> Result<GroupAnnouncement, Error> {
    let mut result = GroupAnnouncement::default();
    for group in groups {
        let (minimum, maximum) = group_bounds(group.count, addons)?
            .ok_or_else(|| invalid("Missing paid addon target count"))?;
        let legal = group_candidates(frame, context, trigger, &group.requirement)?;
        let targets = selected_targets(frame.state(), group, &legal, selection)?;
        let count =
            u16::try_from(targets.len()).map_err(|_| invalid("Target count out of range"))?;
        if count < minimum || count > maximum {
            return Err(invalid("The required target group is incomplete"));
        }
        let shares = shares_in(group, count, selection)?;
        if let Some(total) = group.division {
            let allocations = targets
                .iter()
                .zip(shares)
                .map(|(&target, amount)| {
                    amount
                        .map(|amount| AllocatedTarget { target, amount })
                        .ok_or_else(|| invalid("Missing one exact divided share"))
                })
                .collect::<Result<Vec<_>, Error>>()?;
            validate_locked_allocation(
                IssuedAllocation {
                    targets: &legal,
                    minimum: minimum.into(),
                    maximum: maximum.into(),
                    quantity: QuantityRule::Divide { total },
                },
                &allocations,
                ReplyCompleteness::Complete,
            )?;
            result
                .shares
                .extend(
                    allocations
                        .iter()
                        .zip(0..count)
                        .map(|(share, occurrence)| DamageShare {
                            group: group.id,
                            occurrence,
                            amount: share.amount,
                        }),
                );
        }
        let controllers = if group.distinct_controllers {
            targets
                .iter()
                .map(|&target| {
                    controller(frame.state(), target)
                        .ok_or_else(|| invalid("Missing exact target controller role"))
                })
                .collect::<Result<Vec<_>, _>>()?
        } else {
            Vec::new()
        };
        result.targets.extend(targets);
        result.groups.push(DeclaredTargetGroup {
            group: group.id,
            count,
            controllers,
        });
    }
    Ok(result)
}

/// Immutable groups are verified against authored scope before a restored item
/// is admitted. Current target legality is rechecked separately on resolution.
pub fn bound_group<'a>(
    groups: &[DeclaredTargetGroup],
    targets: &'a [Target],
    wanted: TargetGroupId,
) -> Result<&'a [Target], Error> {
    let mut start = 0;
    let mut found = None;
    let mut previous = None;
    for group in groups {
        if previous.is_some_and(|id| id >= group.group) {
            return Err(invalid("Target groups do not follow authored order"));
        }
        let end = start + usize::from(group.count);
        let target_slice = targets
            .get(start..end)
            .ok_or_else(|| invalid("Target group lacks its committed occurrences"))?;
        if group.group == wanted {
            found = Some(target_slice);
        }
        previous = Some(group.group);
        start = end;
    }
    if start != targets.len() {
        return Err(invalid("Unbound target occurrences remain"));
    }
    found.ok_or_else(|| invalid("Missing committed target group"))
}

pub(super) fn validate_locked_groups(
    authored: &[TargetGroup],
    declared: &[DeclaredTargetGroup],
    targets: &[Target],
    addons: &[DeclaredAddon],
    shares: &[DamageShare],
) -> Result<(), Error> {
    if authored.len() != declared.len() {
        return Err(invalid("Saved cast lacks its exact target group list"));
    }
    let mut ordered_shares = shares.iter();
    let mut target_start = 0usize;
    let mut previous = None;
    for (group, scoped) in authored.iter().zip(declared) {
        if previous.is_some_and(|id| id >= scoped.group) {
            return Err(invalid("Target groups do not follow authored order"));
        }
        let (minimum, maximum) = group_bounds(group.count, addons)?
            .ok_or_else(|| invalid("Saved target group lost its paid count"))?;
        let target_end = target_start + usize::from(scoped.count);
        let scoped_targets = targets
            .get(target_start..target_end)
            .ok_or_else(|| invalid("Target group lacks its committed occurrences"))?;
        previous = Some(scoped.group);
        target_start = target_end;
        if scoped.group != group.id
            || !(minimum..=maximum).contains(&scoped.count)
            || scoped_targets.iter().collect::<BTreeSet<_>>().len() != scoped_targets.len()
            || (group.distinct_controllers
                && (scoped.controllers.len() != usize::from(scoped.count)
                    || scoped.controllers.iter().collect::<BTreeSet<_>>().len()
                        != scoped.controllers.len()))
            || (!group.distinct_controllers && !scoped.controllers.is_empty())
        {
            return Err(invalid(
                "Saved declaration changed the authored target group",
            ));
        }
        if let Some(total) = group.division {
            let alloc = scoped_targets
                .iter()
                .zip(0..scoped.count)
                .map(|(&target, occurrence)| {
                    let share = ordered_shares
                        .next()
                        .filter(|share| share.group == group.id && share.occurrence == occurrence)
                        .ok_or_else(|| invalid("Saved allocation lost its target occurrence"))?;
                    Ok(AllocatedTarget {
                        target,
                        amount: share.amount,
                    })
                })
                .collect::<Result<Vec<_>, Error>>()?;
            validate_locked_allocation(
                IssuedAllocation {
                    targets: scoped_targets,
                    minimum: minimum.into(),
                    maximum: maximum.into(),
                    quantity: QuantityRule::Divide { total },
                },
                &alloc,
                ReplyCompleteness::Complete,
            )?;
        }
    }
    if target_start != targets.len() || ordered_shares.next().is_some() {
        return Err(invalid("Saved grouped declaration retains unbound values"));
    }
    Ok(())
}

fn invalid(detail: &str) -> Error {
    invalid_selection(detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::action_targets::TargetRequirement;
    use crate::game::artifacts::ObjectPredicate;
    use crate::game::state::{ObjectId, ObjectRef, Zone};

    #[test]
    fn parse_canonical_u16_rejects_noncanonical_forms() {
        assert_eq!(parse_canonical_u16("0"), Some(0));
        assert_eq!(parse_canonical_u16("12"), Some(12));
        for bad in ["", "00", "01", "+1", "-1", "65536", "1a"] {
            assert_eq!(parse_canonical_u16(bad), None, "{bad:?}");
        }
        assert_eq!(
            declaration_slot("target_group_01"),
            None
        );
        assert_eq!(
            declaration_slot("target_group_1"),
            Some(DeclarationSlot::TargetGroup(TargetGroupId(1)))
        );
        assert_eq!(
            declaration_slot("share_2_3"),
            Some(DeclarationSlot::DamageShare {
                group: TargetGroupId(2),
                occurrence: 3,
            })
        );
    }

    #[test]
    fn validate_locked_groups_handles_up_to_and_distinct_controllers() {
        let authored = [TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            },
            count: TargetCount::up_to(2),
            division: None,
            distinct_controllers: true,
        }];
        let t1 = Target::Object {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
        };
        let t2 = Target::Object {
            object: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
        };
        // Zero targets legal for up_to.
        assert!(
            validate_locked_groups(
                &authored,
                &[DeclaredTargetGroup {
                    group: TargetGroupId(0),
                    count: 0,
                    controllers: Vec::new(),
                }],
                &[],
                &[],
                &[],
            )
            .is_ok()
        );
        // Two targets with distinct controllers legal.
        assert!(
            validate_locked_groups(
                &authored,
                &[DeclaredTargetGroup {
                    group: TargetGroupId(0),
                    count: 2,
                    controllers: vec![SeatId(1), SeatId(2)],
                }],
                &[t1, t2],
                &[],
                &[],
            )
            .is_ok()
        );
        // Duplicate controller rejected.
        assert!(
            validate_locked_groups(
                &authored,
                &[DeclaredTargetGroup {
                    group: TargetGroupId(0),
                    count: 2,
                    controllers: vec![SeatId(1), SeatId(1)],
                }],
                &[t1, t2],
                &[],
                &[],
            )
            .is_err()
        );
        // Missing controller entry rejected.
        assert!(
            validate_locked_groups(
                &authored,
                &[DeclaredTargetGroup {
                    group: TargetGroupId(0),
                    count: 1,
                    controllers: Vec::new(),
                }],
                &[t1],
                &[],
                &[],
            )
            .is_err()
        );
    }
}
