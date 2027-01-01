use super::{invalid_artifact, stack_activation};
use crate::game::events;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, Catalog, Operation,
    RecipientRef, TargetRequirement, TriggerEvent,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::state::Zone;
use crate::game::wire::Error;
use crate::game::artifacts::instruction::{ControlTarget, ExchangePermanentRef};
use super::predicates::{
    battlefield_creature, has_selected_sacrifice, is_attack_occurrence_binding,
    is_permanent_target_requirement, is_resolving_kind, is_self_death, is_self_left_battlefield,
    is_self_tap, is_spell_or_triggered, tapped_controller_source,
};
use super::targets::operation_target_is_supported;

fn contains_fraction_of_subject(expr: &AmountExpr) -> bool {
    match expr {
        AmountExpr::FractionOfSubject { .. } => true,
        AmountExpr::Adjusted { expr: inner, .. } => contains_fraction_of_subject(inner),
        AmountExpr::Fixed(_)
        | AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. }
        | AmountExpr::Captured(_)
        | AmountExpr::ContextPlayerQuery { .. } => false,
    }
}

pub(super) fn validate_mill_count_binding(
    operation: &Operation,
    targets: &[TargetRequirement],
) -> Result<(), Error> {
    use crate::game::artifacts::library::{LibraryInstruction, MillPlayer};

    let Operation::Library {
        instruction:
            LibraryInstruction::MillAmount { amount, player }
            | LibraryInstruction::MillAmountAndFollowup { amount, player, .. },
    } = operation else {
        return Ok(());
    };
    let mut count = amount;
    while let AmountExpr::Adjusted { expr, .. } = count {
        count = expr;
    }
    if let AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot }) = count
        && (!matches!(player, MillPlayer::Target { slot: subject } if subject == slot)
            || !matches!(
                targets.get(usize::from(*slot)),
                Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
            ))
    {
        return Err(invalid_artifact(
            "selected-player graveyard count must reference the milled player target",
        ));
    }
    Ok(())
}

pub(super) fn validate_amounts(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> Result<(), Error> {
    for amount in operation.amount_operands() {
        amount.validate()?;
        if catalog.schema_version() < 6 && amount.requires_v6() {
            return Err(invalid_artifact(
                "effect amount operand requires artifact schema 6",
            ));
        }
        if contains_fraction_of_subject(amount) {
            let subject_admitted = match operation {
                Operation::LifeBatch { batch } => !matches!(
                    &batch.gain,
                    crate::game::artifacts::recipient::CompanionGain::Simultaneous {
                        amount: gain_amt,
                        ..
                    } if contains_fraction_of_subject(gain_amt)
                ),
                Operation::ChooseCardsApnap { .. }
                | Operation::Library {
                    instruction:
                        crate::game::artifacts::library::LibraryInstruction::MillAmount { .. }
                            | crate::game::artifacts::library::LibraryInstruction::MillAmountAndFollowup { .. },
                } => true,
                _ => false,
            };
            if !subject_admitted {
                return Err(invalid_artifact(
                    "fraction_of_subject requires a player life, mill library, or APNAP selection subject",
                ));
            }
        }
        if matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            && (catalog.schema_version() < 4
                || !matches!(ability.kind, AbilityKind::Spell)
                || !ability
                    .costs
                    .as_ref()
                    .is_some_and(|costs| costs.x_units > 0 || costs.has_announced_x_life()))
        {
            return Err(invalid_artifact(
                "X operand lacks its exact declared spell price",
            ));
        }
        if let AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) = amount
            && (catalog.schema_version() < 6
                || !matches!(ability.kind, AbilityKind::Spell)
                || !ability
                    .costs
                    .as_ref()
                    .is_some_and(|costs| costs.addons.iter().any(|addon| addon.slot == *slot)))
        {
            return Err(invalid_artifact(
                "paid addon quantity lacks its declared spell addon slot",
            ));
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount)
        ) {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "paid_entry_copy_count requires artifact schema 6",
                ));
            }
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact(
                    "paid_entry_copy_count requires a triggered ability",
                ));
            };
            if !event
                .subscriptions()
                .iter()
                .any(|sub| matches!(sub.timing, events::Timing::PaidEntryCopyEntry { .. }))
            {
                return Err(invalid_artifact(format!(
                    "ability {} trigger does not bind a paid_entry_copy entry receipt",
                    ability.id
                )));
            }
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::CastManaColorCount)
        ) && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell))
        {
            return Err(invalid_artifact(
                "cast_mana_color_count requires a schema-v6 spell ability",
            ));
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
        ) {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "committed_event_amount requires artifact schema 6",
                ));
            }
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact(
                    "committed_event_amount requires a triggered ability",
                ));
            };
            let ok = matches!(
                event,
                TriggerEvent::DamageDealt { .. }
                    | TriggerEvent::DamageDealtFiltered { .. }
                    | TriggerEvent::DamageDealtToSelf { .. }
                    | TriggerEvent::LifeChanged { .. }
                    | TriggerEvent::LifeGained { .. }
                    | TriggerEvent::LifeLost { .. }
                    | TriggerEvent::CounterPlaced { .. }
                    | TriggerEvent::CounterRemoved { .. }
            ) || event.subscriptions().iter().any(|sub| {
                matches!(
                    sub.timing,
                    events::Timing::SelfDamageDealt { .. }
                        | events::Timing::DamageDealtToSelf { .. }
                        | events::Timing::Life { .. }
                        | events::Timing::SelfCombatDamage { .. }
                        | events::Timing::EquippedCombatDamageToPlayer
                        | events::Timing::CounterPlaced { .. }
                )
            });
            if !ok {
                return Err(invalid_artifact(format!(
                    "ability {} trigger does not carry a committed scalar amount",
                    ability.id
                )));
            }
        }
        if matches!(
            amount,
            AmountExpr::Captured(
                BoundAmountRef::CommittedCastManaValue | BoundAmountRef::CommittedCastXValue
            )
        ) {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "committed cast spell amount requires artifact schema 6",
                ));
            }
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact(format!(
                    "ability {} lacks the declared amount scope",
                    ability.id
                )));
            };
            let ok = matches!(event, TriggerEvent::SpellCast { .. })
                || event.subscriptions().iter().any(|sub| {
                    matches!(sub.timing, events::Timing::SpellCast { .. })
                });
            if !ok {
                return Err(invalid_artifact(format!(
                    "ability {} lacks the declared amount scope",
                    ability.id
                )));
            }
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
        ) && !matches!(operation, Operation::GainLifeAmount { .. })
        {
            return Err(invalid_artifact(
                "retained zone result is outside its authorized life operand",
            ));
        }
        if matches!(
            amount,
            AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic { .. })
        ) {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "event_object_characteristic requires artifact schema 6",
                ));
            }
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact(
                    "event_object_characteristic requires a triggered ability",
                ));
            };
            let ok = matches!(
                event,
                TriggerEvent::SelfEnteredBattlefield
                    | TriggerEvent::EnteredBattlefield { .. }
                    | TriggerEvent::DiesObserverFiltered { .. }
                    | TriggerEvent::SpellCast { .. }
                    | TriggerEvent::SelfSpellCast
                    | TriggerEvent::SpellCastObserved { .. }
                    | TriggerEvent::SelfAttacked
                    | TriggerEvent::Attacked { .. }
                    | TriggerEvent::CounterPlaced { .. }
                    | TriggerEvent::CounterRemoved { .. }
                    | TriggerEvent::AttachmentChanged { .. }
                    | TriggerEvent::SelfMutated
            ) || event.subscriptions().iter().any(|sub| {
                matches!(
                    sub.timing,
                    events::Timing::Zone { .. }
                        | events::Timing::ZoneFiltered { .. }
                        | events::Timing::SpellCast { .. }
                        | events::Timing::Attack { .. }
                        | events::Timing::CounterPlaced { .. }
                        | events::Timing::Tap { .. }
                )
            });
            if !ok {
                return Err(invalid_artifact(format!(
                    "ability {} trigger does not bind an event object characteristic",
                    ability.id
                )));
            }
        }
        if let AmountExpr::Captured(BoundAmountRef::TargetCharacteristic { slot, .. }) = amount {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "target_characteristic requires artifact schema 6",
                ));
            }
            if usize::from(*slot) >= targets.len() {
                return Err(invalid_artifact(
                    "target_characteristic slot exceeds declared target count",
                ));
            }
        }
        if let AmountExpr::Captured(BoundAmountRef::TargetPlayerHandCount { slot }) = amount {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "target_player_hand_count requires artifact schema 6",
                ));
            }
            if usize::from(*slot) >= targets.len() {
                return Err(invalid_artifact(
                    "target_player_hand_count slot exceeds declared target count",
                ));
            }
        }
        if let AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot }) = amount {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "target_player_graveyard_count requires artifact schema 6",
                ));
            }
            if !matches!(
                targets.get(usize::from(*slot)),
                Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
            ) {
                return Err(invalid_artifact(
                    "target_player_graveyard_count requires a declared player target",
                ));
            }
        }
        if let AmountExpr::Captured(BoundAmountRef::PaidObject { slot, .. }) = amount {
            if !ability
                .costs
                .as_ref()
                .and_then(|cost| cost.object(*slot))
                .is_some_and(|object| {
                    matches!(
                        object,
                        crate::game::artifacts::cost::ObjectCost::Sacrifice { .. }
                    ) || matches!(
                        object,
                        crate::game::artifacts::cost::ObjectCost::Selected { term }
                            if term.is_sacrifice() && term.count == 1
                    )
                })
            {
                return Err(invalid_artifact(
                    "paid amount requires its declared creature sacrifice slot",
                ));
            }
        }
    }
    Ok(())
}

pub(super) fn validate_target_reference(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
    previous: Option<&Operation>,
    enclosing_choose_target: Option<usize>,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    let is_spell = matches!(ability.kind, AbilityKind::Spell);
    if let Operation::ReanimateTargets { targets: slots, .. }
    | Operation::ExileTargets { targets: slots }
    | Operation::ReturnToHandTargets { targets: slots }
    | Operation::AddCountersToTargets { targets: slots, .. }
    | Operation::ModifyTargets { targets: slots, .. }
    | Operation::LinkedExileSetup {
        subject: crate::game::artifacts::instruction::LinkedExileSubject::Targets { slots },
        ..
    } = operation
    {
        if matches!(
            operation,
            Operation::ReturnToHandTargets { .. }
                | Operation::AddCountersToTargets { .. }
                | Operation::ModifyTargets { .. }
        ) && targets.is_empty()
            && target_groups.len() == 1
        {
            let group = &target_groups[0];
            if let Operation::AddCountersToTargets {
                count: crate::game::artifacts::instruction::MultiTargetCounterAmount::AnnouncedX,
                announced_target_count: true,
                ..
            } = operation
                && slots.is_empty()
                && let crate::game::artifacts::action_targets::TargetCount::PaidAddon {
                    slot,
                    base: 1,
                } = group.count
            {
                let has_cost = ability.costs.as_ref().is_some_and(|cost| {
                    cost.x_units > 0 && cost.addons.iter().any(|addon| addon.slot == slot)
                });
                if !has_cost
                    || !operation_target_is_supported(
                        operation,
                        &group.requirement,
                        catalog.schema_version(),
                        is_spell,
                    )
                {
                    return Err(invalid_artifact(format!(
                        "ability {} has an invalid multikicker AddCountersToTargets contract",
                        ability.id
                    )));
                }
                return Ok(());
            }
            let max_slots = group
                .count
                .fixed_maximum()
                .map(usize::from)
                .ok_or_else(|| {
                    invalid_artifact(format!(
                        "ability {} target group for {operation:?} requires a fixed maximum count",
                        ability.id
                    ))
                })?;
            for &slot in slots {
                let slot = usize::from(slot);
                if slot >= max_slots {
                    return Err(invalid_artifact(format!(
                        "ability {} refers to missing target slot {slot}",
                        ability.id
                    )));
                }
                if !operation_target_is_supported(
                    operation,
                    &group.requirement,
                    catalog.schema_version(),
                    is_spell,
                ) {
                    return Err(invalid_artifact(format!(
                        "ability {} has an incompatible target for {operation:?}",
                        ability.id
                    )));
                }
            }
            return Ok(());
        }
        for &slot in slots {
            let slot = usize::from(slot);
            let requirement = targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            if !operation_target_is_supported(
                operation,
                requirement,
                catalog.schema_version(),
                is_spell,
            ) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible target for {operation:?}",
                    ability.id
                )));
            }
        }
        return Ok(());
    }
    if matches!(operation, Operation::ReanimateGraveyardTargetsWithSelfDamage) {
        if targets.is_empty() && target_groups.len() == 1 {
            let group = &target_groups[0];
            if !operation_target_is_supported(
                operation,
                &group.requirement,
                catalog.schema_version(),
                is_spell,
            ) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible target group for {operation:?}",
                    ability.id
                )));
            }
            return Ok(());
        }
        if !targets.is_empty() && target_groups.is_empty() {
            for requirement in targets {
                if !operation_target_is_supported(
                    operation,
                    requirement,
                    catalog.schema_version(),
                    is_spell,
                ) {
                    return Err(invalid_artifact(format!(
                        "ability {} has an incompatible target for {operation:?}",
                        ability.id
                    )));
                }
            }
            return Ok(());
        }
        return Err(invalid_artifact(format!(
            "ability {} ReanimateGraveyardTargetsWithSelfDamage requires a single graveyard target group or graveyard targets",
            ability.id
        )));
    }
    if let Some(slot) = operation.target_controller_slot() {
        let choose_option_bound = catalog.schema_version() >= 6
            && (matches!(
                operation,
                Operation::ChooseOption { target: Some(bound), .. }
                    if usize::from(*bound) == slot
            ) || enclosing_choose_target == Some(slot));
        let has_preceding_departure = previous.is_some_and(|previous| {
            (matches!(
                previous,
                Operation::Destroy { .. }
                    | Operation::DestructionBatch { .. }
                    | Operation::Exile { .. }
            ) || (catalog.schema_version() >= 6
                && matches!(
                    previous,
                    Operation::CounterStackTarget { .. }
                        | Operation::CounterStackFollowup { .. }
                        | Operation::Damage { .. }
                        | Operation::ReturnToHand { .. }
                )))
                && previous.target_slot() == Some(slot)
        });
        if !choose_option_bound && !has_preceding_departure {
            return Err(invalid_artifact(
                "target-controller token lacks preceding destruction or exile of the same target",
            ));
        }
    }
    if let Operation::GiveControl {
        target, recipient, ..
    } = operation
    {
        if let ControlTarget::Target { slot } = target {
            let slot = usize::from(*slot);
            let requirement = targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            if !is_permanent_target_requirement(requirement, catalog.schema_version()) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible permanent target for {operation:?}",
                    ability.id
                )));
            }
        }
        if let RecipientRef::AnnouncedTarget { slot } = recipient {
            let slot = usize::from(*slot);
            let requirement = targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            if !matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible player target for {operation:?}",
                    ability.id
                )));
            }
        }
        if let (
            ControlTarget::Target { slot: t_slot },
            RecipientRef::AnnouncedTarget { slot: r_slot },
        ) = (target, recipient)
            && t_slot == r_slot
        {
            return Err(invalid_artifact(format!(
                "ability {} give_control target and recipient must be distinct slots",
                ability.id
            )));
        }
        return Ok(());
    }
    if let Operation::ExchangePermanentControl { left, right } = operation {
        if left == right {
            return Err(invalid_artifact(format!(
                "ability {} exchange_permanent_control requires distinct endpoints",
                ability.id
            )));
        }
        if (matches!(left, ExchangePermanentRef::EntryObject)
            || matches!(right, ExchangePermanentRef::EntryObject))
            && !matches!(ability.kind, AbilityKind::Triggered { .. })
        {
            return Err(invalid_artifact(format!(
                "ability {} exchange_permanent_control entry_object requires a triggered ability",
                ability.id
            )));
        }
        for endpoint in [*left, *right] {
            if let ExchangePermanentRef::Target { slot } = endpoint {
                let slot = usize::from(slot);
                let requirement = if !targets.is_empty() {
                    targets.get(slot)
                } else {
                    let mut cursor = 0usize;
                    let mut found = None;
                    for group in target_groups {
                        let count = group.count.fixed_maximum().map(usize::from).ok_or_else(|| {
                            invalid_artifact(format!(
                                "ability {} target group for {operation:?} requires a fixed maximum count",
                                ability.id
                            ))
                        })?;
                        let next = cursor.checked_add(count).ok_or_else(|| {
                            invalid_artifact(format!(
                                "ability {} target group count overflowed for {operation:?}",
                                ability.id
                            ))
                        })?;
                        if slot < next {
                            found = Some(&group.requirement);
                            break;
                        }
                        cursor = next;
                    }
                    found
                }
                .ok_or_else(|| {
                    invalid_artifact(format!(
                        "ability {} refers to missing target slot {slot}",
                        ability.id
                    ))
                })?;
                if !is_permanent_target_requirement(requirement, catalog.schema_version()) {
                    return Err(invalid_artifact(format!(
                        "ability {} has an incompatible permanent target for {operation:?}",
                        ability.id
                    )));
                }
            }
        }
        return Ok(());
    }
    if let Operation::OfferOptionalPayment {
        then_body,
        else_body,
        ..
    } = operation
    {
        for body in [then_body.as_slice(), else_body.as_slice()] {
            for (index, child) in body.iter().enumerate() {
                let child_prev = index.checked_sub(1).and_then(|i| body.get(i));
                validate_target_reference(
                    catalog,
                    ability,
                    targets,
                    target_groups,
                    child,
                    child_prev,
                    enclosing_choose_target,
                )?;
            }
        }
    }
    if let Operation::Library {
        instruction:
            crate::game::artifacts::library::LibraryInstruction::MillAndFollowup {
                followup:
                    crate::game::artifacts::library::MillFollowup::ReflexiveWhenMilled { trigger },
                ..
            }
            | crate::game::artifacts::library::LibraryInstruction::MillAmountAndFollowup {
                followup:
                    crate::game::artifacts::library::MillFollowup::ReflexiveWhenMilled { trigger },
                ..
            },
    } = operation
    {
        validate_target_reference(
            catalog,
            ability,
            targets,
            target_groups,
            trigger,
            None,
            None,
        )?;
    }
    if let Operation::ReflexiveTrigger {
        targets: rt_targets,
        target_groups: rt_target_groups,
        body,
        ..
    } = operation
    {
        let (eff_targets, eff_groups) = if !rt_targets.is_empty() || !rt_target_groups.is_empty() {
            (rt_targets.as_slice(), rt_target_groups.as_slice())
        } else {
            (targets, target_groups)
        };
        for (index, child) in body.iter().enumerate() {
            let child_prev = index.checked_sub(1).and_then(|i| body.get(i));
            validate_target_reference(
                catalog,
                ability,
                eff_targets,
                eff_groups,
                child,
                child_prev,
                None,
            )?;
        }
    }
    if let Operation::ModifyTargetDynamic {
        target,
        up_to: Some(limit),
        ..
    } = operation
    {
        if *limit != 1 || !targets.is_empty() || target_groups.len() != 1 {
            return Err(invalid_artifact(format!(
                "ability {} optional ModifyTargetDynamic requires empty flat targets and one UpTo(1) target group",
                ability.id
            )));
        }
        let group = &target_groups[0];
        if group.count != crate::game::artifacts::action_targets::TargetCount::UpTo(1) {
            return Err(invalid_artifact(format!(
                "ability {} optional ModifyTargetDynamic requires TargetCount::UpTo(1)",
                ability.id
            )));
        }
        let slot = usize::from(*target);
        if slot != 0 {
            return Err(invalid_artifact(format!(
                "ability {} refers to missing target slot {slot}",
                ability.id
            )));
        }
        if !operation_target_is_supported(
            operation,
            &group.requirement,
            catalog.schema_version(),
            is_spell,
        ) {
            return Err(invalid_artifact(format!(
                "ability {} has an incompatible target for {operation:?}",
                ability.id
            )));
        }
        return Ok(());
    }
    if let Some(slot) = operation.target_slot() {
        let requirement = if !targets.is_empty() {
            targets.get(slot)
        } else {
            fixed_target_group_requirement(target_groups, slot)
        }
        .ok_or_else(|| {
            invalid_artifact(format!(
                "ability {} refers to missing target slot {slot}",
                ability.id
            ))
        })?;
        let graveyard_exile = matches!(operation, Operation::Exile { .. })
            && matches!(requirement, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]);
        let widened_exile = matches!(operation, Operation::Exile { .. })
            && matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Battlefield] && !battlefield_creature(predicate));
        let unqualified_mentor = matches!(requirement, TargetRequirement::MentorAttackingCreature)
            && (catalog.schema_version() < 5
                || !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ));
        let graveyard_exile_allowed = matches!(ability.kind, AbilityKind::Spell)
            || (catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                                | TriggerEvent::SelfAttacked
                        }
                    )
                    || is_self_tap(&ability.kind)
                    || is_self_death(&ability.kind)
                    || is_self_left_battlefield(&ability.kind)));
        if !operation_target_is_supported(
            operation,
            requirement,
            catalog.schema_version(),
            is_spell,
        )
            || unqualified_mentor
            || (graveyard_exile && (!current || !graveyard_exile_allowed))
            || (widened_exile && catalog.schema_version() < 5)
            || (!current
                && matches!(operation, Operation::ReturnToHand { .. })
                && matches!(requirement, TargetRequirement::Object { predicate } if !battlefield_creature(predicate)))
        {
            return Err(invalid_artifact(format!(
                "ability {} has an incompatible target for {operation:?}",
                ability.id
            )));
        }
    }
    Ok(())
}

fn fixed_target_group_requirement(
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    slot: usize,
) -> Option<&TargetRequirement> {
    let mut cursor = 0usize;
    for group in target_groups {
        let crate::game::artifacts::action_targets::TargetCount::Fixed(count) = group.count
        else {
            return None;
        };
        let next = cursor.checked_add(usize::from(count))?;
        if slot < next {
            return Some(&group.requirement);
        }
        cursor = next;
    }
    None
}

pub(super) fn validate_damage(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    previous: Option<&Operation>,
    enclosing_choose_target: Option<usize>,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    match operation {
        Operation::Damage { .. } | Operation::DamageAmount { .. }
            if !has_targeted_damage_frame(catalog, ability) =>
        {
            return Err(Error::unsupported(
                "damage.nonspell_source",
                ability.id.as_str(),
                "targeted damage requires a spell, a sealed self-entry trigger, or a sealed V3 activation",
            ));
        }
        Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        } if if catalog.schema_version() >= 6 {
            *amount == 0 || !is_resolving_kind(&ability.kind)
        } else {
            !current
                || *amount == 0
                || !targets.is_empty()
                || !tapped_controller_source(&ability.kind)
        } =>
        {
            return Err(invalid_artifact(if catalog.schema_version() >= 6 {
                "controller damage requires a positive amount on a resolving ability"
            } else {
                "controller damage requires its exact committed self-tap subscription"
            }));
        }
        Operation::DamageTo {
            amount,
            recipient: RecipientRef::OccurrenceController,
        } => {
            let valid_tap = matches!(&ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                    if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && matches!(sub.timing, events::Timing::Tap { becomes_tapped: true, .. })
            );
            if catalog.schema_version() < 6 || *amount == 0 || !targets.is_empty()
                || !ability.target_groups.is_empty() || !valid_tap
            {
                return Err(invalid_artifact(
                    "occurrence controller damage requires one untargeted tap occurrence",
                ));
            }
        }
        Operation::DamageTo { recipient, .. }
            if !matches!(
                recipient,
                RecipientRef::DeclaredAttack | RecipientRef::Controller
            ) && !(catalog.schema_version() >= 6
                && matches!(recipient, RecipientRef::ContextPlayer)
                && matches!(ability.kind, AbilityKind::Triggered { .. }))
                && !(catalog.schema_version() >= 6
                && matches!(
                    recipient,
                    RecipientRef::TargetController { slot }
                        if enclosing_choose_target == Some(usize::from(*slot))
                            || matches!(
                                previous,
                                Some(
                                    Operation::Damage { .. }
                                        | Operation::DamageAmount { .. }
                                        | Operation::DestructionBatch { .. }
                                        | Operation::Destroy { .. }
                                        | Operation::Exile { .. }
                                        | Operation::ModifyTarget { .. }
                                        | Operation::TapTarget { .. }
                                        | Operation::AddCounters { .. }
                                        | Operation::AddCountersAmount { .. }
                                )
                            ) && previous.and_then(Operation::target_slot)
                                == Some(usize::from(*slot))
                )) =>
        {
            return Err(invalid_artifact(
                "retained damage recipient is not its declared attack",
            ));
        }
        Operation::DamageTo {
            recipient: RecipientRef::ContextPlayer,
            ..
        } if catalog.schema_version() >= 6
            && !matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            return Err(invalid_artifact(format!(
                "ability {} lacks a trigger context player binding",
                ability.id
            )));
        }
        Operation::DamageToAmount { recipient, .. }
            if catalog.schema_version() < 6
                || !targets.is_empty()
                || !matches!(recipient, RecipientRef::ContextPlayer)
                || !matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            return Err(invalid_artifact(format!(
                "ability {} lacks a V6 trigger context player binding for dynamic damage",
                ability.id
            )));
        }
        Operation::DamageTo {
            recipient: RecipientRef::DeclaredAttack,
            ..
        } if !is_attack_occurrence_binding(catalog.schema_version(), &ability.kind) => {
            return Err(invalid_artifact(format!(
                "ability {} lacks an attack occurrence binding",
                ability.id
            )));
        }
        Operation::DamageBatch { batch }
            if !batch.has_closed_groups()
                || !(is_spell_or_triggered(&ability.kind)
                    || (catalog.schema_version() >= 6 && stack_activation(&ability.kind))) =>
        {
            return Err(invalid_artifact(
                "scoped damage lacks a proved source or disjoint group",
            ));
        }
        _ => {}
    }
    Ok(())
}

pub(super) fn has_targeted_damage_frame(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    let kind = &ability.kind;
    if catalog.schema_version() >= 6
        && matches!(
            kind,
            AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack
        )
    {
        return true;
    }
    if catalog.schema_version() >= 6
        && matches!(
            kind,
            AbilityKind::Triggered { event }
                if !matches!(event, TriggerEvent::DelayedBoundary { .. })
        )
    {
        return true;
    }
    if catalog.schema_version() >= 5 && (has_selected_sacrifice(ability) || is_self_death(kind)) {
        return true;
    }
    matches!(kind, AbilityKind::Spell)
        // A paid cleave body resolves on the spell stack frame. The cast
        // receipt and the selected program must still agree at resolution.
        || catalog.schema_version() >= 6
            && matches!(kind, AbilityKind::CleavedSpell { .. })
            && matches!(ability.targets.as_slice(), [TargetRequirement::Creature])
            && ability.target_groups.is_empty()
            && matches!(ability.instructions.as_slice(), [
                Operation::Damage { target: 0, amount: 1.. },
                Operation::GainLife { amount: 1.. },
            ])
        || catalog.schema_version() >= 3
            && matches!(kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Priority
                    && activation.cost.reserves_source() && !activation.cost.costs_mana())
        || catalog.schema_version() >= 2
            && matches!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield
                }
            )
}
