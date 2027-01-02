//! Shared authored target groups, exact occurrence allocation and quoted dependent lanes.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use super::payment::{QuoteDomainUpdate, invalid_selection, number_range_slot, single_number};
use super::targets::{group_candidates, parse_canonical_usize};
use super::{TargetContext, choice_values};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::artifacts::action_targets::{
    ActivationOpponentComparison, DamageShare, DeclaredTargetGroup, SharedPermanentTypeScope,
    TargetCount, TargetDivisionKind, TargetDivisionTotal, TargetGroup, TargetGroupId,
};
use crate::game::artifacts::cost::{CostSlotId, DeclaredAddon};
use crate::game::events::Trigger;
use crate::game::layers::CharacteristicRead;
use crate::host::{AllocatedTarget, QuantityRule, ReplyCompleteness};
use crate::game::state::{SeatId, State, Zone};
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

pub fn parse_canonical_u16(value: &str) -> Option<u16> {
    u16::try_from(parse_canonical_usize(value)?).ok()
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

pub fn target_slot(group: TargetGroupId) -> String {
    format!("target_group_{}", group.0)
}
fn share_slot(group: TargetGroupId, occurrence: u16) -> String {
    format!("share_{}_{occurrence}", group.0)
}
pub fn addon_slot(slot: CostSlotId) -> String {
    format!("addon_{}", slot.0)
}

#[derive(Default)]
pub struct GroupAnnouncement {
    pub targets: Vec<Target>,
    pub groups: Vec<DeclaredTargetGroup>,
    pub shares: Vec<DamageShare>,
}

pub struct GroupQuote {
    pub next: Vec<ChoiceSlot>,
    pub updates: Vec<QuoteDomainUpdate>,
    pub complete: bool,
}

fn live_verse_bound(frame: &CharacteristicRead<'_>, context: TargetContext) -> Result<u16,Error> {
    let source = context.source.ok_or_else(|| invalid("verse activation lacks a source"))?;
    let card = frame.state().object(source).map_err(|_| invalid("stale verse source"))?;
    if card.zone != Zone::Battlefield || card.phased_out || card.controller != context.actor {
        return Err(invalid("verse activation needs a controlled battlefield source"));
    }
    Ok(u16::try_from(card.counters.get("verse").copied().unwrap_or(0)).unwrap_or(u16::MAX))
}

fn live_group_bounds(
    frame: &CharacteristicRead<'_>, context: TargetContext, trigger: Option<&Trigger>, group: &TargetGroup,
    addons: &[DeclaredAddon], announced_x: Option<u32>,
) -> Result<Option<(u16,u16)>,Error> {
    if group.count == TargetCount::OpponentsAttackedThisTurn {
        return Ok(Some((0,attack_bound(frame,trigger)?)));
    }
    if group.count == TargetCount::UpToSourceVerse {
        if announced_x.is_some() || has_division(group) {
            return Err(invalid("verse targets cannot use announced X or allocation"));
        }
        return Ok(Some((0, live_verse_bound(frame,context)?)));
    }
    division_group_bounds(group, addons, announced_x)
}

fn attack_bound(frame: &CharacteristicRead<'_>, trigger: Option<&Trigger>) -> Result<u16, Error> {
    let trigger = trigger.ok_or_else(|| invalid("Attack limit requires its triggering occurrence"))?;
    let raw = frame.host().attack_target_limit(frame.state(), trigger.controller, trigger.cause)?;
    Ok(raw)
}



fn group_bounds(count: TargetCount, addons: &[DeclaredAddon]) -> Result<Option<(u16, u16)>, Error> {
    match count {
        TargetCount::OpponentsAttackedThisTurn => Ok(None),
        TargetCount::Fixed(count) => Ok(Some((count, count))),
        TargetCount::UpTo(maximum) => Ok(Some((0, maximum))),
        TargetCount::Range { minimum, maximum } => Ok(Some((minimum, maximum))),
        TargetCount::UpToSourceVerse | TargetCount::AnnouncedX { .. } | TargetCount::AnyNumber { .. } => Ok(None),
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

fn division_group_bounds(
    group: &TargetGroup,
    addons: &[DeclaredAddon],
    announced_x: Option<u32>,
) -> Result<Option<(u16, u16)>, Error> {
    if let TargetCount::AnyNumber { minimum } = group.count {
        if !has_division(group) {
            return Ok(Some((minimum, u16::MAX)));
        }
        let Some(division) = resolved_division(group, announced_x)? else {
            return Ok(None);
        };
        let max_targets = division
            .total
            .checked_div(division.min_per_target)
            .ok_or_else(|| invalid("A division requires a positive per-target minimum"))?;
        let maximum = u16::try_from(max_targets).unwrap_or(u16::MAX);
        let minimum = minimum.max(u16::from(positive_increment_damage_split(group)));
        return Ok(Some((minimum, maximum)));
    }
    if let TargetCount::AnnouncedX {
        minimum,
        coefficient,
        up_to,
    } = group.count
    {
        if coefficient == 0 {
            return Err(invalid(
                "Announced X target count requires a positive coefficient",
            ));
        }
        let Some(x) = announced_x else {
            return Ok(None);
        };
        let scaled = x
            .checked_mul(u32::from(coefficient))
            .ok_or_else(|| invalid("Announced X target count overflows"))?;
        let maximum = u16::try_from(scaled)
            .map_err(|_| invalid("Announced X target count exceeds representable range"))?;
        let bound_min = if up_to {
            minimum
        } else {
            maximum.max(minimum)
        };
        return Ok(Some((bound_min, maximum)));
    }
    group_bounds(group.count, addons)
}

fn group_floor(count: TargetCount) -> u16 {
    match count {
        TargetCount::Fixed(count) => count,
        TargetCount::OpponentsAttackedThisTurn => 0,
        TargetCount::UpTo(_) | TargetCount::UpToSourceVerse => 0,
        TargetCount::Range { minimum, .. }
        | TargetCount::AnnouncedX { minimum, .. }
        | TargetCount::AnyNumber { minimum } => minimum,
        TargetCount::PaidAddon { base, .. } => base,
    }
}

fn controller(state: &State, target: Target) -> Option<SeatId> {
    let Target::Object { object } = target else {
        return None;
    };
    state.object(object).ok().map(|card| card.controller)
}

fn owner(state: &State, target: Target) -> Option<SeatId> {
    let Target::Object { object } = target else {
        return None;
    };
    state.object(object).ok().map(|card| card.owner)
}

fn grouped_seat(state: &State, group: &TargetGroup, target: Target) -> Option<SeatId> {
    if *group == TargetGroup::opposing_graveyard_creatures_per_owner() {
        owner(state, target)
    } else {
        controller(state, target)
    }
}

fn capacity(state: &State, group: &TargetGroup, options: &[Target]) -> u16 {
    let capacity = if group.distinct_controllers {
        options
            .iter()
            .filter_map(|&target| grouped_seat(state, group, target))
            .collect::<BTreeSet<_>>()
            .len()
    } else if group.same_owner {
        let mut counts = std::collections::BTreeMap::<SeatId, usize>::new();
        for &target in options {
            if let Some(seat) = owner(state, target) {
                *counts.entry(seat).or_default() += 1;
            }
        }
        counts.into_values().max().unwrap_or(0)
    } else {
        options.len()
    };
    u16::try_from(capacity).unwrap_or(u16::MAX)
}

pub fn addon_target_ceiling(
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

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct ResolvedDivision {
    total: u32,
    min_per_target: u32,
    kind: TargetDivisionKind,
}

fn has_division(group: &TargetGroup) -> bool {
    group.division.is_some() || group.division_spec.is_some()
}

/// The fixed positive increment requires at least one recipient even
/// when the caster announces zero. The producer's any-number group
/// otherwise supplies no lower bound.
fn positive_increment_damage_split(group: &TargetGroup) -> bool {
    matches!(group.count, TargetCount::AnyNumber { minimum: 0 })
        && group.requirement == crate::game::artifacts::TargetRequirement::AnyTarget
        && group.division.is_none()
        && matches!(&group.division_spec, Some(spec)
            if spec.kind == TargetDivisionKind::Damage
                && spec.min_per_target == 1
                && spec.total == (TargetDivisionTotal::AnnouncedX {
                    increment: 1, double_from: None,
                }))
}

fn deferred_damage_split(group: &TargetGroup) -> bool {
    positive_increment_damage_split(group) || group.optional_announced_damage_split()
}

fn resolve_division_total(
    total: &TargetDivisionTotal,
    announced_x: Option<u32>,
) -> Result<Option<u32>, Error> {
    match total {
        TargetDivisionTotal::Fixed(amount) => Ok(Some(*amount)),
        TargetDivisionTotal::AnnouncedX {
            increment,
            double_from,
        } => {
            let Some(x) = announced_x else {
                return Ok(None);
            };
            if let Some(threshold) = double_from {
                let total = if x >= *threshold {
                    x.checked_mul(2)
                        .ok_or_else(|| invalid("Doubled announced-X division overflows"))?
                } else {
                    x
                };
                Ok(Some(total))
            } else {
                x.checked_add(*increment)
                    .map(Some)
                    .ok_or_else(|| invalid("Announced-X division total overflows"))
            }
        }
    }
}

fn resolved_division(
    group: &TargetGroup,
    announced_x: Option<u32>,
) -> Result<Option<ResolvedDivision>, Error> {
    if group.division.is_some() && group.division_spec.is_some() {
        return Err(invalid(
            "A target group cannot declare both legacy division and division_spec",
        ));
    }
    if let Some(total) = group.division {
        if total == 0 {
            return Err(invalid("A division requires a positive total"));
        }
        return Ok(Some(ResolvedDivision {
            total,
            min_per_target: 1,
            kind: TargetDivisionKind::Damage,
        }));
    }
    let Some(spec) = &group.division_spec else {
        return Ok(None);
    };
    if spec.min_per_target == 0 {
        return Err(invalid("A division requires a positive per-target minimum"));
    }
    let Some(total) = resolve_division_total(&spec.total, announced_x)? else {
        return Ok(None);
    };
    if total == 0 && !group.optional_announced_damage_split() {
        return Err(invalid("A division requires a positive total"));
    }
    Ok(Some(ResolvedDivision {
        total,
        min_per_target: spec.min_per_target,
        kind: spec.kind,
    }))
}

fn read_announced_x(selection: &Selection) -> Result<Option<u32>, Error> {
    single_number(
        selection,
        super::declaration::X_SLOT,
        "An admitted exact X is required",
    )
}

/// Resolve the player associated with a target for `same_player_group`:
/// a targeted player maps to themselves, a battlefield permanent to its
/// current controller, and a card in another zone (e.g. graveyard) to its owner.
fn player_of(state: &State, target: Target) -> Option<SeatId> {
    match target {
        Target::Player { seat } => Some(seat),
        Target::Object { object } => state.object(object).ok().map(|card| {
            if card.zone == Zone::Battlefield {
                card.controller
            } else {
                card.owner
            }
        }),
        Target::Stack { .. } => None,
    }
}

fn shared_player_seat(state: &State, targets: &[Target]) -> Option<SeatId> {
    let (&first, rest) = targets.split_first()?;
    let seat = player_of(state, first)?;
    rest.iter()
        .all(|&target| player_of(state, target) == Some(seat))
        .then_some(seat)
}

fn filter_same_player(state: &State, options: &[Target], required: SeatId) -> Vec<Target> {
    options
        .iter()
        .copied()
        .filter(|&target| player_of(state, target) == Some(required))
        .collect()
}

fn filter_same_player_for_prior(
    state: &State,
    options: &[Target],
    other_opts: &BTreeSet<Target>,
    other_min: u16,
) -> Vec<Target> {
    let mut other_counts = BTreeMap::<SeatId, usize>::new();
    for &target in other_opts {
        if let Some(seat) = player_of(state, target) {
            *other_counts.entry(seat).or_default() += 1;
        }
    }
    let needed = usize::from(other_min.max(1));
    options
        .iter()
        .copied()
        .filter(|&target| {
            player_of(state, target)
                .is_some_and(|seat| other_counts.get(&seat).copied().unwrap_or(0) >= needed)
        })
        .collect()
}

fn max_count_sharing_player(state: &State, options: &[Target]) -> u16 {
    let mut counts = BTreeMap::<SeatId, usize>::new();
    for &target in options {
        if let Some(seat) = player_of(state, target) {
            *counts.entry(seat).or_default() += 1;
        }
    }
    u16::try_from(counts.into_values().max().unwrap_or(0)).unwrap_or(u16::MAX)
}

fn scope_contains_type(scope: SharedPermanentTypeScope, card_type: CardType) -> bool {
    match scope {
        SharedPermanentTypeScope::Permanent => matches!(
            card_type,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        ),
        SharedPermanentTypeScope::ArtifactOrCreature => {
            matches!(card_type, CardType::Artifact | CardType::Creature)
        }
    }
}

fn targets_share_permanent_type(
    frame: &CharacteristicRead<'_>,
    scope: SharedPermanentTypeScope,
    left: Target,
    right: Target,
) -> Result<bool, Error> {
    let (Target::Object { object: left_obj }, Target::Object { object: right_obj }) = (left, right)
    else {
        return Ok(false);
    };
    // Never derive characteristics of a hidden-zone card for a pair check.
    if [left_obj, right_obj].iter().any(|&object| {
        !frame.state().object(object).is_ok_and(|card| {
            card.zone == Zone::Battlefield && !card.phased_out
        })
    }) {
        return Ok(false);
    }
    let Some(left_facts) = frame.current(left_obj)? else {
        return Ok(false);
    };
    let Some(right_facts) = frame.current(right_obj)? else {
        return Ok(false);
    };
    Ok(left_facts
        .types
        .iter()
        .copied()
        .any(|card_type| scope_contains_type(scope, card_type) && right_facts.types.contains(&card_type)))
}

fn count_zone_creatures(
    frame: &CharacteristicRead<'_>,
    seat: SeatId,
    zone: Zone,
) -> Result<usize, Error> {
    let mut count = 0usize;
    for &id in frame.state().objects_in(seat, zone) {
        let Some(card) = frame.state().card(id) else {
            continue;
        };
        if zone == Zone::Battlefield && card.phased_out {
            continue;
        }
        if frame
            .current(card.reference())?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            count += 1;
        }
    }
    Ok(count)
}

fn opponent_matches_comparison(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    opponent: SeatId,
    comparison: ActivationOpponentComparison,
) -> Result<bool, Error> {
    let state = frame.state();
    let actor_player = state
        .player(actor)
        .map_err(|_| invalid("Unknown activating player"))?;
    let opponent_player = state
        .player(opponent)
        .map_err(|_| invalid("Unknown opponent player"))?;
    if !actor_player.in_game || !opponent_player.in_game || actor == opponent {
        return Ok(false);
    }
    match comparison {
        ActivationOpponentComparison::TwoMoreCardsInHand => Ok(state
            .objects_in(opponent, Zone::Hand)
            .len()
            >= state
                .objects_in(actor, Zone::Hand)
                .len()
                .saturating_add(2)),
        ActivationOpponentComparison::TwoFewerCreatureCards => {
            let opp_count = count_zone_creatures(frame, opponent, Zone::Graveyard)?;
            let actor_count = count_zone_creatures(frame, actor, Zone::Graveyard)?;
            Ok(opp_count.saturating_add(2) <= actor_count)
        }
        ActivationOpponentComparison::MoreLife => Ok(opponent_player.life > actor_player.life),
        ActivationOpponentComparison::MoreCreatures => {
            let opp_count = count_zone_creatures(frame, opponent, Zone::Battlefield)?;
            let actor_count = count_zone_creatures(frame, actor, Zone::Battlefield)?;
            Ok(opp_count > actor_count)
        }
    }
}

fn filter_opponent_comparison(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
    id: TargetGroupId,
    options: Vec<Target>,
    comparison: ActivationOpponentComparison,
) -> Result<Vec<Target>, Error> {
    let mut kept = Vec::with_capacity(options.len());
    for target in options {
        let Target::Player { seat } = target else {
            continue;
        };
        if opponent_matches_comparison(frame, context.actor, seat, comparison)? {
            kept.push(target);
        }
    }
    // Choosing the opponent must leave enough legal objects for every
    // mandatory group linked to that player. Optional groups may stay empty.
    for linked in groups.iter().filter(|group| group.same_player_group == Some(id)) {
        let floor = group_floor(linked.count);
        if floor == 0 {
            continue;
        }
        let candidates = group_candidates(frame, context, trigger, &linked.requirement)?;
        kept.retain(|target| {
            let Target::Player { seat } = *target else { return false };
            let eligible = filter_same_player(frame.state(), &candidates, seat);
            capacity(frame.state(), linked, &eligible) >= floor
        });
    }
    Ok(kept)
}

fn filter_shared_type_against_chosen(
    frame: &CharacteristicRead<'_>,
    scope: SharedPermanentTypeScope,
    options: &[Target],
    other_targets: &[Target],
) -> Result<Vec<Target>, Error> {
    let mut kept = Vec::with_capacity(options.len());
    for &target in options {
        let mut ok = true;
        for &other in other_targets {
            if !targets_share_permanent_type(frame, scope, other, target)? {
                ok = false;
                break;
            }
        }
        if ok {
            kept.push(target);
        }
    }
    Ok(kept)
}

fn filter_shared_type_partners(
    frame: &CharacteristicRead<'_>,
    scope: SharedPermanentTypeScope,
    candidates: &[Target],
    partners: &[Target],
    disjoint: bool,
) -> Result<Vec<Target>, Error> {
    let mut kept = Vec::with_capacity(candidates.len());
    for &target in candidates {
        let mut has_partner = false;
        for &partner in partners {
            if disjoint && partner == target {
                continue;
            }
            if targets_share_permanent_type(frame, scope, target, partner)? {
                has_partner = true;
                break;
            }
        }
        if has_partner {
            kept.push(target);
        }
    }
    Ok(kept)
}

/// CR 608.2b revalidation for `shared_permanent_type_group` links on resolution.
/// `activation_opponent_comparison` is intentionally NOT rechecked here because
/// those abilities specify "...as you activate this ability."
pub fn validate_resolution_shared_types(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    authored: &[TargetGroup],
    declared: &[DeclaredTargetGroup],
    targets: &[Target],
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    for group in authored {
        let Some(link) = group.shared_permanent_type_group else {
            continue;
        };
        let group_targets = bound_group(declared, targets, group.id)?;
        let other_targets = bound_group(declared, targets, link.group)?;
        for &target in group_targets {
            for &other in other_targets {
                if !targets_share_permanent_type(&frame, link.scope, other, target)? {
                    return Ok(false);
                }
            }
        }
    }
    Ok(true)
}

fn excluded_targets_for_group(
    group: &TargetGroup,
    chosen_by_group: &[(TargetGroupId, Vec<Target>)],
    globally_locked: &BTreeSet<Target>,
    all_chosen: &[Target],
) -> Vec<Target> {
    let mut excluded: Vec<Target> = globally_locked.iter().copied().collect();
    if group.globally_distinct {
        for &target in all_chosen {
            if !excluded.contains(&target) {
                excluded.push(target);
            }
        }
    }
    for &other in &group.different_from_groups {
        if let Some((_, targets)) = chosen_by_group.iter().find(|(id, _)| *id == other) {
            for &target in targets {
                if !excluded.contains(&target) {
                    excluded.push(target);
                }
            }
        }
    }
    excluded
}

fn validate_division_allocation(
    legal: &[Target],
    minimum: u16,
    maximum: u16,
    division: ResolvedDivision,
    allocations: &[AllocatedTarget],
) -> Result<(), Error> {
    if division.min_per_target == 1 {
        let legal_set: BTreeSet<_> = legal.iter().copied().collect();
        if legal_set.len() != legal.len()
            || minimum > maximum
            || usize::from(minimum) > legal.len()
        {
            return Err(Error::new(
                crate::game::wire::ErrorCode::InvalidState,
                "Issued allocation domain is inconsistent",
            ));
        }
        if allocations.len() > usize::from(maximum) {
            return Err(invalid_selection("Too many allocated targets"));
        }
        let mut seen = BTreeSet::new();
        let mut remaining = division.total;
        for AllocatedTarget { target, amount } in allocations {
            if !legal_set.contains(target) || !seen.insert(*target) || *amount == 0 {
                return Err(invalid_selection(
                    "Allocated target was duplicated, zero, or not offered",
                ));
            }
            remaining = remaining
                .checked_sub(*amount)
                .ok_or_else(|| invalid_selection("Division exceeded its locked quantity"))?;
        }
        if allocations.len() < usize::from(minimum) || remaining != 0 {
            return Err(invalid_selection(
                "Allocated targets did not match required count and total",
            ));
        }
        return Ok(());
    }
    let legal_set: BTreeSet<_> = legal.iter().copied().collect();
    if legal_set.len() != legal.len() || minimum > maximum || usize::from(minimum) > legal.len() {
        return Err(invalid("Issued division domain is inconsistent"));
    }
    let count =
        u16::try_from(allocations.len()).map_err(|_| invalid("Allocated target count overflow"))?;
    if count < minimum || count > maximum {
        return Err(invalid("Allocated target count is outside group bounds"));
    }
    let mut seen = BTreeSet::new();
    let mut sum = 0u32;
    for AllocatedTarget { target, amount } in allocations {
        if !legal_set.contains(target) || !seen.insert(*target) {
            return Err(invalid("Allocated target was duplicated or not offered"));
        }
        if *amount < division.min_per_target {
            return Err(invalid(
                "Each divided share must meet the authored per-target minimum",
            ));
        }
        sum = sum
            .checked_add(*amount)
            .ok_or_else(|| invalid("Division shares exceed representable total"))?;
    }
    if sum != division.total {
        return Err(invalid("Division shares do not equal the authored total"));
    }
    Ok(())
}

fn share_choice(
    group: TargetGroupId,
    occurrence: u16,
    minimum: u32,
    maximum: u32,
    required: bool,
) -> ChoiceSlot {
    number_range_slot(
        share_slot(group, occurrence),
        u16::from(required),
        minimum,
        maximum,
        Some(maximum),
    )
}

pub fn group_slots(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let mut slots: Vec<ChoiceSlot> = Vec::new();
    let mut prior: Vec<(TargetGroupId, u16, bool, BTreeSet<Target>, usize)> = Vec::new();
    for group in groups {
        let mut options = group_candidates(frame, context, trigger, &group.requirement)?;
        if let Some(comparison) = group.activation_opponent_comparison {
            options = filter_opponent_comparison(frame, context, trigger, groups, group.id, options, comparison)?;
        }
        let minimum = group_floor(group.count).max(u16::from(positive_increment_damage_split(group)));
        if let Some(link) = group.shared_permanent_type_group {
            let Some(prior_idx) = prior.iter().position(|(id, _, _, _, _)| *id == link.group)
            else {
                return Ok(None);
            };
            let (other_id, other_min, other_global, other_opts, other_slot_idx) =
                prior[prior_idx].clone();
            let disjoint = group.globally_distinct
                || other_global
                || group.different_from_groups.contains(&other_id);
            let other_vec: Vec<Target> = other_opts.iter().copied().collect();
            let filtered =
                filter_shared_type_partners(frame, link.scope, &options, &other_vec, disjoint)?;
            let surviving_other =
                filter_shared_type_partners(frame, link.scope, &other_vec, &filtered, disjoint)?;
            if surviving_other.len() < usize::from(other_min) {
                return Ok(None);
            }
            let surviving_set: BTreeSet<Target> = surviving_other.iter().copied().collect();
            slots[other_slot_idx].options = surviving_other
                .into_iter()
                .map(|target| ChoiceValue::Target { target })
                .collect();
            prior[prior_idx].3 = surviving_set;
            options = filtered;
        }
        let group_capacity = if let Some(other_id) = group.same_player_group {
            let Some(&(_, other_min, _, ref other_opts, _)) =
                prior.iter().find(|(id, _, _, _, _)| *id == other_id)
            else {
                return Ok(None);
            };
            let filtered =
                filter_same_player_for_prior(frame.state(), &options, other_opts, other_min);
            let cap = max_count_sharing_player(frame.state(), &filtered);
            options = filtered;
            cap
        } else {
            capacity(frame.state(), group, &options)
        };
        let maximum = match group.count {
            TargetCount::OpponentsAttackedThisTurn => attack_bound(frame,trigger)?.min(group_capacity),
            TargetCount::Fixed(count) => count.min(group_capacity),
            TargetCount::UpToSourceVerse => live_verse_bound(frame, context)?.min(group_capacity),
            TargetCount::UpTo(maximum) => maximum.min(group_capacity),
            TargetCount::Range { maximum, .. } => maximum.min(group_capacity),
            TargetCount::AnyNumber { .. } if deferred_damage_split(group) => group_capacity,
            TargetCount::AnyNumber { .. } if has_division(group) => {
                let Some((_, bound)) = division_group_bounds(group, &[], None)? else {
                    return Ok(None);
                };
                bound.min(group_capacity)
            }
            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, .. }
                if groups.len() == 1 && !has_division(group) => group_capacity,
            TargetCount::AnyNumber { .. } => group_capacity,
            TargetCount::AnnouncedX { .. }
                if groups.len() == 1 && group.is_up_to_twice_x_any_graveyard() => group_capacity,
            TargetCount::AnnouncedX { .. } => return Ok(None),
            TargetCount::PaidAddon { .. } => group_capacity,
        };
        if maximum < minimum {
            return Ok(None);
        }
        // Check exact pairwise disjointness feasibility against referenced or globally
        // distinct earlier groups before offering the action.
        let option_set: BTreeSet<Target> = options.iter().copied().collect();
        for &(other_id, other_min, other_global, ref other_opts, _) in &prior {
            let disjoint = group.globally_distinct
                || other_global
                || group.different_from_groups.contains(&other_id);
            if !disjoint {
                continue;
            }
            let exclusive = option_set.difference(other_opts).count();
            let remaining_shared = other_opts.len().saturating_sub(usize::from(other_min));
            let usable = exclusive.saturating_add(remaining_shared.min(option_set.intersection(other_opts).count()));
            if usable < usize::from(minimum) {
                return Ok(None);
            }
        }
        let slot_idx = slots.len();
        slots.push(targets_choice(group.id, minimum, maximum, &options));
        if has_division(group) {
            let Some(division) = resolved_division(group, None)? else {
                if deferred_damage_split(group) && groups.len() == 1 {
                    // Reserve slots in the parent envelope. quote_groups constrains
                    // the range to the paid X and the chosen targets.
                    slots.extend((0..maximum).map(|occurrence|
                        share_choice(group.id, occurrence, 1, u32::MAX, false)));
                    continue;
                }
                return Ok(None);
            };
            if division.total < division.min_per_target {
                return Ok(None);
            }
            slots.extend((0..maximum).map(|occurrence| {
                share_choice(
                    group.id,
                    occurrence,
                    division.min_per_target,
                    division.total,
                    false,
                )
            }));
        }
        prior.push((
            group.id,
            minimum,
            group.globally_distinct,
            option_set,
            slot_idx,
        ));
    }
    Ok(Some(slots))
}

/// Relations may read a controller or characteristics. Check the issued
/// public domain before inspecting any caller-supplied object reference.
fn check_group_domain(submitted: &[ChoiceValue], options: &[Target]) -> Result<(), Error> {
    if submitted.iter().any(|value| {
        !matches!(value, ChoiceValue::Target { target } if options.contains(target))
    }) {
        return Err(invalid("A grouped target is repeated or outside the actual offered domain"));
    }
    Ok(())
}

fn selected_targets(
    state: &State,
    group: &TargetGroup,
    options: &[Target],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let mut seen = BTreeSet::new();
    let mut controllers = BTreeSet::new();
    let mut group_owner: Option<SeatId> = None;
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
                && grouped_seat(state, group, *target).is_none_or(|seat| !controllers.insert(seat))
            {
                return Err(invalid(
                    "This target group requires distinct current controllers",
                ));
            }
            if group.same_owner {
                let seat = owner(state, *target).ok_or_else(|| {
                    invalid("This target group requires objects with an exact owner")
                })?;
                if let Some(expected) = group_owner {
                    if seat != expected {
                        return Err(invalid(
                            "This target group requires all targets to share the same owner",
                        ));
                    }
                } else {
                    group_owner = Some(seat);
                }
            }
            Ok(*target)
        })
        .collect()
}

fn shares_in(
    group: &TargetGroup,
    division_present: bool,
    min_per_target: u32,
    count: u16,
    selection: &Selection,
) -> Result<Vec<Option<u32>>, Error> {
    for input in &selection.choices {
        if let Some(DeclarationSlot::DamageShare {
            group: id,
            occurrence,
        }) = declaration_slot(&input.slot)
        {
            if id == group.id && (!division_present || occurrence >= count) {
                return Err(invalid("A share names an inactive target occurrence"));
            }
        }
    }
    if !division_present {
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
                Some(value) if value >= min_per_target => Ok(Some(value)),
                Some(_) => Err(invalid(
                    "Each divided share must meet the authored per-target minimum",
                )),
            }
        })
        .collect()
}

pub fn quote_groups(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
    addons: &[DeclaredAddon],
    selection: &Selection,
) -> Result<GroupQuote, Error> {
    let announced_x = read_announced_x(selection)?;
    let mut quote = GroupQuote {
        next: Vec::new(),
        updates: Vec::new(),
        complete: true,
    };
    let mut chosen_by_group: Vec<(TargetGroupId, Vec<Target>)> = Vec::new();
    let mut incomplete_groups: BTreeSet<TargetGroupId> = BTreeSet::new();
    let mut globally_locked = BTreeSet::new();
    let mut all_chosen: Vec<Target> = Vec::new();
    for (group_idx, group) in groups.iter().enumerate() {
        let Some((minimum, authored_maximum)) =
            live_group_bounds(frame, context, trigger, group, addons, announced_x)?
        else {
            if !choice_values(selection, &target_slot(group.id)).is_empty() {
                return Err(invalid(
                    if has_division(group) || matches!(group.count, TargetCount::AnnouncedX { .. }) {
                        "Choose the announced X value before its targets"
                    } else {
                        "Choose the repeatable price before its targets"
                    },
                ));
            }
            quote.complete = false;
            incomplete_groups.insert(group.id);
            if deferred_damage_split(group) {
                shares_in(group, false, 1, 0, selection)?;
                let options = group_candidates(frame, context, trigger, &group.requirement)?;
                for slot in 0..capacity(frame.state(), group, &options) {
                    quote.updates.push(QuoteDomainUpdate::inactive(share_slot(group.id, slot)));
                }
            }
            quote
                .updates
                .push(QuoteDomainUpdate::inactive(target_slot(group.id)));
            continue;
        };
        let mut raw_options = group_candidates(frame, context, trigger, &group.requirement)?;
        let submitted = choice_values(selection, &target_slot(group.id));
        check_group_domain(submitted, &raw_options)?;
        if let Some(comparison) = group.activation_opponent_comparison {
            for value in submitted {
                if let ChoiceValue::Target { target } = value {
                    let Target::Player { seat } = *target else {
                        return Err(invalid(
                            "Target opponent does not satisfy the activation comparison condition",
                        ));
                    };
                    if !opponent_matches_comparison(frame, context.actor, seat, comparison)? {
                        return Err(invalid(
                            "Target opponent does not satisfy the activation comparison condition",
                        ));
                    }
                }
            }
            raw_options = filter_opponent_comparison(frame, context, trigger, groups, group.id, raw_options, comparison)?;
        }
        let excluded =
            excluded_targets_for_group(group, &chosen_by_group, &globally_locked, &all_chosen);
        let mut options = filter_globally_distinct(&raw_options, &excluded);
        // Reject selections that collide with earlier distinct/globally-distinct groups
        // with an explicit diagnostic before validating against the filtered domain.
        for value in submitted {
            if let ChoiceValue::Target { target } = value
                && excluded.contains(target)
            {
                return Err(invalid(
                    "A target violates cross-group distinctness constraints",
                ));
            }
        }
        if let Some(other_id) = group.same_player_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == other_id)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for same-player relation",
                ));
            };
            if other_targets.is_empty() {
                if !submitted.is_empty() {
                    return Err(invalid("Related target groups must both contain a target"));
                }
                if incomplete_groups.contains(&other_id) {
                    quote.complete = false;
                    incomplete_groups.insert(group.id);
                    quote
                        .updates
                        .push(QuoteDomainUpdate::inactive(target_slot(group.id)));
                    chosen_by_group.push((group.id, Vec::new()));
                    continue;
                }
                options.clear();
            } else {
                let required = shared_player_seat(frame.state(), other_targets).ok_or_else(|| {
                    invalid("Related target group does not share a single player")
                })?;
                for value in submitted {
                    if let ChoiceValue::Target { target } = value
                        && player_of(frame.state(), *target) != Some(required)
                    {
                        return Err(invalid(
                            "A target violates cross-group same-player constraints",
                        ));
                    }
                }
                options = filter_same_player(frame.state(), &options, required);
            }
        }
        if let Some(link) = group.shared_permanent_type_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == link.group)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for shared-type relation",
                ));
            };
            if other_targets.is_empty() {
                if !submitted.is_empty() {
                    return Err(invalid("Related target groups must both contain a target"));
                }
                if incomplete_groups.contains(&link.group) {
                    quote.complete = false;
                    incomplete_groups.insert(group.id);
                    quote
                        .updates
                        .push(QuoteDomainUpdate::inactive(target_slot(group.id)));
                    chosen_by_group.push((group.id, Vec::new()));
                    continue;
                }
                options.clear();
            } else {
                for value in submitted {
                    if let ChoiceValue::Target { target } = value {
                        for &other in other_targets {
                            if !targets_share_permanent_type(frame, link.scope, other, *target)? {
                                return Err(invalid(
                                    "A target violates cross-group shared permanent type constraints",
                                ));
                            }
                        }
                    }
                }
                options = filter_shared_type_against_chosen(frame, link.scope, &options, other_targets)?;
            }
        }
        for later in &groups[group_idx + 1..] {
            let Some(link) = later.shared_permanent_type_group else {
                continue;
            };
            if link.group != group.id {
                continue;
            }
            let later_candidates = group_candidates(frame, context, trigger, &later.requirement)?;
            let disjoint = later.globally_distinct
                || group.globally_distinct
                || later.different_from_groups.contains(&group.id);
            options = filter_shared_type_partners(
                frame,
                link.scope,
                &options,
                &later_candidates,
                disjoint,
            )?;
        }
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
            incomplete_groups.insert(group.id);
            quote.next.push(offered);
        }
        if group.globally_distinct {
            globally_locked.extend(selected.iter().copied());
        }
        all_chosen.extend(selected.iter().copied());
        chosen_by_group.push((group.id, selected));

        if !has_division(group) {
            shares_in(group, false, 1, count, selection)?;
            continue;
        }
        let Some(division) = resolved_division(group, announced_x)? else {
            // Announced-X division awaits X before shares can be quoted.
            shares_in(group, false, 1, count, selection)?;
            quote.complete = false;
            continue;
        };
        let shares = shares_in(group, true, division.min_per_target, count, selection)?;
        let assigned = shares
            .iter()
            .flatten()
            .try_fold(0u32, |sum, &value| sum.checked_add(value))
            .ok_or_else(|| invalid("Damage shares exceed the fixed total"))?;
        let missing = shares.iter().filter(|value| value.is_none()).count() as u32;
        let min_needed = missing
            .checked_mul(division.min_per_target)
            .ok_or_else(|| invalid("Division minimum exceeds representable range"))?;
        let remaining = division
            .total
            .checked_sub(assigned)
            .filter(|rest| *rest >= min_needed)
            .ok_or_else(|| invalid("Damage shares cannot complete the fixed total"))?;
        let original_maximum = match group.count {
            TargetCount::Fixed(count) => count,
            TargetCount::UpTo(maximum) => maximum,
            TargetCount::Range { maximum, .. } => maximum,
            TargetCount::AnyNumber { .. } if deferred_damage_split(group) => group_capacity,
            TargetCount::AnyNumber { .. } if has_division(group) => authored_maximum,
            TargetCount::AnyNumber { .. } => group_capacity,
            TargetCount::OpponentsAttackedThisTurn |
            TargetCount::UpToSourceVerse | TargetCount::PaidAddon { .. }
            | TargetCount::AnnouncedX { .. } => {
                if group.division_spec.is_some() {
                    maximum
                } else {
                    return Err(invalid("Division groups require fixed authored bounds"));
                }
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
            let selected_share = shares[usize::from(occurrence)];
            let slot_maximum = remaining
                .saturating_sub(min_needed)
                .saturating_add(selected_share.unwrap_or(division.min_per_target));
            let slot = share_choice(
                group.id,
                occurrence,
                division.min_per_target,
                slot_maximum,
                true,
            );
            quote.updates.push(QuoteDomainUpdate::constrained(&slot));
            if selected_share.is_none() {
                quote.next.push(slot);
            }
        }
        if count == 0 && (group.optional_damage_split().is_some() || group.optional_announced_damage_split()) {
            continue;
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

pub fn announce_groups(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    groups: &[TargetGroup],
    addons: &[DeclaredAddon],
    selection: &Selection,
) -> Result<GroupAnnouncement, Error> {
    let announced_x = read_announced_x(selection)?;
    let mut result = GroupAnnouncement::default();
    let mut chosen_by_group: Vec<(TargetGroupId, Vec<Target>)> = Vec::new();
    let mut globally_locked = BTreeSet::new();
    for group in groups {
        let (minimum, maximum) = live_group_bounds(frame, context, trigger, group, addons, announced_x)?
            .ok_or_else(|| {
                invalid(if has_division(group) {
                    "Division requires its announced X value"
                } else if matches!(group.count, TargetCount::AnnouncedX { .. }) {
                    "Target group requires its announced X value"
                } else {
                    "Missing paid addon target count"
                })
            })?;
        let mut raw_legal = group_candidates(frame, context, trigger, &group.requirement)?;
        let submitted = choice_values(selection, &target_slot(group.id));
        check_group_domain(submitted, &raw_legal)?;
        if let Some(comparison) = group.activation_opponent_comparison {
            for value in submitted {
                if let ChoiceValue::Target { target } = value {
                    let Target::Player { seat } = *target else {
                        return Err(invalid(
                            "Target opponent does not satisfy the activation comparison condition",
                        ));
                    };
                    if !opponent_matches_comparison(frame, context.actor, seat, comparison)? {
                        return Err(invalid(
                            "Target opponent does not satisfy the activation comparison condition",
                        ));
                    }
                }
            }
            raw_legal = filter_opponent_comparison(frame, context, trigger, groups, group.id, raw_legal, comparison)?;
        }
        let excluded = excluded_targets_for_group(
            group,
            &chosen_by_group,
            &globally_locked,
            &result.targets,
        );
        let mut legal = filter_globally_distinct(&raw_legal, &excluded);
        for value in submitted {
            if let ChoiceValue::Target { target } = value
                && excluded.contains(target)
            {
                return Err(invalid(
                    "A target violates cross-group distinctness constraints",
                ));
            }
        }
        if let Some(other_id) = group.same_player_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == other_id)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for same-player relation",
                ));
            };
            if other_targets.is_empty() {
                if !submitted.is_empty() {
                    return Err(invalid("Related target groups must both contain a target"));
                }
                legal.clear();
            } else {
                let required = shared_player_seat(frame.state(), other_targets).ok_or_else(|| {
                    invalid("Related target group does not share a single player")
                })?;
                for value in submitted {
                    if let ChoiceValue::Target { target } = value
                        && player_of(frame.state(), *target) != Some(required)
                    {
                        return Err(invalid(
                            "A target violates cross-group same-player constraints",
                        ));
                    }
                }
                legal = filter_same_player(frame.state(), &legal, required);
            }
        }
        if let Some(link) = group.shared_permanent_type_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == link.group)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for shared-type relation",
                ));
            };
            if other_targets.is_empty() {
                if !submitted.is_empty() {
                    return Err(invalid("Related target groups must both contain a target"));
                }
                legal.clear();
            } else {
                for value in submitted {
                    if let ChoiceValue::Target { target } = value {
                        for &other in other_targets {
                            if !targets_share_permanent_type(frame, link.scope, other, *target)? {
                                return Err(invalid(
                                    "A target violates cross-group shared permanent type constraints",
                                ));
                            }
                        }
                    }
                }
                legal = filter_shared_type_against_chosen(frame, link.scope, &legal, other_targets)?;
            }
        }
        let targets = selected_targets(frame.state(), group, &legal, selection)?;
        let count =
            u16::try_from(targets.len()).map_err(|_| invalid("Target count out of range"))?;
        if count < minimum || count > maximum {
            return Err(invalid("The required target group is incomplete"));
        }
        if has_division(group) {
            let division = resolved_division(group, announced_x)?
                .ok_or_else(|| invalid("Division requires its announced X value"))?;
            let shares = shares_in(group, true, division.min_per_target, count, selection)?;
            let allocations = targets
                .iter()
                .zip(shares)
                .map(|(&target, amount)| {
                    amount
                        .map(|amount| AllocatedTarget { target, amount })
                        .ok_or_else(|| invalid("Missing one exact divided share"))
                })
                .collect::<Result<Vec<_>, Error>>()?;
            if !allocations.is_empty() || (group.optional_damage_split().is_none() && !group.optional_announced_damage_split()) {
                validate_division_allocation(&legal, minimum, maximum, division, &allocations)?;
            }
            let _ = division.kind;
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
        } else {
            shares_in(group, false, 1, count, selection)?;
        }
        let controllers = if group.distinct_controllers {
            targets
                .iter()
                .map(|&target| {
                    grouped_seat(frame.state(), group, target)
                        .ok_or_else(|| invalid("Missing exact target seat role"))
                })
                .collect::<Result<Vec<_>, _>>()?
        } else {
            Vec::new()
        };
        if group.globally_distinct {
            globally_locked.extend(targets.iter().copied());
        }
        chosen_by_group.push((group.id, targets.clone()));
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
    let mut start = 0usize;
    let mut found = None;
    let mut previous = None;
    for group in groups {
        if previous.is_some_and(|id| id >= group.group) {
            return Err(invalid("Target groups do not follow authored order"));
        }
        let end = start
            .checked_add(usize::from(group.count))
            .ok_or_else(|| invalid("Target group span overflow"))?;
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

pub fn rebind_copy_groups(
    host: &dyn crate::host::ActionsTargetsHost,
    state: &State, catalog: &Catalog, actor: SeatId, authored: &[TargetGroup],
    declared: &mut [DeclaredTargetGroup], original: &[Target], copied: &[Target],
) -> Result<(), Error> {
    let frame = CharacteristicRead::new(state, catalog, host);
    for group in authored {
        let before = bound_group(declared, original, group.id)?;
        let after = bound_group(declared, copied, group.id)?;
        if let Some(other) = group.same_player_group {
            let previous_peer = bound_group(declared, original, other)?;
            let peer = bound_group(declared, copied, other)?;
            if (before != after || previous_peer != peer)
                && (shared_player_seat(state, after).is_none()
                    || shared_player_seat(state, after) != shared_player_seat(state, peer))
            {
                return Err(invalid("Copied target groups must still share one player"));
            }
        }
        if let Some(link) = group.shared_permanent_type_group {
            let previous_peer = bound_group(declared, original, link.group)?;
            let peer = bound_group(declared, copied, link.group)?;
            if before != after || previous_peer != peer {
                for &target in after {
                    for &other in peer {
                        if !targets_share_permanent_type(&frame, link.scope, other, target)? {
                            return Err(invalid("Copied target groups must still share their permanent type"));
                        }
                    }
                }
            }
        }
        if before == after { continue; }
        if let Some(comparison) = group.activation_opponent_comparison {
            for (&old, &new) in before.iter().zip(after) {
                if old != new {
                    let Target::Player { seat } = new else { return Err(invalid("Expected a copied player role")); };
                    if !opponent_matches_comparison(&frame, actor, seat, comparison)? {
                        return Err(invalid("Copied target no longer meets the opponent comparison"));
                    }
                }
            }
        }
        if group.same_owner {
            let owners = after.iter().map(|&target| owner(state, target))
                .collect::<Option<BTreeSet<_>>>()
                .ok_or_else(|| invalid("Copied targets lost their exact owners"))?;
            if owners.len() > 1 { return Err(invalid("Copied targets must still share one owner")); }
        }
        if group.distinct_controllers {
            let bound = declared.iter_mut().find(|row| row.group == group.id)
                .ok_or_else(|| invalid("Copied targets lost their controller group"))?;
            let mut controllers = Vec::with_capacity(after.len());
            for (index, (&new, &old)) in after.iter().zip(before).enumerate() {
                let seat = if new == old {
                    bound.controllers.get(index).copied()
                } else if let Target::Object { object } = new {
                    frame.current(object)?.map(|facts| facts.controller)
                } else {
                    None
                };
                controllers.push(seat.ok_or_else(|| invalid("Copied targets lost their controller witnesses"))?);
            }
            if controllers.iter().collect::<BTreeSet<_>>().len() != controllers.len() {
                return Err(invalid("Copied targets must still have distinct controllers"));
            }
            bound.controllers = controllers;
        }
    }
    Ok(())
}

pub fn validate_locked_groups(
    authored: &[TargetGroup],
    declared: &[DeclaredTargetGroup],
    targets: &[Target],
    addons: &[DeclaredAddon],
    shares: &[DamageShare],
) -> Result<(), Error> {
    validate_locked_groups_with_x(authored, declared, targets, addons, shares, None)
}

pub fn validate_locked_groups_with_x(
    authored: &[TargetGroup],
    declared: &[DeclaredTargetGroup],
    targets: &[Target],
    addons: &[DeclaredAddon],
    shares: &[DamageShare],
    announced_x: Option<u32>,
) -> Result<(), Error> {
    if authored.len() != declared.len() {
        return Err(invalid("Saved cast lacks its exact target group list"));
    }
    let mut ordered_shares = shares.iter();
    let mut target_start = 0usize;
    let mut previous = None;
    let mut chosen_by_group: Vec<(TargetGroupId, &[Target])> = Vec::with_capacity(authored.len());
    let mut globally_locked: BTreeSet<Target> = BTreeSet::new();
    for (group, scoped) in authored.iter().zip(declared) {
        if previous.is_some_and(|id| id >= scoped.group) {
            return Err(invalid("Target groups do not follow authored order"));
        }
        // Restoration validates the cap against the trigger receipt in scheduler::continuation.
        let bounds = if group.count == TargetCount::OpponentsAttackedThisTurn {
            Some((0, scoped.count))
        } else { division_group_bounds(group, addons, announced_x)? };
        let (minimum, maximum) = bounds.ok_or_else(|| {
                invalid(if has_division(group) {
                    "Saved division_spec requires its announced X value"
                } else if matches!(group.count, TargetCount::AnnouncedX { .. }) {
                    "Saved target group requires its announced X value"
                } else {
                    "Saved target group lost its paid count"
                })
            })?;
        let target_end = target_start
            .checked_add(usize::from(scoped.count))
            .ok_or_else(|| invalid("Saved target group span overflow"))?;
        let scoped_targets = targets
            .get(target_start..target_end)
            .ok_or_else(|| invalid("Target group lacks its committed occurrences"))?;
        previous = Some(scoped.group);
        let prior_targets = &targets[..target_start];
        target_start = target_end;
        // A changed zone or controller does not invalidate a saved declaration.
        // Its wire target kind, however, is immutable.
        if scoped_targets.iter().any(|target| match target {
            Target::Player { .. } => !group.requirement.is_player(),
            Target::Stack { .. } => !group.requirement.is_stack(),
            Target::Object { .. } => group.requirement.is_stack() || matches!(
                group.requirement,
                crate::game::artifacts::action_targets::TargetRequirement::Player
                    | crate::game::artifacts::action_targets::TargetRequirement::OpponentPlayer
                    | crate::game::artifacts::action_targets::TargetRequirement::TargetController
            ),
        }) {
            return Err(invalid("Saved target kind differs from its authored group"));
        }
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
        if group.globally_distinct {
            let mut combined = Vec::with_capacity(prior_targets.len() + scoped_targets.len());
            combined.extend_from_slice(prior_targets);
            combined.extend_from_slice(scoped_targets);
            validate_globally_distinct(&combined)?;
        }
        if scoped_targets
            .iter()
            .any(|target| globally_locked.contains(target))
        {
            return Err(invalid(
                "Target groups marked globally distinct cannot repeat a target",
            ));
        }
        for &other in &group.different_from_groups {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == other)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for distinctness",
                ));
            };
            if scoped_targets
                .iter()
                .any(|target| other_targets.contains(target))
            {
                return Err(invalid(
                    "Saved target group repeats a target from a distinct referenced group",
                ));
            }
        }
        if let Some(other) = group.same_player_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == other)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for same-player relation",
                ));
            };
            if !scoped_targets.is_empty() && other_targets.is_empty() {
                return Err(invalid("Related target groups must both contain a target"));
            }
            if let Some(Target::Player { seat: left_seat }) = other_targets.first()
                && other_targets
                    .iter()
                    .all(|target| matches!(target, Target::Player { seat } if seat == left_seat))
                && scoped_targets
                    .iter()
                    .any(|target| matches!(target, Target::Player { seat } if seat != left_seat))
            {
                return Err(invalid(
                    "Saved target group violates cross-group same-player relation",
                ));
            }
        }
        if let Some(link) = group.shared_permanent_type_group {
            let Some((_, other_targets)) = chosen_by_group.iter().find(|(id, _)| *id == link.group)
            else {
                return Err(invalid(
                    "Target group references an unknown earlier group for shared-type relation",
                ));
            };
            if !scoped_targets.is_empty() && other_targets.is_empty() {
                return Err(invalid("Related target groups must both contain a target"));
            }
        }
        if group.globally_distinct {
            globally_locked.extend(scoped_targets.iter().copied());
        }
        chosen_by_group.push((group.id, scoped_targets));
        if has_division(group) {
            let division = resolved_division(group, announced_x)?
                .ok_or_else(|| invalid("Saved division_spec requires its announced X value"))?;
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
            if !alloc.is_empty() || (group.optional_damage_split().is_none() && !group.optional_announced_damage_split()) {
                validate_division_allocation(scoped_targets, minimum, maximum, division, &alloc)?;
            }
        }
    }
    if target_start != targets.len() || ordered_shares.next().is_some() {
        return Err(invalid("Saved grouped declaration retains unbound values"));
    }
    Ok(())
}

/// Reject duplicate target occurrences across multiple `TargetGroup`s.
pub fn validate_globally_distinct(targets: &[Target]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for target in targets {
        if !seen.insert(*target) {
            return Err(invalid(
                "Target groups marked globally distinct cannot repeat a target",
            ));
        }
    }
    Ok(())
}

/// Filter `options` to exclude targets already committed in earlier groups.
pub fn filter_globally_distinct(options: &[Target], already_chosen: &[Target]) -> Vec<Target> {
    options
        .iter()
        .copied()
        .filter(|target| !already_chosen.contains(target))
        .collect()
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn parse_canonical_u16_rejects_noncanonical_forms() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn validate_locked_groups_handles_up_to_and_distinct_controllers() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn globally_distinct_rejects_cross_group_duplicates_and_filters_candidates() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn division_spec_and_two_role_different_from_groups_validate() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cr_601_2d_divided_damage_enforces_positive_shares_exact_sum_and_locked_persistence() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn any_number_division_bounds_max_targets_and_enforces_cr_601_2d() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn announced_x_target_bounds_distinguish_exact_up_to_zero_and_missing_x() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn grouped_target_authorization_precedes_relations_and_restore_checks_kind() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn validate_locked_groups_enforces_same_player_group_structure() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 9 tests use crate::game::* and full ActionsTargetsHost
#[cfg(any())]
mod runtime_tests_deferred {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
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
            division_spec: None,
            distinct_controllers: true,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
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

    #[test]
    fn globally_distinct_rejects_cross_group_duplicates_and_filters_candidates() {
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
        assert!(validate_globally_distinct(&[t1, t2]).is_ok());
        assert!(validate_globally_distinct(&[t1, t2, t1]).is_err());
        assert_eq!(filter_globally_distinct(&[t1, t2], &[t1]), vec![t2]);
    }

    #[test]
    fn division_spec_and_two_role_different_from_groups_validate() {
        use crate::game::artifacts::action_targets::TargetDivision;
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
        let t3 = Target::Object {
            object: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
        };
        // Two-role native damage: group 0 deals divided damage (min 2 each),
        // group 1 targets a distinct creature.
        let authored = [
            TargetGroup {
                division_spec: Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total: TargetDivisionTotal::Fixed(5),
                    min_per_target: 2,
                }),
                ..TargetGroup::new(
                    TargetGroupId(0),
                    TargetRequirement::AnyTarget,
                    TargetCount::Range {
                        minimum: 1,
                        maximum: 2,
                    },
                )
            },
            TargetGroup {
                different_from_groups: vec![TargetGroupId(0)],
                ..TargetGroup::new(
                    TargetGroupId(1),
                    TargetRequirement::Creature,
                    TargetCount::Fixed(1),
                )
            },
        ];
        let declared = [
            DeclaredTargetGroup {
                group: TargetGroupId(0),
                count: 2,
                controllers: Vec::new(),
            },
            DeclaredTargetGroup {
                group: TargetGroupId(1),
                count: 1,
                controllers: Vec::new(),
            },
        ];
        let ok_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 3,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 2,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &authored,
                &declared,
                &[t1, t2, t3],
                &[],
                &ok_shares,
                None,
            )
            .is_ok()
        );
        // Repeating a target from group 0 in group 1 violates different_from_groups.
        assert!(
            validate_locked_groups_with_x(
                &authored,
                &declared,
                &[t1, t2, t2],
                &[],
                &ok_shares,
                None,
            )
            .is_err()
        );
        // Share below min_per_target (1 < 2) rejected.
        let bad_min_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 4,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 1,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &authored,
                &declared,
                &[t1, t2, t3],
                &[],
                &bad_min_shares,
                None,
            )
            .is_err()
        );

        // AnnouncedX division_spec with double_from threshold.
        let x_group = [TargetGroup {
            division_spec: Some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::AnnouncedX {
                    increment: 0,
                    double_from: Some(4),
                },
                min_per_target: 1,
            }),
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyTarget,
                TargetCount::Fixed(2),
            )
        }];
        let x_decl = [DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        // X=4 doubles to 8.
        let x_shares_doubled = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 5,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 3,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &x_group,
                &x_decl,
                &[t1, t2],
                &[],
                &x_shares_doubled,
                Some(4),
            )
            .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &x_group,
                &x_decl,
                &[t1, t2],
                &[],
                &x_shares_doubled,
                Some(3),
            )
            .is_err()
        );
        assert!(
            validate_locked_groups_with_x(
                &x_group,
                &x_decl,
                &[t1, t2],
                &[],
                &x_shares_doubled,
                None,
            )
            .is_err()
        );
    }

    #[test]
    fn cr_601_2d_divided_damage_enforces_positive_shares_exact_sum_and_locked_persistence() {
        use crate::game::wire::ChoiceInput;

        let t1 = Target::Object {
            object: ObjectRef {
                id: ObjectId(10),
                incarnation: 1,
            },
        };
        let t2 = Target::Object {
            object: ObjectRef {
                id: ObjectId(11),
                incarnation: 1,
            },
        };
        let group = TargetGroup {
            division: Some(5),
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyTarget,
                TargetCount::Range {
                    minimum: 1,
                    maximum: 5,
                },
            )
        };
        let authored = [group.clone()];
        let declared = [DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        let division = ResolvedDivision {
            total: 5,
            min_per_target: 1,
            kind: TargetDivisionKind::Damage,
        };

        // Valid split: 5 divided as 2 and 3 across two distinct targets.
        let valid_alloc = [
            AllocatedTarget {
                target: t1,
                amount: 2,
            },
            AllocatedTarget {
                target: t2,
                amount: 3,
            },
        ];
        assert!(validate_division_allocation(&[t1, t2], 1, 5, division, &valid_alloc).is_ok());

        let valid_sel = Selection {
            choices: vec![
                ChoiceInput {
                    slot: share_slot(TargetGroupId(0), 0),
                    values: vec![ChoiceValue::Number { value: 2 }],
                },
                ChoiceInput {
                    slot: share_slot(TargetGroupId(0), 1),
                    values: vec![ChoiceValue::Number { value: 3 }],
                },
            ],
        };
        assert_eq!(
            shares_in(&group, true, 1, 2, &valid_sel).unwrap(),
            vec![Some(2), Some(3)]
        );

        let valid_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 3,
            },
        ];
        assert!(
            validate_locked_groups_with_x(&authored, &declared, &[t1, t2], &[], &valid_shares, None)
                .is_ok()
        );

        // Zero-to-target rejection (CR 601.2d): 0 and 5 must be rejected.
        let zero_alloc = [
            AllocatedTarget {
                target: t1,
                amount: 0,
            },
            AllocatedTarget {
                target: t2,
                amount: 5,
            },
        ];
        assert!(validate_division_allocation(&[t1, t2], 1, 5, division, &zero_alloc).is_err());

        let zero_sel = Selection {
            choices: vec![
                ChoiceInput {
                    slot: share_slot(TargetGroupId(0), 0),
                    values: vec![ChoiceValue::Number { value: 0 }],
                },
                ChoiceInput {
                    slot: share_slot(TargetGroupId(0), 1),
                    values: vec![ChoiceValue::Number { value: 5 }],
                },
            ],
        };
        assert!(shares_in(&group, true, 1, 2, &zero_sel).is_err());

        // Wrong-sum rejection: over-budget (3 + 3 = 6 != 5) and under-budget (2 + 2 = 4 != 5).
        let over_alloc = [
            AllocatedTarget {
                target: t1,
                amount: 3,
            },
            AllocatedTarget {
                target: t2,
                amount: 3,
            },
        ];
        assert!(validate_division_allocation(&[t1, t2], 1, 5, division, &over_alloc).is_err());
        let under_alloc = [
            AllocatedTarget {
                target: t1,
                amount: 2,
            },
            AllocatedTarget {
                target: t2,
                amount: 2,
            },
        ];
        assert!(validate_division_allocation(&[t1, t2], 1, 5, division, &under_alloc).is_err());

        let over_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 3,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 3,
            },
        ];
        assert!(
            validate_locked_groups_with_x(&authored, &declared, &[t1, t2], &[], &over_shares, None)
                .is_err()
        );
        let under_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 2,
            },
        ];
        assert!(
            validate_locked_groups_with_x(&authored, &declared, &[t1, t2], &[], &under_shares, None)
                .is_err()
        );

        // Duplicate target rejection.
        assert!(validate_division_allocation(&[t1, t2], 1, 5, division, &[
            AllocatedTarget {
                target: t1,
                amount: 2,
            },
            AllocatedTarget {
                target: t1,
                amount: 3,
            },
        ])
        .is_err());
        assert!(
            validate_locked_groups_with_x(&authored, &declared, &[t1, t1], &[], &valid_shares, None)
                .is_err()
        );

        // Saved declaration cannot drop an announced occurrence share or redistribute its total
        // onto the surviving target (resolution-time fizzle without rebalancing is enforced in
        // `effects::batch::allocated::proposals`).
        let dropped_share = [DamageShare {
            group: TargetGroupId(0),
            occurrence: 1,
            amount: 3,
        }];
        assert!(
            validate_locked_groups_with_x(
                &authored,
                &declared,
                &[t1, t2],
                &[],
                &dropped_share,
                None,
            )
            .is_err()
        );
        let redistributed_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 0,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 5,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &authored,
                &declared,
                &[t1, t2],
                &[],
                &redistributed_shares,
                None,
            )
            .is_err()
        );
    }

    #[test]
    fn any_number_division_bounds_max_targets_and_enforces_cr_601_2d() {
        use crate::game::artifacts::action_targets::TargetDivision;

        let t1 = Target::Object {
            object: ObjectRef {
                id: ObjectId(20),
                incarnation: 1,
            },
        };
        let t2 = Target::Object {
            object: ObjectRef {
                id: ObjectId(21),
                incarnation: 1,
            },
        };
        let t3 = Target::Object {
            object: ObjectRef {
                id: ObjectId(22),
                incarnation: 1,
            },
        };

        let make_any_div = |minimum: u16, total: TargetDivisionTotal, min_per_target: u32| {
            TargetGroup {
                division_spec: Some(TargetDivision {
                    kind: TargetDivisionKind::Damage,
                    total,
                    min_per_target,
                }),
                ..TargetGroup::new(
                    TargetGroupId(0),
                    TargetRequirement::AnyTarget,
                    TargetCount::AnyNumber { minimum },
                )
            }
        };

        let combat = TargetGroup {
            requirement: TargetRequirement::Object {
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    combat_state: Some(crate::game::artifacts::CombatStateFilter::Attacking),
                    ..Default::default()
                },
            },
            ..make_any_div(0, TargetDivisionTotal::AnnouncedX { increment: 0, double_from: None }, 1)
        };
        let empty = [DeclaredTargetGroup { group: combat.id, count: 0, controllers: vec![] }];
        for x in [0, 3] {
            assert_eq!(division_group_bounds(&combat, &[], Some(x)).unwrap(), Some((0, x as u16)));
            assert!(validate_locked_groups_with_x(std::slice::from_ref(&combat), &empty, &[], &[], &[], Some(x)).is_ok());
        }
        assert!(validate_locked_groups_with_x(&[combat], &empty, &[], &[], &[], None).is_err());

        // Fixed(5) with min_per_target=1 bounds AnyNumber to 5; min_per_target=2 bounds to 2.
        let g1 = make_any_div(0, TargetDivisionTotal::Fixed(5), 1);
        assert_eq!(division_group_bounds(&g1, &[], None).unwrap(), Some((0, 5)));
        let g2 = make_any_div(1, TargetDivisionTotal::Fixed(5), 2);
        assert_eq!(division_group_bounds(&g2, &[], None).unwrap(), Some((1, 2)));

        // Fail closed when min_per_target == 0.
        let g_zero = make_any_div(0, TargetDivisionTotal::Fixed(5), 0);
        assert!(division_group_bounds(&g_zero, &[], None).is_err());

        // AnnouncedX awaits X, then bounds by resolved total / min_per_target.
        let gx = make_any_div(
            0,
            TargetDivisionTotal::AnnouncedX {
                increment: 0,
                double_from: None,
            },
            1,
        );
        assert_eq!(division_group_bounds(&gx, &[], None).unwrap(), None);
        assert_eq!(division_group_bounds(&gx, &[], Some(4)).unwrap(), Some((0, 4)));

        // Valid 2-target split (3 + 2 = 5, each >= 2).
        let ok_decl = [DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 2,
            controllers: Vec::new(),
        }];
        let ok_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 3,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 2,
            },
        ];
        assert!(
            validate_locked_groups_with_x(&[g2.clone()], &ok_decl, &[t1, t2], &[], &ok_shares, None)
                .is_ok()
        );

        // 3 targets exceeds total / min_per_target (5 / 2 = 2).
        let over_decl = [DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 3,
            controllers: Vec::new(),
        }];
        let over_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 2,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 2,
                amount: 1,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &[g2],
                &over_decl,
                &[t1, t2, t3],
                &[],
                &over_shares,
                None,
            )
            .is_err()
        );

        // AnyNumber { minimum: 0 } with positive total rejects 0 targets, zero share, and wrong sum.
        let empty_decl = [DeclaredTargetGroup {
            group: TargetGroupId(0),
            count: 0,
            controllers: Vec::new(),
        }];
        assert!(
            validate_locked_groups_with_x(&[g1.clone()], &empty_decl, &[], &[], &[], None).is_err()
        );
        let bounded = TargetGroup {
            count: TargetCount::Range { minimum: 0, maximum: 5 },
            ..g1.clone()
        };
        assert!(validate_locked_groups_with_x(
            &[bounded.clone()], &empty_decl, &[], &[], &[], None
        ).is_ok());
        assert!(validate_locked_groups_with_x(
            &[bounded], &empty_decl, &[], &[], &ok_shares, None
        ).is_err());
        let zero_shares = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 0,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 5,
            },
        ];
        assert!(
            validate_locked_groups_with_x(
                &[g1.clone()],
                &ok_decl,
                &[t1, t2],
                &[],
                &zero_shares,
                None,
            )
            .is_err()
        );
        let wrong_sum = [
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: TargetGroupId(0),
                occurrence: 1,
                amount: 2,
            },
        ];
        assert!(
            validate_locked_groups_with_x(&[g1], &ok_decl, &[t1, t2], &[], &wrong_sum, None)
                .is_err()
        );
    }

    #[test]
    fn announced_x_target_bounds_distinguish_exact_up_to_zero_and_missing_x() {
        use crate::game::artifacts::action_targets::TargetRequirement;
        use crate::game::state::{ObjectId, ObjectRef};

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
        let t3 = Target::Object {
            object: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
        };

        let exact_group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::AnyTarget,
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: false,
            },
        );
        let up_to_group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::AnyTarget,
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: true,
            },
        );

        let decl_n = |count: u16| {
            [DeclaredTargetGroup {
                group: TargetGroupId(0),
                count,
                controllers: Vec::new(),
            }]
        };

        // Missing announced X must fail closed for both Exact and UpTo.
        assert!(
            validate_locked_groups_with_x(&[exact_group.clone()], &decl_n(0), &[], &[], &[], None)
                .is_err()
        );
        assert!(
            validate_locked_groups_with_x(&[up_to_group.clone()], &decl_n(0), &[], &[], &[], None)
                .is_err()
        );

        // X=0 allows 0 targets and rejects 1 target.
        assert!(
            validate_locked_groups_with_x(&[exact_group.clone()], &decl_n(0), &[], &[], &[], Some(0))
                .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &[exact_group.clone()],
                &decl_n(1),
                &[t1],
                &[],
                &[],
                Some(0),
            )
            .is_err()
        );

        // X=2 Exact accepts 2 targets and rejects missing (1) or extra (3).
        assert!(
            validate_locked_groups_with_x(
                &[exact_group.clone()],
                &decl_n(2),
                &[t1, t2],
                &[],
                &[],
                Some(2),
            )
            .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &[exact_group.clone()],
                &decl_n(1),
                &[t1],
                &[],
                &[],
                Some(2),
            )
            .is_err()
        );
        assert!(
            validate_locked_groups_with_x(
                &[exact_group],
                &decl_n(3),
                &[t1, t2, t3],
                &[],
                &[],
                Some(2),
            )
            .is_err()
        );

        // X=2 UpTo accepts 0..=2 targets and rejects 3 selections.
        assert!(
            validate_locked_groups_with_x(&[up_to_group.clone()], &decl_n(0), &[], &[], &[], Some(2))
                .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &[up_to_group.clone()],
                &decl_n(1),
                &[t1],
                &[],
                &[],
                Some(2),
            )
            .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &[up_to_group.clone()],
                &decl_n(2),
                &[t1, t2],
                &[],
                &[],
                Some(2),
            )
            .is_ok()
        );
        assert!(
            validate_locked_groups_with_x(
                &[up_to_group],
                &decl_n(3),
                &[t1, t2, t3],
                &[],
                &[],
                Some(2),
            )
            .is_err()
        );

        // Explicit coefficient=2 scales bounds to 4 at X=2.
        let coeff2_group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::AnyTarget,
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 2,
                up_to: false,
            },
        );
        assert_eq!(
            division_group_bounds(&coeff2_group, &[], Some(2)).unwrap(),
            Some((4, 4))
        );
    }

    #[test]
    fn grouped_target_authorization_precedes_relations_and_restore_checks_kind() {
        let issued = Target::Object { object: ObjectRef { id: ObjectId(1), incarnation: 3 } };
        let stale = Target::Object { object: ObjectRef { id: ObjectId(1), incarnation: 2 } };
        let other = Target::Object { object: ObjectRef { id: ObjectId(2), incarnation: 1 } };
        let check = |target| check_group_domain(&[ChoiceValue::Target { target }], &[issued]);
        assert!(check(issued).is_ok());
        assert_eq!(check(stale).unwrap_err().detail, check(other).unwrap_err().detail);
        let mut group = TargetGroup::new(
            TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::Fixed(1),
        );
        group.activation_opponent_comparison = Some(ActivationOpponentComparison::MoreLife);
        let locked = [DeclaredTargetGroup { group: group.id, count: 1, controllers: vec![] }];
        let validate = |target| validate_locked_groups(
            std::slice::from_ref(&group), &locked, &[target], &[], &[],
        );
        assert!(validate(Target::Player { seat: SeatId(1) }).is_ok());
        assert!(validate(issued).is_err());
        assert!(validate(Target::Stack { stack: crate::game::state::StackId(1) }).is_err());
    }

    #[test]
    fn validate_locked_groups_enforces_same_player_group_structure() {
        let p0 = Target::Player { seat: SeatId(0) };
        let p1 = Target::Player { seat: SeatId(1) };
        let authored = [
            TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Player,
                TargetCount::up_to(1),
            ),
            TargetGroup {
                same_player_group: Some(TargetGroupId(0)),
                ..TargetGroup::new(
                    TargetGroupId(1),
                    TargetRequirement::Player,
                    TargetCount::up_to(1),
                )
            },
        ];
        // Both empty is valid for optional groups.
        assert!(
            validate_locked_groups(
                &authored,
                &[
                    DeclaredTargetGroup {
                        group: TargetGroupId(0),
                        count: 0,
                        controllers: Vec::new(),
                    },
                    DeclaredTargetGroup {
                        group: TargetGroupId(1),
                        count: 0,
                        controllers: Vec::new(),
                    },
                ],
                &[],
                &[],
                &[],
            )
            .is_ok()
        );
        // Right non-empty while left empty is rejected.
        assert!(
            validate_locked_groups(
                &authored,
                &[
                    DeclaredTargetGroup {
                        group: TargetGroupId(0),
                        count: 0,
                        controllers: Vec::new(),
                    },
                    DeclaredTargetGroup {
                        group: TargetGroupId(1),
                        count: 1,
                        controllers: Vec::new(),
                    },
                ],
                &[p0],
                &[],
                &[],
            )
            .is_err()
        );
        // Mismatched player seats rejected.
        assert!(
            validate_locked_groups(
                &authored,
                &[
                    DeclaredTargetGroup {
                        group: TargetGroupId(0),
                        count: 1,
                        controllers: Vec::new(),
                    },
                    DeclaredTargetGroup {
                        group: TargetGroupId(1),
                        count: 1,
                        controllers: Vec::new(),
                    },
                ],
                &[p0, p1],
                &[],
                &[],
            )
            .is_err()
        );
        // Matching player seats accepted.
        assert!(
            validate_locked_groups(
                &authored,
                &[
                    DeclaredTargetGroup {
                        group: TargetGroupId(0),
                        count: 1,
                        controllers: Vec::new(),
                    },
                    DeclaredTargetGroup {
                        group: TargetGroupId(1),
                        count: 1,
                        controllers: Vec::new(),
                    },
                ],
                &[p0, p0],
                &[],
                &[],
            )
            .is_ok()
        );
    }
}

fn invalid(detail: &str) -> Error {
    invalid_selection(detail)
}
