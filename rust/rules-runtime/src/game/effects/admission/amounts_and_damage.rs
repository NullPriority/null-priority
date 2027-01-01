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

fn exact_paid_tap_shield_x(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement], op: &Operation,
) -> bool {
    use crate::game::artifacts::instruction::{DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject};
    catalog.schema_version() >= 6 && targets == [TargetRequirement::AnyTarget]
        && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 2)
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack && activation.cost.tap_source)
        && ability.instructions.as_slice() == std::slice::from_ref(op)
        && matches!(op, Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Target { slot: 0 },
            mode: DamagePreventionMode::Amount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
            damage_kind: DamagePreventionKind::Any,
            application_group: None, scope: None, aftermath: None,
        })
}

fn contains_fraction_of_subject(expr: &AmountExpr) -> bool {
    match expr {
        AmountExpr::FractionOfSubject { .. } => true,
        AmountExpr::Adjusted { expr: inner, .. } => contains_fraction_of_subject(inner),
        AmountExpr::Fixed(_)
        | AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. }
        | AmountExpr::Captured(_)
        | AmountExpr::ContextPlayerQuery { .. }
        | AmountExpr::TargetPlayerBattlefieldCount { .. }
        | AmountExpr::OpponentLifeLoss(_) => false,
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

fn has_tap_only_activated_price(ability: &AbilityDefinition, timing: ActivationTiming) -> bool {
    use crate::game::artifacts::ActivationAccess;

    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == ActivationAccess::BattlefieldController
            && activation.timing == timing && activation.result == ActivationResult::Stack
            && activation.cost.tap_source && !activation.cost.untap_source
            && !activation.cost.sacrifice_source && !activation.cost.exile_source
            && !activation.cost.discard_source && !activation.cost.costs_mana()
            && !activation.cost.has_non_mana_payment()
            && activation.requirements.is_empty() && activation.spend_restriction.is_none())
}

fn exact_untargeted_paid_x(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement], operation: &Operation,
) -> bool {
    use crate::game::artifacts::{ActivationAccess, CardType, Keyword, ObjectPredicate};
    let flying = RecipientRef::Battlefield { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Flying], ..Default::default()
    }};
    catalog.schema_version() == 6 && targets.is_empty() && ability.target_groups.is_empty()
        && !ability.has_mode_shape() && ability.instructions.as_slice() == std::slice::from_ref(operation)
        && ability.costs.as_ref() == Some(&crate::game::artifacts::CostSpec { x_units: 1, ..Default::default() })
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack)
        && match operation {
            Operation::GainLifeAmount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: RecipientRef::Controller } => true,
            Operation::DamageBatch { batch } =>
                batch.amount == AmountExpr::Captured(BoundAmountRef::AnnouncedX) && batch.recipients == [flying],
            _ => false,
        }
}

/// The untargeted Channel cohort reads X from a single ordinary mana variable
/// and discards the same source that supplies the damage occurrence.
pub(crate) fn is_hand_channel_damage_x(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::{ActivationAccess, CardType, CostSpec, Keyword, ObjectPredicate};

    if !matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == ActivationAccess::HandOwner
            && activation.timing == ActivationTiming::Priority
            && activation.result == ActivationResult::Stack
            && activation.cost.discard_source && !activation.cost.tap_source
            && !activation.cost.untap_source && !activation.cost.sacrifice_source
            && !activation.cost.exile_source && activation.cost.costs_mana()
            && !activation.cost.has_non_mana_payment()
            && activation.requirements.is_empty() && activation.spend_restriction.is_none())
        || ability.costs.as_ref() != Some(&CostSpec { x_units: 1, ..Default::default() })
        || !ability.targets.is_empty() || !ability.target_groups.is_empty() || ability.has_mode_shape()
    {
        return false;
    }
    let [Operation::DamageBatch { batch }] = ability.instructions.as_slice() else {
        return false;
    };
    if batch.amount != AmountExpr::Captured(BoundAmountRef::AnnouncedX) {
        return false;
    }
    let [RecipientRef::Battlefield { predicate }] = batch.recipients.as_slice() else {
        return false;
    };
    let creatures = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..Default::default()
    };
    *predicate == (ObjectPredicate { keywords_all: vec![Keyword::Flying], ..creatures.clone() })
        || *predicate == (ObjectPredicate { keywords_none: vec![Keyword::Flying], ..creatures })
}

fn exact_self_cast_half_x(catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement]) -> bool {
    use crate::game::artifacts::quantity::{AmountArithmetic, RoundingMode};
    let expected = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::Captured(BoundAmountRef::CommittedCastXValue)),
        arithmetic: AmountArithmetic { divisor: Some(2), rounding: Some(RoundingMode::Down), ..Default::default() },
    };
    catalog.schema_version() == 6 && targets.is_empty() && ability.target_groups.is_empty()
        && !ability.has_mode_shape() && ability.costs.is_none()
        && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast })
        && catalog.card_for_ability(&ability.id).and_then(|card| card.spell_ability())
            .and_then(|spell| spell.costs.as_ref()).is_some_and(|price| price.x_units == 1)
        && matches!(ability.instructions.as_slice(),
            [Operation::GainLifeAmount { amount: gain, recipient: RecipientRef::Controller },
                Operation::DrawAmount { amount: draw }] if *gain == expected && *draw == expected)
}

pub(in crate::game::effects) fn is_fixed_discard_x_activation(
    ability: &AbilityDefinition, count: u16, color: crate::game::artifacts::ManaColor,
) -> bool {
    use crate::game::artifacts::{ActivationAccess, CostSpec, ObjectPredicate};
    use crate::game::artifacts::cost::ObjectCost;
    use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    let AbilityKind::Activated { activation } = &ability.kind else { return false; };
    let mut colored = [0; 6];
    colored[color.index()] = 1;
    let price = &activation.cost;
    let Some(cost) = &ability.costs else { return false; };
    activation.result == ActivationResult::Stack && activation.access == ActivationAccess::BattlefieldController
        && activation.timing == ActivationTiming::Priority && activation.requirements.is_empty()
        && activation.spend_restriction.is_none()
        && price.tap_source && !price.untap_source && !price.sacrifice_source && !price.exile_source
        && !price.discard_source && price.mana.generic == 0 && price.mana.colored == colored
        && price.energy_payment == 0 && price.life_payment == 0 && price.station.is_none()
        && price.crew_power.is_none() && price.loyalty_delta.is_none() && price.selected_cost.is_none()
        && !ability.has_mode_shape() && ability.target_groups.is_empty()
        && matches!(cost.objects.as_slice(), [ObjectCost::Selected { term }]
            if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
                && term.source_relation == SourceRelation::Eligible && term.count == count
                && term.predicate.as_ref().is_none_or(|predicate| predicate == &ObjectPredicate {
                    zones: vec![Zone::Hand], ..Default::default()
                }))
        && cost == &CostSpec {x_units: 1, objects: cost.objects.clone(), ..Default::default()}
}

pub(super) fn validate_amounts(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
) -> Result<(), Error> {
        if matches!(operation, Operation::AddCountersAmount {
            target:0, kind:crate::game::artifacts::CounterKind::PlusOnePlusOne,
            amount:AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        }) && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == crate::game::artifacts::ActivationAccess::HandOwner
                && activation.result == ActivationResult::Stack && activation.cost.discard_source)
        {
            if catalog.schema_version() < 6 || !ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || !(matches!(targets,[TargetRequirement::Creature])
                    || matches!(targets,[TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
            {
                return Err(invalid_artifact("variable reinforce requires a paid X and one creature"));
            }
            operation.validate()?;
            return Ok(());
        }
    if operation.is_gate_count_land_animation() {
        use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        let controlled_land = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Land], ..Default::default()
        }};
        if catalog.schema_version() != 6 || targets != std::slice::from_ref(&controlled_land)
            || !has_tap_only_activated_price(ability, ActivationTiming::Sorcery)
            || ability.costs.is_some() || !ability.target_groups.is_empty() || ability.has_mode_shape()
            || ability.instructions.as_slice() != std::slice::from_ref(operation)
        {
            return Err(invalid_artifact("Gate animation requires one controlled land and a tap-only sorcery activation"));
        }
    }
    let activated_token_counters = catalog.schema_version() == 6
        && has_tap_only_activated_price(ability, ActivationTiming::Priority)
        && ability.costs.as_ref() == Some(&crate::game::artifacts::CostSpec {
            x_units: 1, ..Default::default()
        })
        && targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(), [only] if only == operation)
        && matches!(operation, Operation::CreateTokenThenCounters {
            token, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        } if token.validate_for_pack(6));
    for amount in operation.amount_operands() {
        amount.validate()?;
        if catalog.schema_version() < 6 && amount.requires_v6() {
            return Err(invalid_artifact(
                "effect amount operand requires artifact schema 6",
            ));
        }
        let mut base = amount;
        while let AmountExpr::Adjusted { expr, .. } = base {
            base = expr;
        }
        if matches!(base, AmountExpr::Captured(BoundAmountRef::AnnouncedOpponentsCreatureCount)) {
            use crate::game::artifacts::action_targets::TargetCount;
            if !matches!(ability.kind, AbilityKind::Spell) || !targets.is_empty() || ability.has_mode_shape()
                || !ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some())
                || !matches!(ability.instructions.as_slice(), [sole] if sole == operation)
                || !matches!(operation, Operation::CreateTokenAmount {
                    amount: value, recipient: None, tapped: false, attacking: false, cleanup: None, ..
                } if value == base)
                || !matches!(ability.target_groups.as_slice(), [group] if group.id.0 == 0
                    && group.count == (TargetCount::AnyNumber { minimum: 0 })
                    && group.requirement == TargetRequirement::OpponentPlayer
                    && group.division.is_none() && group.division_spec.is_none())
            {
                return Err(invalid_artifact("opponent creature count requires a sole counted token creation and priced player group"));
            }
        }
        if matches!(base, AmountExpr::Captured(BoundAmountRef::ContextCasterSpellsCastThisTurn)) {
            use crate::game::artifacts::recipient::CompanionGain;
            let cast_trigger = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SpellCast { .. })
                    || matches!(event.subscriptions(), [sub]
                        if matches!(sub.timing, events::Timing::SpellCast { .. })));
            if !cast_trigger || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [sole] if sole == operation)
                || !matches!(operation, Operation::LifeBatch { batch }
                    if batch.losers == RecipientRef::ContextPlayer && batch.gain == CompanionGain::None
                        && &batch.amount == base)
            {
                return Err(invalid_artifact("caster turn count requires a sole life loss to the spell event player"));
            }
        }
        if let AmountExpr::TargetPlayerBattlefieldCount { slot, predicate } = base {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            let modal_token = catalog.schema_version() == 6
                && matches!(ability.kind, AbilityKind::Spell)
                && matches!(targets, [TargetRequirement::Player]) && *slot == 0
                && ability.costs.as_ref().and_then(|cost| cost.cast_mode_limit)
                    .is_some_and(|limit| limit.condition == crate::game::artifacts::cost::CastModeLimitCondition::ControlsCommander)
                && *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], ..Default::default() })
                && matches!(operation, Operation::CreateTokenAmount {
                    recipient: None, tapped: false, attacking: false, cleanup: None, token, amount,
                } if amount == base && catalog.token(token).is_some_and(|definition|
                    definition.card_types == [CardType::Creature]))
                && ability.modes.iter().any(|mode| mode.targets == targets
                    && mode.target_groups.is_empty() && mode.instructions.as_slice() == [operation.clone()]);
            if modal_token {
                continue;
            }
            let supported_use = match operation {
                Operation::DrawAmount { .. } => true,
                Operation::GainLifeAmount { recipient: RecipientRef::Controller, .. } => true,
                Operation::LifeBatch { batch } => matches!(batch.gain, crate::game::artifacts::recipient::CompanionGain::None)
                    && (batch.losers == RecipientRef::Controller
                        || batch.losers == (RecipientRef::AnnouncedTarget { slot: *slot })),
                Operation::DamageAmount { target, .. } => target == slot,
                _ => false,
            };
            if !supported_use || !is_resolving_kind(&ability.kind)
                || !matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
                || !ability.target_groups.is_empty() || !ability.modes.is_empty() || *slot != 0
            {
                return Err(invalid_artifact("target battlefield count needs its sole declared player and an admitted effect"));
            }
        }
        if let AmountExpr::OpponentLifeLoss(_) = base {
            use crate::game::artifacts::recipient::CompanionGain;
            if !is_resolving_kind(&ability.kind)
                || !targets.is_empty() || !ability.target_groups.is_empty() || !ability.modes.is_empty()
                || !matches!(operation, Operation::LifeBatch { batch }
                    if batch.losers == RecipientRef::Opponents && batch.gain == CompanionGain::None
                        && matches!(&batch.amount, AmountExpr::OpponentLifeLoss(_)))
            {
                return Err(invalid_artifact("opponent life query needs an untargeted loss-only batch"));
            }
        }
        if matches!(operation, Operation::PlacePlayerCountersAmount { counter, .. } if counter.as_str() == "rad")
            && matches!(base, AmountExpr::SourceStat {
                characteristic: crate::game::artifacts::quantity::EffectiveStat::Power,
                read: crate::game::artifacts::quantity::ObjectRead::CurrentOrDeparture,
            })
            && (!is_self_death(&ability.kind) || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [only] if only == operation)
                || !matches!(operation, Operation::PlacePlayerCountersAmount {
                    recipient: RecipientRef::Opponents, amount: value, ..
                } if value == base))
        {
            return Err(invalid_artifact("source-death power rad needs an untargeted self-death trigger"));
        }
        let activated_stat = matches!(operation,
            Operation::ModifyTargetDynamic { target: 0, up_to: None, condition: None, .. }
            | Operation::ModifySourceDynamic { .. })
            && matches!(ability.kind, AbilityKind::Activated { .. });
        if activated_stat && matches!(base, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
            use crate::game::artifacts::activation::ActivationAccess;
            use crate::game::artifacts::quantity::AmountArithmetic;
            let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
            let zero = AmountExpr::Fixed(0);
            let minus_x = AmountExpr::Adjusted {
                expr: Box::new(x.clone()),
                arithmetic: AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() },
            };
            let supported_pair = match operation {
                Operation::ModifyTargetDynamic { power, toughness, keywords, .. } =>
                    keywords.is_empty()
                        && ((power == &minus_x && toughness == &x)
                            || (power == &x && toughness == &zero)
                            || (power == &zero && toughness == &minus_x)),
                Operation::ModifySourceDynamic { power, toughness, keywords } =>
                    keywords.is_empty() && power == &x && toughness == &zero,
                _ => false,
            };
            if catalog.schema_version() < 6 || !supported_pair
                || !matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
                || !ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                || !(matches!(targets, [TargetRequirement::Creature])
                    || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
            {
                return Err(invalid_artifact("activated stat modifier requires a paid X and one creature target"));
            }
            // The exact activation price supplies this operand. Other operands
            // are still validated independently on their own iteration.
            continue;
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
        if matches!(operation, Operation::Amass { .. })
            && matches!(base, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            && !matches!(ability.kind, AbilityKind::Spell)
        {
            if catalog.schema_version() < 6 || base != amount
                || !matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
                || !ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
                || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("amass requires its own paid X activation"));
            }
            continue;
        }
        if matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            && !activated_token_counters
            && !(catalog.schema_version() == 6
                && matches!(operation,Operation::DiscardRandomAmount { .. })
                && is_fixed_discard_x_activation(ability,2,crate::game::artifacts::ManaColor::Black))
            && !exact_untargeted_paid_x(catalog, ability, targets, operation)
            && !exact_paid_tap_shield_x(catalog, ability, targets, operation)
            && !(catalog.schema_version() == 6 && targets.is_empty()
                && ability.instructions.as_slice() == std::slice::from_ref(operation)
                && is_hand_channel_damage_x(ability))
            && !(catalog.schema_version() >= 6 && stack_activation(&ability.kind)
                && ability.costs.as_ref().is_some_and(|cost| cost.loyalty_x)
                && matches!(operation, Operation::DamageBatch { .. }))
            && !(catalog.schema_version() >= 6
                && stack_activation(&ability.kind)
                && ability.costs.as_ref().is_some_and(|costs| matches!(costs.x_units, 1 | 2))
                && matches!(operation,
                    Operation::CreateTokenAmount { recipient: None, tapped: false, attacking: false, cleanup: None, .. }
                    | Operation::AddSourceCountersAmount { .. }
                    | Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) }
                    | Operation::SetControlledCreatureBaseToX { all_creature_types: true, .. })
                || catalog.schema_version() >= 6
                    && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                            && activation.result == ActivationResult::Stack)
                    && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                    && ability.targets.len() == 1 && ability.target_groups.is_empty()
                    && ability.modes.is_empty()
                    && matches!(ability.instructions.as_slice(), [Operation::DamageAmount {
                        target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX)
                    }])
                || catalog.schema_version() >= 6
                    && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.cost.tap_source && activation.cost.sacrifice_source
                            && activation.result == ActivationResult::Stack)
                    && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                    && matches!(operation, Operation::CreateTokenDynamicPT {
                        amount: AmountExpr::Fixed(1), recipient: None, tapped: false, attacking: false, cleanup: None,
                        power_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
                        toughness_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)), ..
                    }))
            && (catalog.schema_version() < 4
                || !matches!(ability.kind, AbilityKind::Spell)
                || !ability
                    .costs
                    .as_ref()
                    .is_some_and(|costs| costs.x_units > 0 || costs.has_announced_x_life() || costs.announced_x_objects))
        {
            return Err(invalid_artifact(
                "X operand lacks its exact declared spell price",
            ));
        }
        let mut original = amount;
        while let AmountExpr::Adjusted { expr, .. } = original {
            original = expr;
        }
        if matches!(original, AmountExpr::Captured(BoundAmountRef::CastSnowManaCount))
            && (amount != original || catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                || !targets.is_empty() || !ability.target_groups.is_empty()
                || !matches!(operation, Operation::GainLifeAmount { recipient: RecipientRef::Controller, .. }
                    | Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::ScryAmount { .. } }))
        {
            return Err(invalid_artifact("cast snow quantity requires a resolving spell's committed payment"));
        }
        if matches!(original, AmountExpr::Captured(BoundAmountRef::SourceEntryX | BoundAmountRef::PaidAddonCount { .. })) {
            let entry_trigger = matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield });
            let cost = if entry_trigger {
                catalog.face_for_ability(&ability.id).and_then(|card| card.spell_ability())
                    .and_then(|spell| spell.costs.as_ref())
            } else if matches!(ability.kind, AbilityKind::Spell) {
                ability.costs.as_ref()
            } else {
                None
            };
            let valid = match original {
                AmountExpr::Captured(BoundAmountRef::SourceEntryX) => {
                    entry_trigger && cost.is_some_and(|spec| spec.x_units > 0)
                }
                AmountExpr::Captured(BoundAmountRef::PaidAddonCount { slot }) => {
                    cost.is_some_and(|spec| spec.addons.iter().any(|a| a.slot == *slot)
                        && (!entry_trigger || (spec.addons.len() == 1 && spec.replicate.is_none()
                            && spec.paid_entry_copy.is_none())))
                }
                _ => false,
            };
            if catalog.schema_version() < 6 || !valid {
                return Err(invalid_artifact("captured amount lacks the exact spell price"));
            }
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
                ) || (matches!(sub.timing, events::Timing::Discard {
                    player: crate::game::artifacts::trigger::PlayerRelation::Controller
                }) && sub.cardinality == events::Cardinality::OneOrMore)
            });
            if !ok {
                return Err(invalid_artifact(format!(
                    "ability {} trigger does not carry a committed scalar amount",
                    ability.id
                )));
            }
        }
        if matches!(base, AmountExpr::Captured(BoundAmountRef::CommittedCastXValue))
            && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast })
            && !exact_self_cast_half_x(catalog, ability, targets)
        {
            return Err(invalid_artifact("own cast X requires the exact rounded life and draw pair"));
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
                || (matches!(targets, [TargetRequirement::PlayerOtherThanCastActor])
                    && matches!(event, TriggerEvent::SpellCastObserved { spell_number: Some(1), .. }))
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
                        | events::Timing::SelfEnlisted { reflexive: true }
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
            if usize::from(*slot) >= targets.len()
                && !matches!(operation, Operation::ModifyTargetCharacteristics {
                    target: 0, until_controller_next_turn: true, ..
                } if *slot == 0 && targets.is_empty())
            {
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
            if !matches!(targets.get(usize::from(*slot)), Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)) {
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
        if matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue))
            && !matches!(ability.instructions.as_slice(),
                [Operation::CounterStackFollowup { follow_if_uncounterable: true,
                    target: 0, body, .. }] if body.as_slice() == std::slice::from_ref(operation))
            && !(catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
                && !ability.has_mode_shape() && ability.target_groups.is_empty()
                && matches!(operation, Operation::CounterUnlessPaidAmount { target: 0, result: None, .. })
                && ability.instructions.as_slice() == std::slice::from_ref(operation))
        {
            return Err(invalid_artifact("counter target mana value requires its exact price or resolved counter result"));
        }
        let mut revealed = amount;
        while let AmountExpr::Adjusted { expr, .. } = revealed {
            revealed = expr;
        }
        if let AmountExpr::Captured(BoundAmountRef::PaidRevealedCreature { slot, characteristic }) = revealed
            && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                || !matches!(characteristic, crate::game::artifacts::quantity::PaidObjectCharacteristic::Power
                    | crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue)
                || !matches!(ability.costs.as_ref().and_then(|cost| cost.object(*slot)),
                    Some(crate::game::artifacts::cost::ObjectCost::RevealCreature { .. })))
        {
            return Err(invalid_artifact("revealed amount requires the spell's declared creature reveal slot"));
        }
        if let (Operation::DamageAmount { target:0, .. },
            AmountExpr::Adjusted { expr, arithmetic }) = (operation, amount)
            && let AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }) = expr.as_ref()
            && arithmetic.offset != 0
        {
            use crate::game::artifacts::{ActivationAccess, CostSpec};
            use crate::game::artifacts::cost::ObjectCost;
            use crate::game::artifacts::quantity::AmountArithmetic;
            use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
            let boast = matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Priority
                    && activation.access == ActivationAccess::BattlefieldController
                    && activation.requirements.boast && !activation.cost.costs_mana()
                    && !activation.cost.tap_source && !activation.cost.untap_source
                    && !activation.cost.exile_source && !activation.cost.sacrifice_source
                    && !activation.cost.discard_source && !activation.cost.has_non_mana_payment());
            let correct_cost = ability.costs.as_ref().is_some_and(|cost|
                matches!(cost.objects.as_slice(), [ObjectCost::Selected { term }]
                    if term.operation == SelectedOperation::Sacrifice && term.access == PayerAccess::ControlledBattlefield
                        && term.source_relation == SourceRelation::Another && term.count == 1
                        && term.predicate.as_ref().is_some_and(|p| p == &crate::game::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_any: vec![crate::game::artifacts::CardType::Artifact, crate::game::artifacts::CardType::Creature],
                            ..Default::default()
                        }))
                && cost == &CostSpec {objects: cost.objects.clone(), ..Default::default()});
            if catalog.schema_version() != 6 || !boast || !correct_cost || slot.0 != 0
                || arithmetic != &(AmountArithmetic {offset:2, ..Default::default()})
                || targets != [TargetRequirement::AnyTarget] || !ability.target_groups.is_empty()
                || ability.has_mode_shape() || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("paid damage offset requires the exact single-object boast sacrifice"));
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
    if catalog.schema_version() == 6
        && (crate::game::artifacts::target_plan::admits_optional_exile_power_life(ability, targets, target_groups)
            || crate::game::artifacts::target_plan::admits_optional_destroy_player_mill(ability, targets, target_groups))
        && ability.instructions.contains(operation)
    {
        return Ok(());
    }
    if catalog.schema_version() >= 6
        && matches!(operation, Operation::Reanimate { target: 0, entry_counter: None })
        && super::ordered_leaves::exact_target_energy_reanimation(ability)
    {
        return Ok(());
    }
    if matches!(operation, Operation::CounterUnlessPaidAmount { target: 1, result: None, .. })
        && super::super::conditional_counter::is_post_counter_power_tax(ability, target_groups)
    {
        if catalog.schema_version() < 6 || !targets.is_empty() {
            return Err(invalid_artifact("counter power tax requires its exact grouped declaration"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::RemoveAllTargetCounters { target: 0, counter: None })
        && !target_groups.is_empty()
    {
        if catalog.schema_version() < 6 || !targets.is_empty() || ability.has_mode_shape()
            || !matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            || ability.instructions.as_slice() != std::slice::from_ref(operation)
            || target_groups != [crate::game::artifacts::action_targets::TargetGroup::optional_creature_counter_removal()]
        {
            return Err(invalid_artifact("optional counter removal requires its exact entry creature group"));
        }
        return Ok(());
    }
    if let Operation::OptionalControlled { optional } = operation
        && optional.is_optional_entry_creature_bounce()
        && targets.is_empty()
        && !target_groups.is_empty()
    {
        // The wrapper itself does not bind a required slot. Check the child's
        // bounded prefix, then let the behavior owner prove the entry shell.
        return validate_target_reference(
            catalog, ability, targets, target_groups, &optional.body[0], previous,
            enclosing_choose_target,
        );
    }
    if matches!(operation, Operation::ReanimateTargetToOwner { target: 0 })
        && catalog.schema_version() >= 6 && targets.is_empty()
        && matches!(target_groups, [group] if group.is_optional_nonland_graveyard_permanent())
    {
        return Ok(());
    }
    if let Operation::ReturnToHand { target } | Operation::Destroy { target } = operation
        && usize::from(*target) < 2
        && let Some(body) = crate::game::artifacts::action_targets::TargetGroup::battlefield_then_own_graveyard_return(target_groups)
            .or_else(|| crate::game::artifacts::action_targets::TargetGroup::creature_destroy_then_optional_return(target_groups))
    {
        if catalog.schema_version() < 6 || !is_spell || !targets.is_empty()
            || ability.has_mode_shape() || ability.instructions.as_slice() != body.as_slice()
            || operation != &body[usize::from(*target)]
        {
            return Err(invalid_artifact("ordered return needs the exact battlefield and own graveyard spell roles"));
        }
        return Ok(());
    }
    if catalog.schema_version() >= 6 && is_spell && targets.is_empty() && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(),
            [first, role @ Operation::CreateAttachedRoleToken { target: 1, .. }]
            if (operation == first || operation == role)
                && crate::game::artifacts::action_targets::TargetGroup::wicked_role_leading_effect(target_groups)
                    .as_ref() == Some(first))
    {
        return Ok(());
    }
    if catalog.schema_version() >= 6 && ability.has_optional_wicked_role_host()
        && ability.instructions.get(1) == Some(operation)
    {
        return Ok(());
    }
    if catalog.schema_version() >= 6 && is_spell && targets.is_empty() && !ability.has_mode_shape()
        && crate::game::artifacts::action_targets::TargetGroup::ordered_extra_turn_and_return_body(
            target_groups, &ability.instructions,
        )
        && ability.instructions[..2].contains(operation)
    {
        return Ok(());
    }
    if matches!(operation, Operation::AddCounters { target: 1, .. }) && target_groups.len() > 1
        && let Some(body) = crate::game::artifacts::action_targets::TargetGroup::opposing_return_body(target_groups)
        && operation == &body[1]
    {
        if catalog.schema_version() < 6 || !stack_activation(&ability.kind) || !targets.is_empty()
            || ability.has_mode_shape() || ability.instructions.as_slice() != body.as_slice()
        {
            return Err(invalid_artifact("opposing return counter requires the exact ordered activation"));
        }
        return Ok(());
    }
    if matches!(operation, Operation::ReturnToHandTargets { .. }) && target_groups.len() > 1 {
        use crate::game::artifacts::action_targets::TargetGroup;
        let body = TargetGroup::opposing_return_body(target_groups)
            .ok_or_else(|| invalid_artifact("missing same-owner return group or independent result"))?;
        if catalog.schema_version() < 6 || !stack_activation(&ability.kind) || !targets.is_empty()
            || ability.has_mode_shape() || ability.instructions.as_slice() != body.as_slice()
            || operation != &body[0]
        {
            return Err(invalid_artifact("opposing return needs its exact ordered activation"));
        }
        return Ok(());
    }
    if let Operation::ExileTargets { targets: slots } = operation
        && !target_groups.is_empty()
    {
        use crate::game::artifacts::action_targets::TargetGroup;
        use crate::game::artifacts::activation::ActivationAccess;
        let activated = matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack);
        let self_entry = matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield });
        let discard_source_exile = matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::HandOwner
                && activation.timing == crate::game::artifacts::ActivationTiming::Priority
                && activation.result == ActivationResult::Stack
                && activation.cost.discard_source
                && activation.cost.mana.generic == 0 && activation.cost.mana.colored == [0; 6]
                && !activation.cost.tap_source && !activation.cost.untap_source
                && !activation.cost.sacrifice_source && !activation.cost.exile_source
                && activation.cost.energy_payment == 0 && activation.cost.loyalty_delta.is_none()
                && activation.cost.crew_power.is_none() && activation.cost.selected_cost.is_none()
                && activation.cost.station.is_none()
                && activation.cost.life_payment == 0
                && activation.requirements.is_empty())
            && ability.costs.is_none() && !ability.has_mode_shape()
            && ability.instructions.as_slice() == std::slice::from_ref(operation)
            && target_groups == [TargetGroup::discard_source_graveyard_exile()];
        let contract = match slots.as_slice() {
            [0, 1] => discard_source_exile || ((activated || self_entry)
                && target_groups == [TargetGroup::same_owner_graveyard_cards(2)])
                || (activated && !ability.has_mode_shape()
                    && target_groups == [TargetGroup::opposing_graveyard_pair()]
                    && matches!(ability.instructions.as_slice(), [
                        first,
                        Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::Explore { target: None } },
                    ] if first == operation)),
            [0, 1, 2] => (is_spell || activated)
                && target_groups == [TargetGroup::same_owner_graveyard_cards(3)],
            [0, 1, 2, 3] => is_spell
                && target_groups == [TargetGroup::same_owner_graveyard_cards(4)],
            _ => false,
        };
        if catalog.schema_version() < 6 || !contract || !targets.is_empty()
        {
            return Err(invalid_artifact(
                "grouped exile requires the complete same-owner graveyard slot set",
            ));
        }
        return Ok(());
    }
    if let Operation::ReanimateTargets { targets: slots, tapped, entry_counter } = operation
        && !target_groups.is_empty()
    {
        use crate::game::artifacts::action_targets::TargetGroup;
        if catalog.schema_version() < 6 || !is_spell || !targets.is_empty()
            || *tapped || entry_counter.is_some() || slots.as_slice() != [0, 1, 2, 3]
            || target_groups != [TargetGroup::own_recent_graveyard_creatures()]
        {
            return Err(invalid_artifact("invalid grouped graveyard creature return"));
        }
        return Ok(());
    }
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
            if target_groups[0] == crate::game::artifacts::action_targets::TargetGroup::attack_history_creatures(true)
                && matches!(operation, Operation::AddCountersToTargets {
                    targets:slots, announced_target_count:true, ..
                } if slots.is_empty())
            {
                // The admission root checked the exact trigger, counter kind and count.
                return Ok(());
            }
            let group = &target_groups[0];
            if matches!(operation, Operation::AddCountersToTargets {
                kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                count: crate::game::artifacts::instruction::MultiTargetCounterAmount::Fixed(1),
                up_to: None, support_source_context: None, announced_target_count: true, ..
            }) && slots.is_empty()
                && group.count == (crate::game::artifacts::action_targets::TargetCount::AnyNumber { minimum: 0 })
            {
                use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
                let creature = group.requirement == TargetRequirement::Creature
                    || matches!(&group.requirement, TargetRequirement::Object { predicate }
                        if predicate == &crate::game::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_any: vec![crate::game::artifacts::CardType::Creature],
                            ..Default::default()
                        });
                if catalog.schema_version() < 6 || !is_spell || !creature || ability.has_mode_shape()
                    || !ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some())
                    || ability.instructions.as_slice() != std::slice::from_ref(operation)
                    || *group != TargetGroup::new(
                        TargetGroupId(0), group.requirement.clone(), TargetCount::AnyNumber { minimum: 0 },
                    )
                {
                    return Err(invalid_artifact("strive counter placement requires its exact priced creature group"));
                }
                return Ok(());
            }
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
    if let Operation::CreateToken { recipient: Some(RecipientRef::TargetOwner { slot }), .. } = operation {
        if catalog.schema_version() < 6 || *slot != 0
            || !matches!(previous, Some(Operation::Exile { target: 0 }))
            || !target_groups.is_empty() || targets.len() != 1
            || !(matches!(targets, [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Graveyard])
                || matches!(targets, [TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }]))
        {
            return Err(invalid_artifact("owner token creation requires a preceding graveyard exile of the same card"));
        }
        return Ok(());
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
                        | Operation::CounterUnlessPaidAmount { result: Some(_), .. }
                        | Operation::Damage { .. }
                        | Operation::ReturnToHand { .. }
                )))
                && previous.target_slot() == Some(slot)
        });
        let retarget_payment = catalog.schema_version() >= 6 && is_spell
            && operation.is_retarget_payment() && slot == 0
            && matches!(targets, [TargetRequirement::SingleTargetSpell]) && target_groups.is_empty();
        let damage_then_discard = catalog.schema_version() == 6 && is_spell && slot == 0
            && !ability.has_mode_shape() && target_groups.is_empty()
            && targets == [TargetRequirement::OpponentPlayerOrPlaneswalker]
            && ability.costs.as_ref() == Some(&crate::game::artifacts::CostSpec {
                x_units: 1, ..Default::default()
            })
            && matches!(operation, Operation::ChooseCardsApnap { selection }
                if selection.is_announced_x_damage_target_discard())
            && matches!(ability.instructions.as_slice(), [damage @ Operation::DamageAmount {
                target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }, discard] if previous == Some(damage) && discard == operation);
        if !choose_option_bound && !has_preceding_departure && !retarget_payment && !damage_then_discard {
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
    if let Operation::ModifyTargetCharacteristics { until_controller_next_turn: true, .. } = operation {
        use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        use crate::game::artifacts::{CardType, ObjectPredicate};
        let expected = TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact],
                types_none: vec![CardType::Creature], ..Default::default()
            },
        }, TargetCount::up_to(1));
        if catalog.schema_version() != 6 || !targets.is_empty()
            || target_groups != std::slice::from_ref(&expected)
            || !stack_activation(&ability.kind)
            || ability.instructions.as_slice() != std::slice::from_ref(operation)
        {
            return Err(invalid_artifact("controller-turn animation requires a single optional artifact"));
        }
        operation.validate()?;
        return Ok(());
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
        use crate::game::artifacts::action_targets::TargetCount;
        if !matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 }) {
            return Err(invalid_artifact(format!(
                "ability {} optional ModifyTargetDynamic requires zero or one announced target",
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
    if let Operation::ReanimateWithForm {
        target: 0, form: crate::game::artifacts::instruction::ReanimatedForm::FlyingSpiritCreature,
    } = operation
    {
        return if super::reanimated_forms::admits(catalog, ability, targets, &ability.instructions,
            target_groups, 0, crate::game::artifacts::instruction::ReanimatedForm::FlyingSpiritCreature)
        {
            Ok(())
        } else {
            Err(invalid_artifact("optional Spirit reanimation requires its one exact graveyard group"))
        };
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
                    || is_self_left_battlefield(&ability.kind)
                    || matches!(&ability.kind, AbilityKind::Triggered { event }
                        if matches!(event.subscriptions(), [subscription]
                            if subscription.source == events::SourceRoster::Graveyard
                                && subscription.timing == events::Timing::Cycled))));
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
        Operation::DamagePlayerAndCreatures { target, player_damage, creature_damage } => {
            if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                || ability.has_mode_shape() || !ability.target_groups.is_empty()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || targets != [TargetRequirement::Player] || *target != 0
                || *player_damage == 0 || *creature_damage == 0
            {
                return Err(invalid_artifact("split damage doses require one exact announced player"));
            }
        }
        Operation::TargetedDamageWithExcessTreasure { target, amount, token, announced_creature_only } => {
            let valid_operand = if *announced_creature_only {
                matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                    && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                    && (targets == [TargetRequirement::Creature] || matches!(targets,
                        [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
            } else {
                matches!(amount, AmountExpr::Fixed(5)) && targets == [TargetRequirement::AnyTarget]
            };
            if catalog.schema_version() < 6 || *target != 0 || !valid_operand
                || !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape()
                || !ability.target_groups.is_empty() || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || !catalog.token(token).is_some_and(|definition| definition.card_types == [crate::game::artifacts::CardType::Artifact]
                    && definition.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("treasure")))
            {
                return Err(invalid_artifact("excess treasure lacks its bound resolving damage spell"));
            }
        }
        Operation::TargetedDamageWithExcessLifeGain { amount, target } => {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate, TriggerEvent};
            if catalog.schema_version() < 6 || *target != 0 || !matches!(amount, AmountExpr::Fixed(1..))
                || !catalog.card_for_ability(&ability.id).is_some_and(|card| card.printed_room_faces().is_some())
                || !matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfRoomUnlocked { door: Some(_) }
                })
                || ability.has_mode_shape() || !ability.target_groups.is_empty() || ability.costs.is_some()
                || !matches!(targets, [TargetRequirement::Object { predicate }] if
                    (predicate.types_any == [CardType::Creature] && predicate.types_all.is_empty()
                        || predicate.types_all == [CardType::Creature] && predicate.types_any.is_empty())
                    && predicate == &ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                        types_any: predicate.types_any.clone(), types_all: predicate.types_all.clone(),
                        ..Default::default()
                    })
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("excess-damage life gain requires its own Room door and opposing creature target"));
            }
        }
        Operation::TargetedDamageWithLifeGain { amount, target } => {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            use crate::game::artifacts::cost::CostSlotId;
            use crate::game::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryReduction};
            let swamp = ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land], subtypes_all: vec!["swamp".into()], ..Default::default()
            };
            let valid = match (amount, targets) {
                (AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, [TargetRequirement::AnyTarget]) =>
                    quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
                        && quantity.predicate == swamp,
                (AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::Power,
                }), [TargetRequirement::PlayerOrPlaneswalker]) => true,
                _ => false,
            };
            if catalog.schema_version() < 6 || *target != 0 || !valid
                || !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape()
                || !ability.target_groups.is_empty()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("targeted dealt-damage life gain lacks its sealed spell target and amount"));
            }
        }
        Operation::Damage { .. } | Operation::UnpreventableDamage { .. } | Operation::DamageAmount { .. }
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
            let valid_occurrence = matches!(&ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                    if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && matches!(sub.timing,
                            events::Timing::Tap { becomes_tapped: true, .. }
                            | events::Timing::Zone { transition: events::ZoneTiming::Enter, .. }
                            | events::Timing::Block {
                                subject: events::BlockSubject::Any | events::BlockSubject::Controlled
                                    | events::BlockSubject::Source | events::BlockSubject::AttachedBlocker
                            })
            ) || matches!(&ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::EnteredBattlefield { .. } }
            );
            if catalog.schema_version() < 6 || *amount == 0 || !targets.is_empty()
                || !ability.target_groups.is_empty() || !valid_occurrence
            {
                return Err(invalid_artifact(
                    "occurrence controller damage requires one untargeted entry, block, or tap occurrence",
                ));
            }
        }
        Operation::DamageTo {
            amount: 1.., recipient: RecipientRef::TargetController { slot: 0 },
        } if catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
            && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
            && matches!(previous, Some(Operation::CounterStackFollowup {
                target: 0, body, follow_if_uncounterable: true, ..
            }) if body.as_slice() == std::slice::from_ref(operation)) => {}
        Operation::DamageTo { amount: 1.., recipient: RecipientRef::TargetController { slot: 0 } }
            if catalog.schema_version() >= 6
                && enclosing_choose_target == Some(0)
                && matches!(ability.kind, AbilityKind::Spell)
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                && matches!(ability.instructions.as_slice(), [choice]
                    if choice.is_spell_controller_damage_choice()) => {}
        Operation::DamageTo { recipient: RecipientRef::TargetController { slot }, .. }
            if matches!(targets.get(usize::from(*slot)), Some(TargetRequirement::StackSpell { .. })) =>
        {
            return Err(invalid_artifact("damage to a spell controller needs its bound counter result or choice"));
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
        Operation::DamageToDamagedCreatureController { amount, include_ability_controller } => {
            use crate::game::artifacts::{CardType, DamageRecipientFilter, DamageSourceRelation, ObjectPredicate};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..Default::default()
            };
            let relation = if *include_ability_controller { DamageSourceRelation::Source } else { DamageSourceRelation::Any };
            let valid_amount = if *include_ability_controller {
                matches!(amount, AmountExpr::Fixed(1..))
            } else {
                matches!(amount, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
            };
            let trigger = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None },
            } if filter.source_relation == relation
                && matches!(&filter.recipient, DamageRecipientFilter::Permanent { predicate }
                    if predicate.zones == expected.zones && (predicate == &expected
                        || *predicate == ObjectPredicate { types_all: vec![], types_any: vec![CardType::Creature],
                            ..expected.clone() })));
            let self_creature_hit = *include_ability_controller && matches!(&ability.kind,
                AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                    if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(sub.timing, events::Timing::SelfDamageDealt {
                            recipient: events::DamageRecipientKind::Creature, combat: None, opponents_only: false,
                        }));
            if catalog.schema_version() < 6 || !valid_amount || !(trigger || self_creature_hit) || !targets.is_empty()
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("damage to a damaged creature's controller requires its exact trigger and amount"));
            }
        }
        Operation::DamageToAmount { amount, recipient: RecipientRef::DeclaredAttack } => {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            use crate::game::artifacts::object_predicate::ObjectStatePredicate;
            use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryReduction};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate { equipped: Some(true), ..Default::default() }),
                ..Default::default()
            };
            let valid = matches!(amount, AmountExpr::Fixed(1..))
                || matches!(amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                    if quantity.domain == QueryDomain::Battlefield
                        && quantity.reduction == QueryReduction::Count && quantity.predicate == expected);
            let self_attack = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            }) || matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && matches!(sub.timing, events::Timing::Attack { subject: events::AttackSubject::Source }));
            if catalog.schema_version() < 6 || !valid || !targets.is_empty() || !self_attack
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("defending player damage needs one self-attack and a fixed or equipped-count amount"));
            }
        }
        Operation::DamageToAmount {
            recipient: RecipientRef::OccurrenceController,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        } if super::predicates::is_attached_creature_damage_binding(catalog.schema_version(), &ability.kind)
            && targets.is_empty() && ability.target_groups.is_empty()
            && ability.instructions.as_slice() == std::slice::from_ref(operation) => {}
        Operation::DamageToAmount {
            recipient: RecipientRef::Controller,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        } if catalog.schema_version() >= 6 && targets.is_empty() && ability.target_groups.is_empty()
            && matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::DamageDealtToSelf { .. })
                    || matches!(event, TriggerEvent::Subscription(sub)
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && matches!(sub.timing, events::Timing::DamageDealtToSelf { .. }))) => {}
        Operation::DamageToAmount {
            recipient: RecipientRef::ContextPlayer,
            amount: AmountExpr::SourceStat { characteristic: crate::game::artifacts::quantity::EffectiveStat::Power, read: crate::game::artifacts::quantity::ObjectRead::CurrentOrDeparture },
        } => {
            let opposing_noncreature = crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Stack], controller: crate::game::artifacts::ControllerRelation::Opponent,
                types_none: vec![crate::game::artifacts::CardType::Creature], ..Default::default()
            };
            let cast = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SpellCast { predicate } if *predicate == opposing_noncreature)
                    || matches!(event.subscriptions(), [sub] if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && matches!(&sub.timing, events::Timing::SpellCast { subject: events::SubjectRelation::Any, predicate, .. }
                            if *predicate == opposing_noncreature)));
            if catalog.schema_version() < 6 || !cast || !targets.is_empty()
                || !ability.target_groups.is_empty() || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || ability.has_mode_shape()
            {
                return Err(invalid_artifact("source-power damage lost its opposing noncreature spell caster"));
            }
        }
        Operation::DamageToAmount {
            recipient: RecipientRef::ContextPlayer,
            amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount),
        } if catalog.schema_version() >= 6 && targets.is_empty()
            && ability.target_groups.is_empty()
            && matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub)
            } if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && matches!(sub.timing, events::Timing::EquippedCombatDamageToPlayer
                    | events::Timing::Step {
                        step: crate::game::scheduler::Step::Upkeep,
                        player: events::StepPlayer::Controller(
                            crate::game::artifacts::trigger::PlayerRelation::Opponent
                        ),
                        only_first_postcombat_main: false,
                    })) => {}
        Operation::DamageToAmount {
            amount: AmountExpr::Captured(BoundAmountRef::ContextPlayerHandCount), ..
        } => {
            return Err(invalid_artifact("hand count damage requires a bound damaged player or opposing upkeep"));
        }
        Operation::DamageToAmount { recipient: RecipientRef::TargetController { slot: 0 }, .. }
            if catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
                && matches!(previous, Some(Operation::CounterUnlessPaidAmount {
                    result: Some(crate::game::artifacts::instruction::CounterPaymentResult::Always {
                        effect,
                    }), ..
                }) if effect.as_ref() == operation) => {}
        Operation::DamageToAmount {
            recipient: RecipientRef::Controller,
            amount: AmountExpr::Adjusted { expr, arithmetic: crate::game::artifacts::quantity::AmountArithmetic {
                multiplier: 2, offset: 0, divisor: None, rounding: None,
            }},
        } if catalog.schema_version() >= 6 && targets.is_empty() && ability.target_groups.is_empty()
            && ability.instructions.as_slice() == std::slice::from_ref(operation)
            && matches!(expr.as_ref(), AmountExpr::PublicQuery { quantity, read: crate::game::artifacts::quantity::ObjectRead::Current }
                if quantity.domain == crate::game::artifacts::quantity::QueryDomain::Battlefield
                    && quantity.reduction == crate::game::artifacts::quantity::QueryReduction::Count
                    && quantity.predicate == crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: crate::game::artifacts::ControllerRelation::ContextController,
                        types_all: vec![crate::game::artifacts::CardType::Artifact], subtypes_all: vec!["treasure".into()],
                        ..Default::default()
                    })
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if sub.source == events::SourceRoster::Battlefield
                    && sub.cardinality == events::Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(sub.timing, events::Timing::Step {
                        step: crate::game::scheduler::Step::Upkeep,
                        player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    })) => {}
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
            if batch.recipients.iter().any(|recipient| recipient.predicate().is_some_and(
                |predicate| predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::ContextPlayer)
            )) =>
        {
            use crate::game::artifacts::{CardType, ControllerSeatBinding, ObjectPredicate};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller_seat: Some(ControllerSeatBinding::ContextPlayer),
                ..Default::default()
            };
            let combat_player = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && sub.intervening.is_none() && sub.limit.is_none()
                && matches!(sub.timing, events::Timing::SelfCombatDamage {
                    recipient: events::SelfCombatDamageRecipient::Player, ..
                }));
            if catalog.schema_version() < 6 || !combat_player || !targets.is_empty()
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || !matches!(batch.amount, AmountExpr::Fixed(1..) | AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
                || !matches!(batch.recipients.as_slice(), [RecipientRef::Battlefield { predicate }] if *predicate == expected)
            {
                return Err(invalid_artifact("combat victim cohort requires one untargeted self combat damage trigger"));
            }
        }
        Operation::DamageBatch { batch }
            if batch.recipients.iter().any(|recipient| recipient.predicate().is_some_and(
                |predicate| predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer)
            )) =>
        {
            use crate::game::artifacts::{CardType, ControllerSeatBinding, ObjectPredicate};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            if catalog.schema_version() < 6 || !targets.is_empty()
                || !ability.target_groups.is_empty()
                || !is_attack_occurrence_binding(catalog.schema_version(), &ability.kind)
                || !matches!(batch.amount, AmountExpr::Fixed(1..))
                || !matches!(batch.recipients.as_slice(), [RecipientRef::Battlefield { predicate }] if predicate == &expected)
            {
                return Err(invalid_artifact("defending creature damage requires an untargeted attack trigger"));
            }
        }
        Operation::DamageBatch { batch } if batch.binds_announced_controller() => {
            let is_spell = matches!(ability.kind, AbilityKind::Spell);
            let source = is_spell || (stack_activation(&ability.kind)
                && targets == [TargetRequirement::Player] && batch.targets_player_and_permanents()
                && ability.instructions.as_slice() == std::slice::from_ref(operation));
            if catalog.schema_version() < 6 || !source
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || !matches!(targets, [requirement]
                    if super::targets::operation_target_is_supported(operation, requirement, 6, is_spell))
            {
                return Err(invalid_artifact("damage cohort requires its one announced player or planeswalker"));
            }
        }
        Operation::DamageBatch { batch }
            if crate::game::artifacts::recipient::DamageBatch::is_battlefield_union(&batch.recipients)
                && catalog.schema_version() < 6 =>
        {
            return Err(invalid_artifact("simultaneous battlefield damage union requires schema 6"));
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
    if let AbilityKind::Activated { activation } = kind
        && activation.access == crate::game::artifacts::activation::ActivationAccess::HandOwner
    {
        return catalog.schema_version() >= 6
            && activation.result == ActivationResult::Stack
            && activation.timing == ActivationTiming::Priority
            && activation.cost.discard_source
            && activation.cost.costs_mana()
            && ability.modes.is_empty()
            && ability.target_groups.is_empty()
            && ability.targets.len() == 1
            && match ability.instructions.as_slice() {
                [Operation::Damage { target: 0, amount: 1.. }] => true,
                [Operation::Damage { target: 0, amount: 1.. }, Operation::GainLife { amount: 1.. }] => {
                    matches!(ability.targets.as_slice(), [TargetRequirement::Creature])
                }
                [Operation::DamageAmount { target: 0, amount }] => {
                    use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
                    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryReduction};
                    use crate::game::artifacts::CardType;
                    matches!(ability.targets.as_slice(), [TargetRequirement::Creature])
                        && matches!(amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                            if quantity.domain == QueryDomain::Battlefield
                                && quantity.reduction == QueryReduction::Count
                                && quantity.predicate == (ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: ControllerRelation::ContextController,
                                    types_all: vec![CardType::Creature],
                                    ..Default::default()
                                }))
                }
                _ => false,
            };
    }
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

pub(super) fn dragon_loyalty_mana(
    ability: &AbilityDefinition,
    instructions: &[Operation],
    operation: &Operation,
) -> bool {
    use crate::game::artifacts::{ActivationAccess, ActivationResult, ActivationTiming};
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.access == ActivationAccess::BattlefieldController
            && activation.timing == ActivationTiming::Sorcery
            && activation.result == ActivationResult::Stack
            && activation.cost.loyalty_delta == Some(1)
            && !activation.cost.reserves_source()
            && !activation.cost.costs_mana()
            && activation.cost.life_payment == 0 && activation.cost.energy_payment == 0
            && activation.cost.crew_power.is_none() && activation.cost.selected_cost.is_none()
            && activation.cost.station.is_none() && activation.spend_restriction.is_none()
            && activation.requirements.is_empty())
        && ability.costs.is_none()
        && instructions == std::slice::from_ref(operation)
}
