//! Shared multi-target slot planning and validation limits for authored programs.

use super::instruction::{
    ControlTarget, CopySpecOrigin, CounterTargetDestination, ExchangePermanentRef, LinkedExileSubject,
};
use super::library::{LibraryInstruction, MillPlayer};
use super::quantity::{AmountExpr, BoundAmountRef};
use super::{Operation, RecipientRef, TargetRequirement};

pub fn optional_destroy_player_mill_groups(
    targets: &[TargetRequirement], groups: &[super::action_targets::TargetGroup],
) -> bool {
    use super::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use super::{CardType, ObjectPredicate};
    use crate::game::state::Zone;
    let [creature, player] = groups else { return false; };
    let creature_domain = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
        ..Default::default()
    }};
    targets.is_empty()
        && matches!(creature.count, TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })
        && (creature.requirement == TargetRequirement::Creature || creature.requirement == creature_domain)
        && *creature == TargetGroup::new(TargetGroupId(0), creature.requirement.clone(), creature.count)
        && matches!(player.count, TargetCount::Fixed(1) | TargetCount::Range { minimum: 1, maximum: 1 })
        && *player == TargetGroup::new(TargetGroupId(1), TargetRequirement::Player, player.count)
}

pub fn optional_destroy_player_mill_body(count: u16) -> [Operation; 2] {
    [
        Operation::Destroy { target: 0 },
        Operation::Library { instruction: LibraryInstruction::Mill {
            count, player: MillPlayer::TargetGroup { group: 1 },
        }},
    ]
}

pub(crate) fn admits_optional_destroy_player_mill(
    ability: &super::AbilityDefinition, targets: &[TargetRequirement],
    groups: &[super::action_targets::TargetGroup],
) -> bool {
    let [_, Operation::Library { instruction: LibraryInstruction::Mill {
        count, player: MillPlayer::TargetGroup { group: 1 },
    }}] = ability.instructions.as_slice() else { return false; };
    *count > 0 && is_self_entry(ability) && !ability.has_mode_shape()
        && optional_destroy_player_mill_groups(targets, groups)
        && ability.instructions == optional_destroy_player_mill_body(*count)
}

pub fn optional_exile_power_life_groups(
    targets: &[TargetRequirement], groups: &[super::action_targets::TargetGroup],
) -> bool {
    use super::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use super::{CardType, ObjectPredicate};
    use crate::game::state::Zone;
    let [group] = groups else { return false; };
    targets.is_empty()
        && matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })
        && *group == TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                exclude_source: true, ..Default::default()
            },
        }, group.count)
}

pub fn optional_exile_power_life_body() -> [Operation; 2] {
    use super::quantity::EffectiveStat;
    [
        Operation::Exile { target: 0 },
        Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot: 0, characteristic: EffectiveStat::Power,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        },
    ]
}

pub(crate) fn admits_optional_exile_power_life(
    ability: &super::AbilityDefinition, targets: &[TargetRequirement],
    groups: &[super::action_targets::TargetGroup],
) -> bool {
    is_self_entry(ability) && !ability.has_mode_shape() && optional_exile_power_life_groups(targets, groups)
        && ability.instructions == optional_exile_power_life_body()
}

fn is_self_entry(ability: &super::AbilityDefinition) -> bool {
    use super::{AbilityKind, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let AbilityKind::Triggered { event } = &ability.kind else { return false; };
    matches!(event, TriggerEvent::SelfEnteredBattlefield)
        || matches!(event.subscriptions(), [sub]
            if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(sub.timing, Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                }))
}

const MAX_MULTI_TARGET_DEPTH: u8 = 1;
const MAX_SIMPLE_MULTI_TARGETS: usize = 4;
const MAX_DESTRUCTION_BATCH_TARGETS: usize = 6;
const MAX_ADD_COUNTERS_BATCH_TARGETS: usize = 6;

fn is_creature_power_damage_pair(instructions: &[Operation]) -> bool {
    matches!(
        instructions,
        [
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                ..
            },
            ..
        ]
    )
}

fn is_v6_creature_power_damage_prelude_op(operation: &Operation) -> bool {
    match operation {
        Operation::ModifyTarget { target: 0, .. }
        | Operation::ModifyTargetDynamic { target: 0, .. }
        | Operation::ModifySelection { .. }
        | Operation::AddCounters { target: 0, .. }
        | Operation::Proliferate | Operation::ProliferateForCreatureArrivals => true,
        Operation::Conditional {
            then_body,
            else_body,
            ..
        } => {
            !then_body.is_empty()
                && then_body.iter().all(is_v6_creature_power_damage_prelude_op)
                && else_body.iter().all(is_v6_creature_power_damage_prelude_op)
        }
        _ => false,
    }
}

/// Returns `true` when `version >= 6` and `instructions` consists of one or more
/// slot-0 prelude ops (`ModifyTarget`, `ModifyTargetDynamic`, `AddCounters`, `Proliferate`,
/// or `Conditional` wrapping those prelude ops)
/// followed by a single `CreaturePowerDamage { source: 0, recipient: 1, .. }`.
pub(crate) fn is_v6_prelude_creature_power_damage_pair(
    instructions: &[Operation],
    version: u16,
) -> bool {
    if version < 6 {
        return false;
    }
    let Some((last, preludes)) = instructions.split_last() else {
        return false;
    };
    !preludes.is_empty()
        && matches!(
            last,
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                ..
            }
        )
        && preludes.iter().all(is_v6_creature_power_damage_prelude_op)
}

fn is_simple_tap_control_op(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::TapTarget { .. }
            | Operation::UntapTarget { .. }
            | Operation::Detain { .. }
            | Operation::Suspect { .. }
            | Operation::ProhibitNextUntap { .. }
            | Operation::TapTargetWhileSourceRemainsTapped { .. }
            | Operation::GrantDeclarationRestriction { .. }
            | Operation::Earthbend { .. }
    )
}

fn unique_destruction_batch_slots(body: &[Operation]) -> Option<usize> {
    if body.is_empty() {
        return None;
    }
    let mut seen = Vec::with_capacity(body.len());
    for child in body {
        let Operation::DestructionBatch { batch } = child else {
            return None;
        };
        let RecipientRef::AnnouncedTarget { slot } = batch.recipients else {
            return None;
        };
        if seen.contains(&slot) {
            return None;
        }
        seen.push(slot);
    }
    Some(body.len().min(MAX_DESTRUCTION_BATCH_TARGETS))
}

fn distinct_clause_target_limit(ops: &[Operation]) -> Option<usize> {
    if ops.len() < 2 {
        return None;
    }
    let mut seen = Vec::with_capacity(ops.len());
    for op in ops {
        let slot = match op {
            Operation::ModifyTarget { .. }
            | Operation::ModifyTargetBoundSelection { .. }
            | Operation::Destroy { .. }
            | Operation::Damage { .. }
            | Operation::CounterStackTarget { .. }
            | Operation::Earthbend { .. } => op.target_slot()?,
            Operation::DestructionBatch { batch } => match batch.recipients {
                RecipientRef::AnnouncedTarget { slot } => usize::from(slot),
                _ => return None,
            },
            _ => return None,
        };
        if !seen.contains(&slot) {
            seen.push(slot);
        }
    }
    seen.sort_unstable();
    let count = seen.len();
    (count >= 2
        && count <= MAX_SIMPLE_MULTI_TARGETS
        && seen.iter().enumerate().all(|(idx, slot)| *slot == idx))
    .then_some(count)
}

fn multi_target_limit_inner(instructions: &[Operation], remaining_depth: u8) -> Option<usize> {
    if matches!(
        instructions,
        [
            Operation::Earthbend { target: 0, .. },
            Operation::Earthbend { target: 1, .. },
            Operation::GainLife { .. }
        ]
    ) {
        return Some(2);
    }
    instructions.iter().find_map(|operation| match operation {
        Operation::AttachTargetEquipment { to_source: false } | Operation::AttachTargetAuraOrEquipment => Some(2),
        Operation::ReanimateTargets { targets: slots, .. }
        | Operation::ExileTargets { targets: slots }
        | Operation::ReturnToHandTargets { targets: slots }
        | Operation::ModifyTargets { targets: slots, .. }
        | Operation::DoubleCountersOnTargets { targets: slots, .. }
        | Operation::DestroyTargets { targets: slots, .. }
        | Operation::LinkedExileSetup {
            subject: LinkedExileSubject::Targets { slots },
            ..
        } if !slots.is_empty() => Some(slots.len().min(MAX_SIMPLE_MULTI_TARGETS)),
        Operation::AddCountersToTargets { targets: slots, .. } if !slots.is_empty() => {
            Some(slots.len().min(MAX_ADD_COUNTERS_BATCH_TARGETS))
        }
        Operation::MoveCounters {
            from: Some(from),
            to: Some(to),
            ..
        } if from != to => Some(2),
        Operation::ExchangePermanentControl {
            left: ExchangePermanentRef::Target { slot: left },
            right: ExchangePermanentRef::Target { slot: right },
        } if left != right => Some(2),
        Operation::GiveControl {
            target: ControlTarget::Target { slot: target },
            recipient: RecipientRef::AnnouncedTarget { slot: recipient },
            ..
        } if target != recipient => Some(2),
        Operation::ExchangeLifeTotals {
            first: RecipientRef::AnnouncedTarget { slot: first },
            second: RecipientRef::AnnouncedTarget { slot: second },
        } if first != second => Some(2),
        Operation::Sequence { body }
            if matches!(
                body.as_slice(),
                [
                    Operation::Earthbend { target: 0, .. },
                    Operation::Earthbend { target: 1, .. },
                    Operation::GainLife { .. }
                ]
            ) =>
        {
            Some(2)
        }
        Operation::Sequence { body }
            if !body.is_empty() && body.iter().all(is_simple_tap_control_op) =>
        {
            Some(body.len().min(MAX_SIMPLE_MULTI_TARGETS))
        }
        Operation::Sequence { body } => {
            unique_destruction_batch_slots(body).or_else(|| distinct_clause_target_limit(body))
        }
        Operation::OptionalControlled { optional } if remaining_depth > 0 => {
            multi_target_limit_inner(&optional.body, remaining_depth - 1)
        }
        Operation::OfferOptionalPayment {
            then_body,
            else_body,
            ..
        }
        | Operation::Conditional {
            then_body,
            else_body,
            ..
        } if remaining_depth > 0 => {
            let then_limit = multi_target_limit_inner(then_body, remaining_depth - 1)
                .or_else(|| {
                    (is_creature_power_damage_pair(then_body)
                        || is_v6_prelude_creature_power_damage_pair(then_body, 6))
                    .then_some(2)
                });
            let else_limit = multi_target_limit_inner(else_body, remaining_depth - 1)
                .or_else(|| {
                    (is_creature_power_damage_pair(else_body)
                        || is_v6_prelude_creature_power_damage_pair(else_body, 6))
                    .then_some(2)
                });
            match (then_limit, else_limit) {
                (Some(a), Some(b)) => Some(a.max(b)),
                (a, b) => a.or(b),
            }
        }
        Operation::CopyUntilEndOfTurn {
            scope: crate::game::artifacts::instruction::TemporaryCopyScope::TargetFromTarget {
                receiver,
                model,
            },
            ..
        } if receiver != model => Some(2),
        Operation::CreateTokenCopy {
            target,
            origin,
            recipient: Some(RecipientRef::AnnouncedTarget { slot }),
            ..
        } if !matches!(
            origin,
            CopySpecOrigin::Source
                | CopySpecOrigin::EventObject
                | CopySpecOrigin::SourceAttachment
        ) && *slot != *target => Some(2),
        _ => None,
    })
}

/// The final permanent clause of a counterspell uses its own announced target.
pub(crate) fn counter_then_permanent_clause(instructions: &[Operation]) -> bool {
    matches!(instructions,
        [
            Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard },
            Operation::ReturnToHand { target: 1 },
        ] | [
            Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard },
            Operation::Draw { amount: 1 },
            Operation::Library { instruction: LibraryInstruction::Mill { count: 3, player: MillPlayer::Controller } },
            Operation::UntapTarget { target: 1 },
        ]
    )
}

/// Closed repeatable-three modal programs retain zero or one flat target per branch.
pub(crate) fn uses_occurrence_local_modes(ability: &super::AbilityDefinition, version: u16) -> bool {
    version >= 6 && matches!(ability.kind, super::AbilityKind::Spell) && ability.allow_repeat_modes
        && ability.effective_mode_bounds() == Some((3, 3)) && ability.modes.len() == 3
        && ability.instructions.is_empty() && ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.modes.iter().all(|mode| !mode.instructions.is_empty()
            && mode.target_groups.is_empty() && mode.targets.len() <= 1 && !mode.distinct_this_turn)
}

/// Each picked branch contributes exactly one instruction and one independently chosen target.
pub(crate) fn is_exact_monocolored_mode_return(ability: &super::AbilityDefinition, version: u16) -> bool {
    use super::{AbilityKind, CardType, ObjectPredicate};
    use super::instruction::GoadCreatureScope;
    use super::object_predicate::TargetPredicateFilter;
    use crate::game::layers::Modifier;
    use crate::game::state::Zone;

    let [graveyard, creature, player] = ability.modes.as_slice() else { return false };
    version >= 6 && matches!(ability.kind, AbilityKind::Spell) && ability.allow_repeat_modes
        && ability.effective_mode_bounds() == Some((3, 3))
        && ability.instructions.is_empty() && ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.modes.iter().all(|mode| mode.target_groups.is_empty() && !mode.distinct_this_turn)
        && graveyard.targets == [TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Instant, CardType::Sorcery],
                target_predicate: Some(TargetPredicateFilter::Monocolored),
                ..Default::default()
            },
            maximum_mana_value: None,
        }]
        && graveyard.instructions == [Operation::ReturnToHand { target: 0 }]
        && creature.targets == [TargetRequirement::Creature]
        && creature.instructions == [Operation::ModifyTarget {
            target: 0, modifier: Modifier { power: -3, toughness: -3, ..Default::default() },
            condition: None,
        }]
        && player.targets == [TargetRequirement::Player]
        && player.instructions == [Operation::GoadCreatures { scope: GoadCreatureScope::TargetPlayer }]
}

pub(crate) fn damage_then_tap_next_untap(instructions: &[Operation]) -> bool {
    matches!(instructions, [
        Operation::Damage { amount: 1.., target: 0 },
        Operation::TapTarget { target: 1 },
        Operation::ProhibitNextUntap { target: 1, steps: 1 },
    ])
}

pub(crate) fn independent_combat_prevention(instructions: &[Operation]) -> bool {
    use super::instruction::{DamagePreventionKind as Kind, DamagePreventionMode as Mode,
        DamagePreventionSubject as Subject};
    use super::prevention_scope::{DamagePreventionScope, ScopeObjectRef};

    matches!(instructions, [
        Operation::CreateDamagePreventionShield {
            subject: Subject::Any, mode: Mode::All, damage_kind: Kind::Combat,
            application_group: None, scope: Some(scope), aftermath: None,
        },
        Operation::CreateDamagePreventionShield {
            subject: Subject::Target { slot: 1 }, mode: Mode::All, damage_kind: Kind::Combat,
            application_group: None, scope: None, aftermath: None,
        },
    ] if *scope == DamagePreventionScope {
        source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
        source_characteristics_all: vec!["creature".into()],
        ..Default::default()
    })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OrderedDrawTargetPlan {
    Converge,
    Destruction,
}

impl OrderedDrawTargetPlan {
    pub(crate) fn for_body(instructions: &[Operation]) -> Option<Self> {
        use super::recipient::{DestructionBatch, RegenerationPolicy};
        use crate::game::state::Zone;
        match instructions {
            [
                Operation::DrawForAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount) },
                Operation::DamageAmount { target: 1, amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount) },
                Operation::GainLifeAmount { amount: AmountExpr::Captured(BoundAmountRef::CastManaColorCount),
                    recipient: RecipientRef::Controller },
            ] => Some(Self::Converge),
            [
                Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                }},
                Operation::DrawFor { amount: 4, recipient: RecipientRef::AnnouncedTarget { slot: 1 }},
                Operation::ExtraTurn { recipient: RecipientRef::Controller },
                Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
            ] => Some(Self::Destruction),
            _ => None,
        }
    }

    pub(crate) fn matches_targets(self, targets: &[TargetRequirement]) -> bool {
        use super::ObjectPredicate;
        use crate::game::state::Zone;
        match self {
            Self::Converge => targets == [TargetRequirement::Player, TargetRequirement::AnyTarget],
            Self::Destruction => targets == [
                TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                }},
                TargetRequirement::Player,
            ],
        }
    }
}

/// Returns the maximum number of declared target slots permitted for a V6+
/// instruction body that uses an admitted multi-target plan.
pub(crate) fn multi_target_limit(instructions: &[Operation], version: u16) -> Option<usize> {
    if version < 6 {
        return None;
    }
    if matches!(instructions, [
        Operation::GainLifeAmount {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            amount: super::quantity::AmountExpr::Fixed(1..),
        },
        Operation::Damage { target: 1, amount: 1.. },
        Operation::Draw { amount: 1.. },
    ]) {
        return Some(2);
    }
    if matches!(instructions, [
        Operation::DestructionBatch { batch: super::recipient::DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
            regeneration: super::recipient::RegenerationPolicy::Allowed,
        }},
        Operation::PlaceCountersOnTargetPlayerSet { target: 1, .. },
    ]) {
        return Some(2);
    }
    if damage_then_tap_next_untap(instructions)
        || OrderedDrawTargetPlan::for_body(instructions).is_some()
        || independent_combat_prevention(instructions)
        || counter_then_permanent_clause(instructions) || matches!(instructions, [
        Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
        Operation::DrawForAmount { target: 1, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
    ]) {
        return Some(2);
    }
    // Two ordered, independently revalidated slots. Keep the exact roles
    // here so a multiplier on the recipient or a controller mill cannot
    // manufacture a second target. Operand validation checks target kinds.
    if matches!(
        instructions,
        [
            Operation::MultiplyStats {
                target: super::instruction::MultiplyStatsTarget::Target { slot: 0 },
                stat: super::instruction::MultipliedStat::PowerAndToughness,
                factor: 2,
                keywords,
            },
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: crate::game::combat::creature_damage::CreatureDamageMode::Fight,
            },
        ] if keywords.is_empty()
    ) || matches!(
        instructions,
        [
            Operation::ModifyTarget { target: 0, condition: None, .. },
            Operation::Library {
                instruction: super::library::LibraryInstruction::Mill {
                    player: super::library::MillPlayer::Target { slot: 1 },
                    count: 1..,
                },
            },
        ]
    ) {
        return Some(2);
    }
    multi_target_limit_inner(instructions, MAX_MULTI_TARGET_DEPTH).or_else(|| {
        distinct_clause_target_limit(instructions).or_else(|| {
            (is_creature_power_damage_pair(instructions)
                || is_v6_prelude_creature_power_damage_pair(instructions, version))
            .then_some(2)
        })
    })
}

pub(crate) fn is_tap_state_choice(slot: u8, options: &[Vec<Operation>]) -> bool {
    matches!(options, [tap, untap, decline] if decline.is_empty()
        && tap == &[Operation::TapTarget { target: slot }]
        && untap == &[Operation::UntapTarget { target: slot }])
}

pub(crate) fn has_tap_state_choice(instructions: &[Operation]) -> bool {
    instructions.iter().any(|operation| {
        matches!(operation, Operation::ChooseOption { target: Some(_), options, .. }
            if options.iter().flatten().any(|op| matches!(op, Operation::TapTarget { .. }))
            && options.iter().flatten().any(|op| matches!(op, Operation::UntapTarget { .. })))
    })
}

pub(crate) fn is_distinct_tap_state_pair(instructions: &[Operation]) -> bool {
    let (first, second) = match instructions {
        [first, second] | [first, second, Operation::EncodeCipher] => (first, second),
        _ => return false,
    };
    [first, second].into_iter().zip([0, 1]).all(|(operation, slot)| {
        matches!(operation, Operation::ChooseOption {
            player: RecipientRef::Controller, target: Some(target), options,
        } if *target == slot && is_tap_state_choice(slot, options))
    })
}

/// Checks whether `targets.len()` is permitted for `instructions` under the
/// given schema `version` and `grouped_min_version`.
pub(crate) fn target_slots_within_limit(
    targets: &[TargetRequirement],
    instructions: &[Operation],
    version: u16,
    grouped_min_version: u16,
) -> bool {
    if targets.len() <= 1 {
        return true;
    }
    if version >= grouped_min_version
        && targets.len() == 2
        && is_creature_power_damage_pair(instructions)
    {
        return true;
    }
    if version >= 6 {
        if targets.len() == 2 && is_v6_prelude_creature_power_damage_pair(instructions, version) {
            return true;
        }
        if let Some(limit) = multi_target_limit(instructions, version) {
            return targets.len() <= limit;
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{
        DestructionBatch, OptionalControlled, RegenerationPolicy,
    };
    use crate::game::artifacts::{CardType, ControllerRelation, CounterKind, ObjectPredicate};
    use crate::game::combat::creature_damage::CreatureDamageMode;
    use crate::game::layers::Modifier;
    use crate::game::state::Zone;

    fn targets(count: usize) -> Vec<TargetRequirement> {
        vec![TargetRequirement::Player; count]
    }

    fn destroy_slot(slot: u8) -> Operation {
        Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot },
                regeneration: RegenerationPolicy::Allowed,
            },
        }
    }

    fn offer_optional_payment(then_body: Vec<Operation>, else_body: Vec<Operation>) -> Operation {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        serde_json::from_value(serde_json::json!({
            "op": "offer_optional_payment",
            "payer": "controller",
            "cost": {
                "kind": "sacrifice",
                "predicate": predicate,
                "amount": 1
            },
            "then_body": then_body,
            "else_body": else_body
        }))
        .expect("valid OfferOptionalPayment wire fixture")
    }

    #[test]
    fn untap_target_sequence_allows_pair_on_v6_only() {
        let ops = [Operation::Sequence {
            body: vec![
                Operation::UntapTarget { target: 0 },
                Operation::UntapTarget { target: 1 },
            ],
        }];
        assert_eq!(multi_target_limit(&ops, 6), Some(2));
        assert_eq!(multi_target_limit(&ops, 5), None);
        assert!(target_slots_within_limit(&targets(2), &ops, 6, 4));
        assert!(!target_slots_within_limit(&targets(2), &ops, 5, 4));
        assert!(!target_slots_within_limit(&targets(3), &ops, 6, 4));
    }

    #[test]
    fn optional_controlled_and_optional_payment_recurse_depth_one() {
        // Noggle Hedge-Mage shape: OptionalControlled wrapping TapTarget sequence.
        let noggle = [Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Sequence {
                    body: vec![
                        Operation::TapTarget { target: 0 },
                        Operation::TapTarget { target: 1 },
                    ],
                }],
            },
        }];
        assert_eq!(multi_target_limit(&noggle, 6), Some(2));
        assert_eq!(multi_target_limit(&noggle, 5), None);
        assert!(target_slots_within_limit(&targets(2), &noggle, 6, 4));
        assert!(!target_slots_within_limit(&targets(2), &noggle, 5, 4));

        // Victimize shape: OfferOptionalPayment wrapping ReanimateTargets pair.
        let victimize = [offer_optional_payment(
            vec![Operation::ReanimateTargets {
                targets: vec![0, 1],
                tapped: true,
                entry_counter: None,
            }],
            Vec::new(),
        )];
        assert_eq!(multi_target_limit(&victimize, 6), Some(2));
        assert_eq!(multi_target_limit(&victimize, 5), None);

        // Max across then_body and else_body.
        let both_branches = [offer_optional_payment(
            vec![Operation::ReanimateTargets {
                targets: vec![0, 1],
                tapped: false,
                entry_counter: None,
            }],
            vec![Operation::ReturnToHandTargets {
                targets: vec![0, 1, 2],
            }],
        )];
        assert_eq!(multi_target_limit(&both_branches, 6), Some(3));

        // Depth > 1 recursion stays rejected.
        let too_deep = [Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: victimize.to_vec(),
            },
        }];
        assert_eq!(multi_target_limit(&too_deep, 6), None);
        assert!(!target_slots_within_limit(&targets(2), &too_deep, 6, 4));
    }

    #[test]
    fn return_to_hand_targets_and_reanimate_cap_at_four() {
        let bounce_pair = [Operation::ReturnToHandTargets {
            targets: vec![0, 1],
        }];
        assert_eq!(multi_target_limit(&bounce_pair, 6), Some(2));
        assert_eq!(multi_target_limit(&bounce_pair, 5), None);
        assert!(target_slots_within_limit(&targets(2), &bounce_pair, 6, 4));
        assert!(!target_slots_within_limit(&targets(3), &bounce_pair, 6, 4));

        let bounce_five = [Operation::ReturnToHandTargets {
            targets: vec![0, 1, 2, 3, 4],
        }];
        assert_eq!(multi_target_limit(&bounce_five, 6), Some(4));
        assert!(target_slots_within_limit(&targets(4), &bounce_five, 6, 4));
        assert!(!target_slots_within_limit(&targets(5), &bounce_five, 6, 4));

        let tap_five = [Operation::Sequence {
            body: (0..5)
                .map(|target| Operation::TapTarget { target })
                .collect(),
        }];
        assert_eq!(multi_target_limit(&tap_five, 6), Some(4));
        assert!(!target_slots_within_limit(&targets(5), &tap_five, 6, 4));
    }

    #[test]
    fn destruction_batch_sequence_allows_up_to_six_unique_slots_on_v6() {
        let hex = [Operation::Sequence {
            body: (0..6).map(destroy_slot).collect(),
        }];
        assert_eq!(multi_target_limit(&hex, 6), Some(6));
        assert_eq!(multi_target_limit(&hex, 5), None);
        assert!(target_slots_within_limit(&targets(6), &hex, 6, 4));
        assert!(!target_slots_within_limit(&targets(6), &hex, 5, 4));

        let seven = [Operation::Sequence {
            body: (0..7).map(destroy_slot).collect(),
        }];
        assert_eq!(multi_target_limit(&seven, 6), Some(6));
        assert!(!target_slots_within_limit(&targets(7), &seven, 6, 4));

        let duplicate_slot = [Operation::Sequence {
            body: vec![destroy_slot(0), destroy_slot(0)],
        }];
        assert_eq!(multi_target_limit(&duplicate_slot, 6), None);

        let non_target_recipient = [Operation::Sequence {
            body: vec![
                destroy_slot(0),
                Operation::DestructionBatch {
                    batch: DestructionBatch {
                        recipients: RecipientRef::Controller,
                        regeneration: RegenerationPolicy::Allowed,
                    },
                },
            ],
        }];
        assert_eq!(multi_target_limit(&non_target_recipient, 6), None);
    }

    #[test]
    fn mixed_sequences_stay_rejected() {
        let tap_and_destroy = [Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::Destroy { target: 1 },
            ],
        }];
        assert_eq!(multi_target_limit(&tap_and_destroy, 6), None);

        let tap_and_batch = [Operation::Sequence {
            body: vec![Operation::TapTarget { target: 0 }, destroy_slot(1)],
        }];
        assert_eq!(multi_target_limit(&tap_and_batch, 6), None);

        let batch_and_draw = [Operation::Sequence {
            body: vec![destroy_slot(0), Operation::Draw { amount: 1 }],
        }];
        assert_eq!(multi_target_limit(&batch_and_draw, 6), None);
    }

    #[test]
    fn multi_prelude_creature_power_damage_pair_allows_two_targets_on_v6_only() {
        // Nature's Way / Diplomatic Relations shape: 2 slot-0 preludes + one-sided damage.
        let ops = [
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            },
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            },
        ];
        assert!(is_v6_prelude_creature_power_damage_pair(&ops, 6));
        assert!(!is_v6_prelude_creature_power_damage_pair(&ops, 5));
        assert_eq!(multi_target_limit(&ops, 6), Some(2));
        assert!(target_slots_within_limit(&targets(2), &ops, 6, 4));
        assert!(!target_slots_within_limit(&targets(3), &ops, 6, 4));
        assert!(!target_slots_within_limit(&targets(2), &ops, 5, 4));

        // Wrong prelude target slot stays rejected.
        let bad_prelude = [
            Operation::ModifyTarget {
                target: 1,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            },
            Operation::Proliferate,
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            },
        ];
        assert!(!is_v6_prelude_creature_power_damage_pair(&bad_prelude, 6));
        assert_eq!(multi_target_limit(&bad_prelude, 6), None);
    }

    #[test]
    fn dynamic_prelude_creature_power_damage_pair_allows_two_targets_on_v6_only() {
        let ops = [
            Operation::ModifyTargetDynamic {
                target: 0,
                power: AmountExpr::Fixed(2),
                toughness: AmountExpr::Fixed(2),
                keywords: Vec::new(),
                up_to: None,
                condition: None,
            },
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            },
        ];
        assert!(is_v6_prelude_creature_power_damage_pair(&ops, 6));
        assert!(!is_v6_prelude_creature_power_damage_pair(&ops, 5));
        assert!(target_slots_within_limit(&targets(2), &ops, 6, 4));
    }

    #[test]
    fn create_token_copy_pair_preserved() {
        let ops = [Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 1 }),
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        }];
        assert_eq!(multi_target_limit(&ops, 6), Some(2));
        assert!(target_slots_within_limit(&targets(2), &ops, 6, 4));
        assert!(!target_slots_within_limit(&targets(2), &ops, 5, 4));
        assert!(!target_slots_within_limit(&targets(3), &ops, 6, 4));
    }

    #[test]
    fn distinct_clause_target_limit_covers_modify_destroy_counter_damage_pairs() {
        let maw_of_hell = [
            Operation::Destroy { target: 0 },
            Operation::Damage {
                target: 1,
                amount: 13,
            },
        ];
        assert_eq!(multi_target_limit(&maw_of_hell, 6), Some(2));
        assert_eq!(multi_target_limit(&maw_of_hell, 5), None);
        assert!(target_slots_within_limit(&targets(2), &maw_of_hell, 6, 4));
        assert!(!target_slots_within_limit(&targets(3), &maw_of_hell, 6, 4));

        let gapped = [
            Operation::Destroy { target: 0 },
            Operation::Damage {
                target: 2,
                amount: 3,
            },
        ];
        assert_eq!(multi_target_limit(&gapped, 6), None);
        assert!(!target_slots_within_limit(&targets(3), &gapped, 6, 4));
    }

    #[test]
    fn add_counters_to_targets_allows_up_to_six_slots_on_v6() {
        use crate::game::artifacts::instruction::MultiTargetCounterAmount;

        let empty = [Operation::AddCountersToTargets {
            targets: vec![],
            kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: None,
            support_source_context: None,
            announced_target_count: false,
        }];
        assert_eq!(multi_target_limit(&empty, 6), None);

        let four = [Operation::AddCountersToTargets {
            targets: vec![0, 1, 2, 3],
            kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: Some(4),
            support_source_context: None,
            announced_target_count: false,
        }];
        assert_eq!(multi_target_limit(&four, 6), Some(4));
        assert_eq!(multi_target_limit(&four, 5), None);
        assert!(target_slots_within_limit(&targets(4), &four, 6, 4));
        assert!(!target_slots_within_limit(&targets(5), &four, 6, 4));

        let six = [Operation::AddCountersToTargets {
            targets: vec![0, 1, 2, 3, 4, 5],
            kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: Some(6),
            support_source_context: None,
            announced_target_count: false,
        }];
        assert_eq!(multi_target_limit(&six, 6), Some(6));
        assert_eq!(multi_target_limit(&six, 5), None);
        assert!(target_slots_within_limit(&targets(6), &six, 6, 4));
        assert!(!target_slots_within_limit(&targets(6), &six, 5, 4));

        let seven = [Operation::AddCountersToTargets {
            targets: vec![0, 1, 2, 3, 4, 5, 6],
            kind: CounterKind::PlusOnePlusOne,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: Some(7),
            support_source_context: None,
            announced_target_count: false,
        }];
        assert_eq!(multi_target_limit(&seven, 6), Some(6));
        assert!(!target_slots_within_limit(&targets(7), &seven, 6, 4));
    }
}
