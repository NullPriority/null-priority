use super::*;
use super::card_checks::{
    check_schema_min, has_subtype, has_subtype_ignore_case, is_ordinary_equip_target_for_version,
    validate_predicate_versions,
};

pub(super) fn validate_class_level_scopes(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for ability in &card.abilities {
        let AbilityKind::ClassLevelScope {
            child_ability_ids, ..
        } = &ability.kind
        else {
            continue;
        };
        if version < 6 {
            return Err(invalid("class level scope requires schema-v6"));
        }
        for child_id in child_ability_ids {
            let mut matches = card
                .abilities
                .iter()
                .filter(|sibling| sibling.id == *child_id);
            match (matches.next(), matches.next()) {
                (Some(sibling), None)
                    if sibling.id != ability.id
                        && !matches!(sibling.kind, AbilityKind::ClassLevelScope { .. }) => {}
                _ => {
                    return Err(invalid(
                        "class level scope child_ability_ids must reference a unique non-scope sibling ability",
                    ));
                }
            }
        }
    }
    Ok(())
}

pub(super) fn validate_delayed_trigger_companions(
    card: &CardDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for ability in &card.abilities {
        let mut error: Option<ArtifactError> = None;
        for body in ability.all_instruction_bodies() {
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(body, |_, operation| {
                if error.is_some() {
                    return;
                }
                if let Operation::ScheduleDelayedTrigger {
                    ability_id, timing, bind_source, object_binding,
                } = operation {
                    if version < 6 {
                        error = Some(invalid(
                            "delayed trigger scheduling requires schema-v6",
                        ));
                        return;
                    }
                    let mut matches = card
                        .abilities
                        .iter()
                        .filter(|sibling| sibling.id == *ability_id);
                    if let Operation::ScheduleDelayedTrigger {
                        timing: np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::SameTurnNextAttack,
                        bind_source, object_binding, ..
                    } = operation
                    {
                        if *bind_source || object_binding.is_some()
                            || !matches!(&ability.kind, AbilityKind::Triggered {
                                event: TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
                                    intervening: Some(np_program_mechanics::event_spec::InterveningCondition::ControllerOwnMainPhase), ..
                                }),
                            })
                            || !card.abilities.iter().any(|candidate| candidate.id == *ability_id
                                && matches!(candidate.instructions.as_slice(), [Operation::UntapControlledCreaturesOnAttack]))
                        {
                            error = Some(invalid("next-attack delay needs the own-main trigger and untap companion"));
                            return;
                        }
                    }
                    if let np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::SagaCastRider { rider } = timing
                        && !card.abilities.iter().any(|child| rider.matches_pair(ability, child))
                    {
                        error = Some(invalid("recurring cast rider needs one exact Saga chapter and target-bound companion"));
                        return;
                    }
                    if matches!(timing, np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureCasts
                        | np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries)
                        && (*bind_source || object_binding.is_some()
                            || !matches!(ability.kind, AbilityKind::Spell)
                            || ability.has_mode_shape() || !ability.targets.is_empty()
                            || !ability.target_groups.is_empty() || ability.instructions.len() != 1
                            || !card.abilities.iter().any(|child| child.id == *ability_id
                                && child.targets.is_empty() && child.target_groups.is_empty()
                                && !child.has_mode_shape() && child.costs.is_none()
                                && matches!(child.instructions.as_slice(), [Operation::Draw { amount: 1 }])))
                    {
                        error = Some(invalid("creature cast delay needs a single untargeted draw companion"));
                        return;
                    }
                    match (matches.next(), matches.next()) {
                        (Some(companion), None)
                            if companion.id != ability.id
                                && (matches!(timing, np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::NextOwnUpkeep)
                                    == matches!(companion.instructions.as_slice(), [op] if op.is_upkeep_loss_payment()))
                                && (!matches!(timing, np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::NextOwnUpkeep)
                                    || (!*bind_source && object_binding.is_none() && matches!(ability.kind, AbilityKind::Spell)))
                                && matches!(
                                    companion.kind,
                                    AbilityKind::Triggered {
                                        event: TriggerEvent::DelayedBoundary
                                    }
                                ) => {}
                        _ => {
                            error = Some(invalid(
                                "delayed trigger scheduling requires a unique sibling DelayedBoundary companion ability",
                            ));
                        }
                    }
                }
            })
            .map_err(invalid)?;
            if let Some(err) = error {
                return Err(err);
            }
        }
    }
    Ok(())
}

pub(super) fn mana_colors_in_identity(mana: ManaCost, color_identity: &[ManaColor]) -> bool {
    ManaColor::ALL.into_iter().all(|color| {
        color == ManaColor::Colorless
            || mana.colored[color.index()] == 0
            || color_identity.contains(&color)
    })
}

pub(super) fn check_quantity_version(
    quantity: &np_program_mechanics::artifacts::QueryQuantity,
    version: u16,
    legacy_detail: &str,
    v6_detail: &str,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if (version < 4 && quantity.requires_v4()) || (version < 5 && quantity.requires_v5()) {
        return Err(invalid(legacy_detail));
    }
    if version < 6 && (quantity.requires_v6() || quantity.predicate.requires_v6()) {
        return Err(invalid(v6_detail));
    }
    Ok(())
}

pub(super) fn validate_ability_costs(
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    let Some(cost) = &ability.costs else {
        return Ok(());
    };
    if version < 6 && cost.requires_v6() {
        return Err(invalid("selected or repeatable price requires schema-v6"));
    }
    if cost.loyalty_x {
        use np_program_mechanics::artifacts::{LibraryInstruction, Operation};
        use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use np_program_mechanics::artifacts::action_targets::TargetCount;
        let valid = match ability.instructions.as_slice() {
            [Operation::DamageBatch { batch }] => ability.target_groups.is_empty()
                && matches!(&batch.amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            [Operation::Library { instruction: LibraryInstruction::Selection {
                selection,
            }}] => ability.target_groups.is_empty() && selection.is_loyalty_x_artifact_search(),
            [Operation::SetAnnouncedTargetsTapped { tapped:false }] =>
                matches!(ability.target_groups.as_slice(), [group]
                    if matches!(group.count, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:false })),
            _ => false,
        };
        if !valid || !ability.targets.is_empty() || ability.has_mode_shape() {
            return Err(invalid("loyalty X requires an exact bound result"));
        }
    }
    let checked = match &ability.kind {
        AbilityKind::Spell => cost.validate(),
        AbilityKind::Activated { activation }
            if version >= 5
                && activation.result == ActivationResult::Stack
                && cost.kicker.is_none()
                && (!cost.objects.is_empty()
                    || (version >= 6
                        && (cost.x_units > 0 || cost.loyalty_x
                            || (cost.random_discard > 0
                                && activation.access
                                    == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController)))) =>
        {
            cost.validate_for_activation()
        }
        AbilityKind::Activated { activation }
            if version >= 6
                && matches!(activation.result, ActivationResult::Mana(_))
                && cost.kicker.is_none()
                && cost.x_units == 0
                && !cost.objects.is_empty() =>
        {
            cost.validate_for_activation()
        }
        _ => {
            return Err(invalid(
                "additional object costs require an admitted spell or V5 activation program",
            ));
        }
    };
    checked.map_err(|error| invalid(&error.to_string()))?;
    if cost.per_target_mana.is_some()
        && (version < 6 || !matches!(ability.kind, AbilityKind::Spell)
            || !ability.targets.is_empty() || ability.has_mode_shape()
            || !matches!(ability.target_groups.as_slice(), [group]
                if group.count == (np_program_mechanics::artifacts::action_targets::TargetCount::AnyNumber { minimum: 0 })
                    && group.id.0 == 0
                    && !group.requirement.is_stack()
                    && group.division.is_none() && group.division_spec.is_none()
                    && group == &np_program_mechanics::artifacts::action_targets::TargetGroup::new(group.id, group.requirement.clone(), group.count)))
    {
        return Err(invalid("Per-target mana requires its exact nonmodal, zero-or-more target group"));
    }
    if let Some(entwine) = &cost.entwine {
        if ability.allow_repeat_modes
            || ability.modes.len() != entwine.mode_ids.len()
            || !ability
                .modes
                .iter()
                .map(|mode| mode.id)
                .eq(entwine.mode_ids.iter().copied())
        {
            return Err(invalid(
                "EntwineCostSpec mode_ids must match authored modes in order without repeat",
            ));
        }
    }
    if cost.cast_mode_limit.is_some()
        && (!matches!(ability.kind, AbilityKind::Spell)
            || ability.allow_repeat_modes
            || ability.modes.len() < 2
            || ability.effective_mode_bounds() != Some((1, 2)))
    {
        return Err(invalid(
            "CastModeLimitSpec requires a non-repeating modal spell with bounds 1..=2",
        ));
    }
    if cost.kicker_object.is_some() && (version < 6 || !matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Spell)) {
        return Err(invalid("selected kicker requires a schema-v6 spell"));
    }
    if version < 4 && (cost.x_units != 0 || cost.has_kicker()) {
        return Err(invalid("announced X or Kicker requires schema-v4"));
    }
    Ok(())
}

pub(super) fn validate_ability_modes(
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    version: u16,
    instant_or_sorcery: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if !ability.has_mode_shape() {
        return Ok(());
    }
    let acts_through_modes = matches!(ability.kind, AbilityKind::Spell)
        || version >= 6
            && matches!(
                ability.kind,
                AbilityKind::Triggered { .. }
                    | AbilityKind::Activated {
                        activation: np_program_mechanics::artifacts::ActivationSpec {
                            result: ActivationResult::Stack,
                            ..
                        }
                    }
            );
    if version < 4
        || !acts_through_modes
        || matches!(ability.kind, AbilityKind::Spell) && !instant_or_sorcery
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || !ability.instructions.is_empty()
        || ((ability.mode_count.is_some()
            || ability.min_modes.is_some()
            || ability.max_modes.is_some()
            || ability.allow_repeat_modes)
            && version < 6)
        || (ability.min_modes.is_some() != ability.max_modes.is_some())
        || (match (ability.min_modes, ability.max_modes, ability.mode_count) {
            (Some(min), Some(max), Some(exact)) => min != exact || max != exact,
            _ => false,
        })
        || !(2..=16).contains(&ability.modes.len())
        || {
            let allow_zero_min = version >= 6
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && !ability.allow_repeat_modes;
            ability.effective_mode_bounds().is_none_or(|(min, max)| {
                (min == 0 && !allow_zero_min)
                    || max == 0
                    || min > max
                    || if ability.allow_repeat_modes {
                        max > 16
                    } else {
                        usize::from(max) > ability.modes.len()
                    }
            })
        }
        || {
            let distinct_any = ability.modes.iter().any(|mode| mode.distinct_this_turn);
            let distinct_all =
                !ability.modes.is_empty() && ability.modes.iter().all(|mode| mode.distinct_this_turn);
            distinct_any
                && (version < 6
                    || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || !distinct_all
                    || ability.allow_repeat_modes
                    || ability.effective_mode_bounds() != Some((1, 1)))
        }
        || ability
            .modes
            .iter()
            .enumerate()
            .any(|(index, mode)| {
                !mode.has_valid_id(index)
                    || mode.instructions.is_empty()
                    || !np_program_mechanics::artifacts::target_plan::target_slots_within_limit(
                        &mode.targets,
                        &mode.instructions,
                        version,
                        6,
                    )
            })
    {
        return Err(invalid("invalid complete authored mode inventory"));
    }
    Ok(())
}

pub(super) fn validate_ability_targets(
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if !matches!(ability.kind, AbilityKind::Activated { .. })
        && ability
            .all_target_groups()
            .any(|group| group.activation_opponent_comparison.is_some())
    {
        return Err(invalid(
            "activation_opponent_comparison requires an activated ability",
        ));
    }
    for target in ability.all_targets() {
        if ability.allow_repeat_modes
            && !np_program_mechanics::artifacts::target_plan::is_exact_monocolored_mode_return(ability, version)
            && matches!(target,
            TargetRequirement::OwnGraveyard { predicate, .. } if predicate.target_predicate
                == Some(np_program_mechanics::artifacts::object_predicate::TargetPredicateFilter::Monocolored))
        {
            return Err(invalid(
                "repeated monocolored graveyard targets require occurrence-local mode slots",
            ));
        }
        if matches!(target, TargetRequirement::PlayerOtherThanCastActor) {
            use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
            if version < 6 || ability.targets.as_slice() != [TargetRequirement::PlayerOtherThanCastActor]
                || !ability.target_groups.is_empty() || ability.has_mode_shape()
                || !matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SpellCastObserved { spell_number: Some(1), .. },
                })
                || !matches!(ability.instructions.as_slice(), [Operation::DamageAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue), target: 0,
                }])
            {
                return Err(invalid("cast-actor exclusion requires a first-spell mana-value damage trigger"));
            }
        }
        if matches!(target, TargetRequirement::PlayerLostLifeThisTurn
            | TargetRequirement::PlayerDamagedBySourceThisTurn)
            && (!matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController)
                || ability.targets.len() != 1 || !ability.target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [Operation::LifeBatch { .. }]))
        {
            return Err(invalid("history-qualified player needs one activated life-loss instruction"));
        }
        if ability.all_target_groups().any(|group| group.requirement.requires_creature_partner()) {
            return Err(invalid("shared creature type requires a paired modal declaration"));
        }
        if target.uses_announced_x_bound() {
            if matches!(target, TargetRequirement::Object { predicate } if predicate.target_predicate ==
                    Some(np_program_mechanics::artifacts::object_predicate::TargetPredicateFilter::PowerAtMostAnnouncedX))
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || ability.targets.len() != 1 || !ability.target_groups.is_empty()
                    || ability.has_mode_shape()
                    || ability.costs.as_ref() != Some(&np_program_mechanics::artifacts::CostSpec { x_units: 1, ..Default::default() })
                    || !matches!(ability.instructions.as_slice(), [Operation::Destroy { target: 0 }]))
            {
                return Err(invalid("announced power bound requires one paid X creature-destroy spell"));
            }
            if let TargetRequirement::StackSpell { exclude_self, .. } = target
                && (!*exclude_self || !matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(ability.instructions.as_slice(), [Operation::CounterStackTarget { target: 0, .. }]))
            {
                return Err(invalid("stack X requires an ordinary non-self spell counter"));
            }
            let source = matches!(&ability.kind, AbilityKind::Spell)
                || matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack);
            if version < 6
                || !source
                || !ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
                || ability.all_target_groups().any(|group| group.requirement.uses_announced_x_bound())
                || matches!(target, TargetRequirement::OwnGraveyard { maximum_mana_value: Some(_), .. }
                    | TargetRequirement::AnyGraveyard { maximum_mana_value: Some(_), .. })
                || ability.effective_mode_bounds().is_some_and(|(_, maximum)| maximum > 1)
            {
                return Err(invalid(
                    "announced mana value requires a paid X and an independently bound target slot",
                ));
            }
        }
        if matches!(target, TargetRequirement::PermanentOrPlayer)
            && (version < 6
                || ability.targets != [TargetRequirement::PermanentOrPlayer]
                || !ability.target_groups.is_empty()
                || !ability.modes.is_empty()
                || !matches!(
                    ability.instructions.as_slice(),
                    [Operation::ControlledAttachmentSet { target: 0 }]
                        | [Operation::IncrementTargetCounterKinds { target: 0 }]
                ))
        {
            return Err(invalid(
                "mixed permanent-or-player target requires its exact attachment or counter body",
            ));
        }
        if version < 6 && target.requires_v6() {
            return Err(invalid("target requirement requires schema-v6"));
        }
        if target.is_opponent_only() && version < 6 {
            return Err(invalid("opponent-only target requires schema-v6"));
        }
        match target {
            TargetRequirement::AnyGraveyard { predicate, .. }
            | TargetRequirement::DamageableOrPlayer { predicate }
            | TargetRequirement::Exile { predicate }
            | TargetRequirement::StackSpell {
                predicate: Some(predicate),
                ..
            }
            | TargetRequirement::StackSpellOrAbility {
                predicate: Some(predicate),
                ..
            }
            | TargetRequirement::StackAbility {
                source_predicate: Some(predicate),
                ..
            } => {
                validate_predicate_versions(
                    predicate,
                    version,
                    "target predicate requires schema-v4",
                    "target predicate requires schema-v5",
                    "target predicate requires schema-v6",
                    invalid,
                )?;
                target.validate().map_err(invalid)?;
            }
            _ => {}
        }
        if let TargetRequirement::ObjectAlternatives { predicates } = target {
            if version < 6
                || predicates.len() < 2
                || predicates.iter().enumerate().any(|(index, predicate)| {
                    predicate.zones != [Zone::Battlefield]
                        || predicate.token.is_some()
                        || predicate.validate().is_err()
                        || predicates[..index].contains(predicate)
                })
            {
                return Err(invalid("invalid complete V6 battlefield target disjunction"));
            }
        }
        if matches!(target, TargetRequirement::MentorAttackingCreature)
            && (version < 5
                || !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                )
                || !matches!(
                    ability.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: np_program_mechanics::artifacts::CounterKind::PlusOnePlusOne,
                        count: 1,
                    }]
                ))
        {
            return Err(invalid(
                "Mentor target requires its exact V5 source attack trigger",
            ));
        }
        if let TargetRequirement::Object { predicate }
        | TargetRequirement::OwnGraveyard { predicate, .. } = target
        {
            predicate
                .validate()
                .map_err(|error| invalid(&error.to_string()))?;
            if predicate.requires_v4() {
                check_schema_min(version, 4, "target predicate requires schema-v4", invalid)?;
            }
            let token_outside_v6_battlefield = predicate.token.is_some()
                && (version < 6
                    || !matches!(target, TargetRequirement::Object { .. })
                    || predicate.zones != [Zone::Battlefield]);
            if token_outside_v6_battlefield
                || (version < 6
                    && predicate
                        .keywords_all
                        .iter()
                        .any(|keyword| *keyword != np_program_mechanics::artifacts::Keyword::Defender))
            {
                return Err(invalid(
                    "typed keyword or token predicate is outside this target scope",
                ));
            }
            if predicate.requires_v6() {
                check_schema_min(version, 6, "target predicate requires schema-v6", invalid)?;
            }
            if version < 4
                && matches!(
                    target,
                    TargetRequirement::OwnGraveyard {
                        maximum_mana_value: Some(_),
                        ..
                    }
                )
            {
                return Err(invalid("target predicate requires schema-v4"));
            }
            if matches!(target, TargetRequirement::OwnGraveyard { .. })
                && (predicate.zones != [Zone::Graveyard]
                    || predicate.controller != ControllerRelation::Any)
            {
                return Err(invalid(
                    "own-graveyard target requires a stable owner-zone predicate",
                ));
            }
        }
    }
    Ok(())
}

pub(super) fn validate_ability_counters(
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if version >= 6 {
        return Ok(());
    }
    for body in ability.all_instruction_bodies() {
        let mut v6_counter_found = false;
        np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(body, |_, operation| {
            if let Operation::AddCounters { kind, .. } | Operation::AddSourceCounters { kind, .. } =
                operation
            {
                if counter_requires_v6(*kind) {
                    v6_counter_found = true;
                }
            }
        })
        .map_err(invalid)?;
        if v6_counter_found {
            return Err(invalid("counter kind requires schema-v6"));
        }
    }
    Ok(())
}

pub(super) fn validate_ability_amounts(
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    version: u16,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    for body in ability.all_instruction_bodies() {
        let mut amount_error: Option<ArtifactError> = None;
        np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(body, |_, operation| {
            if amount_error.is_some() {
                return;
            }
            for amount in operation.amount_operands() {
                if let Err(error) = amount.validate() {
                    amount_error = Some(invalid(&error.to_string()));
                    return;
                }
                if version < 4 && amount.requires_v4() {
                    amount_error = Some(invalid("amount expression requires schema-v4"));
                    return;
                }
                if version < 5 && amount.requires_v5() {
                    amount_error = Some(invalid("amount expression requires schema-v5"));
                    return;
                }
                if version < 6 && amount.requires_v6() {
                    amount_error = Some(invalid("amount expression requires schema-v6"));
                    return;
                }
            }
        })
        .map_err(invalid)?;
        if let Some(error) = amount_error {
            return Err(error);
        }
    }
    Ok(())
}

/// Validate Saga `final_chapter` metadata against a loaded `CardDefinition`.
pub fn validate_saga_final_chapter(
    card: &CardDefinition,
    final_chapter: Option<u32>,
    version: u16,
) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    if final_chapter.is_some() && (card.token || !card.has_type(CardType::Enchantment)) {
        return Err(invalid("Saga final_chapter requires a non-token Enchantment"));
    }
    np_program_mechanics::artifacts::trigger::validate_saga_final_chapter(
        has_subtype_ignore_case(card, "saga"),
        final_chapter,
        version,
    )
    .map_err(invalid)
}

pub fn has_manifest_aura_entry(card: &CardDefinition, version: u16) -> bool {
    version >= 6
        && !card.token
        && card.card_types == [CardType::Enchantment]
        && !has_subtype(card, "aura")
        && card
            .abilities
            .iter()
            .filter(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    }
                ) && ability.instructions == [Operation::ManifestTopAttachSourceAsAura]
                    && ability.targets.is_empty()
                    && ability.target_groups.is_empty()
                    && !ability.has_mode_shape()
                    && ability.costs.is_none()
            })
            .count()
            == 1
}

/// Convenience extension trait mirroring `CardDefinition::has_manifest_aura_entry`.
pub trait CardDefinitionValidateExt {
    fn has_manifest_aura_entry(&self, version: u16) -> bool;
}

impl CardDefinitionValidateExt for CardDefinition {
    fn has_manifest_aura_entry(&self, version: u16) -> bool {
        has_manifest_aura_entry(self, version)
    }
}

pub(super) fn validate_recipient_binding(
    recipients: &RecipientBinding,
    version: u16,
    has_color_designation: bool,
    has_creature_type_designation: bool,
    has_attachment_form: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    recipients
        .validate(version)
        .map_err(|error| invalid(&error.to_string()))?;
    match recipients {
        RecipientBinding::BattlefieldOfChosenColor { .. } if !has_color_designation => {
            return Err(invalid(
                "chosen-color modifier requires the same source's entry designation",
            ));
        }
        RecipientBinding::BattlefieldOfChosenCreatureType { .. } if version < 6 => {
            return Err(invalid(
                "chosen-creature-type modifier requires schema-v6",
            ));
        }
        RecipientBinding::BattlefieldOfChosenCreatureType { .. }
            if !has_creature_type_designation =>
        {
            return Err(invalid(
                "chosen-creature-type modifier requires the same source's entry designation",
            ));
        }
        RecipientBinding::AttachedObject { .. }
        | RecipientBinding::EnchantedPlayerCreatures { .. }
        | RecipientBinding::EnchantedEquipmentBearer { .. }
        | RecipientBinding::EquippedCombatCounterpart { .. } if !has_attachment_form => {
            return Err(invalid(
                "attached continuous ability requires a complete native Equipment or Aura source",
            ));
        }
        RecipientBinding::SourceRingBearerObject { .. }
        | RecipientBinding::SourceControlledAuraRecipient { .. }
        | RecipientBinding::SourceBlockCounterpartObject { .. }
        | RecipientBinding::SourceCounterPlacementRecipient { .. }
        | RecipientBinding::SourceAttackHistoryRecipient { .. }
        | RecipientBinding::SourceNamedLandRecipient { .. }
            if version < 6 =>
        {
            return Err(invalid(
                "relationship-scoped continuous recipient requires schema-v6",
            ));
        }
        _ => {}
    }
    Ok(())
}

pub(super) fn validate_entry_rule(
    card: &CardDefinition,
    rule: &np_program_mechanics::artifacts::EntryRule,
    version: u16,
    has_kicker: bool,
    entry_axes: &mut BTreeSet<np_program_mechanics::artifacts::entry::EntryAxis>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    match rule {
        np_program_mechanics::artifacts::EntryRule::Counters { counter, .. }
            if version < 6 && counter_requires_v6(*counter) =>
        {
            return Err(invalid("counter entry kind requires schema-v6"));
        }
        np_program_mechanics::artifacts::EntryRule::IntrinsicCounter {
            required_type: Some(required_type),
            ..
        } if !required_type.matches_definition(card) => {
            return Err(invalid(
                "intrinsic entry counter disagrees with the card's printed types or subtypes",
            ));
        }
        np_program_mechanics::artifacts::EntryRule::KeywordCounterChoice { .. } if !card.has_type(CardType::Creature) => {
            return Err(invalid("a keyword counter entry choice must belong to a creature"));
        }
        np_program_mechanics::artifacts::EntryRule::SacrificeLandAsEntry { .. } if !card.has_type(CardType::Land) => {
            return Err(invalid("a land entry sacrifice must belong to a land"));
        }
        np_program_mechanics::artifacts::EntryRule::IfKickedCounters { .. } => {
            check_schema_min(
                version,
                6,
                "kicked entry counter rule requires schema-v6",
                invalid,
            )?;
            if !has_kicker {
                return Err(invalid(
                    "kicked entry counter rule requires an authored kicker cost",
                ));
            }
        }
        _ => {}
    }
    if rule.requires_v6() {
        check_schema_min(version, 6, "entry rule requires schema-v6", invalid)?;
    }
    rule.validate()
        .map_err(|error| invalid(&error.to_string()))?;
    let allow_repeated_counter_modifier =
        version >= 6 && matches!(rule, np_program_mechanics::artifacts::EntryRule::ModifiesEntryCounters { .. });
    let allow_riot_with_plus_one = version >= 6
        && {
            let mut riot_count = 0usize;
            let mut plus_one_count = 0usize;
            for ability in &card.abilities {
                if let AbilityKind::Entry { rule: other } = &ability.kind {
                    match other {
                        np_program_mechanics::artifacts::EntryRule::Riot { .. } => riot_count += 1,
                        np_program_mechanics::artifacts::EntryRule::PlusOneCounters { .. } => plus_one_count += 1,
                        _ => {}
                    }
                }
            }
            riot_count == 1
                && plus_one_count == 1
                && matches!(
                    rule,
                    np_program_mechanics::artifacts::EntryRule::Riot { .. } | np_program_mechanics::artifacts::EntryRule::PlusOneCounters { .. }
                )
        };
    let allow_external_entry_tapped =
        version >= 6 && matches!(rule, np_program_mechanics::artifacts::EntryRule::ExternalEntryTapped { .. }
            | np_program_mechanics::artifacts::EntryRule::OtherPermanentsEnterWithSourceTapState { .. });
    if version < 5 && (rule.requires_entry_choice_carrier() || !entry_axes.is_empty())
        || !(allow_external_entry_tapped
            || entry_axes.insert(rule.stacking_axis())
            || allow_repeated_counter_modifier
            || allow_riot_with_plus_one)
    {
        return Err(invalid(
            "entry rule requires schema-v5 or repeats an authored entry axis",
        ));
    }
    Ok(())
}

pub(super) fn validate_immediate_mana_rider(
    card: &CardDefinition,
    rider: &ImmediateManaRider,
    version: u16,
    has_color_designation: bool,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    let predicate = card
        .aura_enchant
        .as_ref()
        .and_then(|enchant| enchant.predicate.as_ref());
    match rider {
        ImmediateManaRider::AttachedLand { .. } => {
            if version < 4 || predicate.is_none_or(|pred| pred.types_all != [CardType::Land]) {
                return Err(invalid(
                    "immediate mana rider requires a V4 Aura with exact land attachment",
                ));
            }
        }
        ImmediateManaRider::AttachedChosenColor { subject, .. } => {
            let matches_subject = predicate.is_some_and(|pred| {
                pred.types_all == [CardType::Land]
                    && match subject {
                        ManaRiderSubject::Land => pred.subtypes_any.is_empty(),
                        ManaRiderSubject::Plains
                        | ManaRiderSubject::Island
                        | ManaRiderSubject::Swamp
                        | ManaRiderSubject::Mountain
                        | ManaRiderSubject::Forest => subject
                            .basic_land_subtype()
                            .is_some_and(|subtype| pred.subtypes_any.as_slice() == [subtype]),
                        ManaRiderSubject::SnowLand => {
                            pred.subtypes_any.is_empty()
                                && pred.supertypes_all.iter().any(|s| s == "snow")
                        }
                    }
            });
            if version < 6 || !has_color_designation || !matches_subject {
                return Err(invalid(
                    "chosen-color mana rider requires a V6 Aura with choose_color entry and matching land/forest enchant predicate",
                ));
            }
        }
        ImmediateManaRider::TriggeredManaChoice { .. }
        | ImmediateManaRider::ControllerTapFixedMana { .. } => {
            if version < 6 {
                return Err(invalid(
                    "triggered mana choice rider requires schema-v6",
                ));
            }
        }
    }
    rider
        .validate()
        .map_err(|error| invalid(&error.to_string()))
}

pub(super) fn closed_bands_with_other(
    recipients: &RecipientBinding,
    quality: &np_program_mechanics::combat_spec::BandQuality,
) -> bool {
    // Bands with other (CR 702.22) is strictly a battlefield-scoped legendary
    // creature predicate; relationship-scoped bindings (Slice 5C) are excluded.
    let RecipientBinding::Battlefield { predicate } = recipients else {
        return false;
    };
    *quality == np_program_mechanics::combat_spec::BandQuality::Legendary
        && predicate.colors_all.len() == 1
        && predicate.colors_all[0] != ManaColor::Colorless
        && *predicate
            == np_program_mechanics::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                colors_all: predicate.colors_all.clone(),
                legendary: Some(true),
                ..np_program_mechanics::artifacts::ObjectPredicate::default()
            }
}

pub(super) fn validate_groups(
    version: u16,
    targets: &[TargetRequirement],
    groups: &[np_program_mechanics::artifacts::TargetGroup],
    costs: Option<&np_program_mechanics::artifacts::CostSpec>,
) -> Result<(), &'static str> {
    use np_program_mechanics::artifacts::action_targets::TargetCount;
    if groups.is_empty() {
        return Ok(());
    }
    if version < 6 || !targets.is_empty() {
        return Err("typed target groups require schema-v6 and no competing flat targets");
    }
    for (index, group) in groups.iter().enumerate() {
        if usize::from(group.id.0) != index {
            return Err("target group IDs must follow authored order");
        }
        group.validate()?;
        for &other in &group.different_from_groups {
            if usize::from(other.0) >= groups.len() {
                return Err("target group refers to an undeclared distinctness group");
            }
        }
        if let Some(other) = group.same_player_group
            && usize::from(other.0) >= index
        {
            return Err("target group same_player_group must reference an earlier group");
        }
        if let Some(link) = group.shared_permanent_type_group {
            if usize::from(link.group.0) >= index {
                return Err(
                    "target group shared_permanent_type_group must reference an earlier group",
                );
            }
            if !groups[usize::from(link.group.0)]
                .requirement
                .is_battlefield_object()
            {
                return Err(
                    "target group shared_permanent_type_group requires both groups to be battlefield objects",
                );
            }
        }
        if let TargetCount::PaidAddon { slot, .. } = group.count
            && !costs.is_some_and(|cost| cost.addons.iter().any(|addon| addon.slot == slot))
        {
            return Err("target group refers to an undeclared repeatable price");
        }
    }
    Ok(())
}

pub(super) fn distinct_intrinsic_mana(card: &CardDefinition, mana_count: usize) -> bool {
    let expected: Vec<_> = card
        .subtypes
        .iter()
        .filter_map(|subtype| {
            let color = match subtype.as_str() {
                "plains" => ManaColor::White,
                "island" => ManaColor::Blue,
                "swamp" => ManaColor::Black,
                "mountain" => ManaColor::Red,
                "forest" => ManaColor::Green,
                _ => return None,
            };
            Some((subtype, color))
        })
        .collect();
    if expected.len() <= 1 {
        return true;
    }
    mana_count == expected.len() && expected.into_iter().all(|(subtype, color)| {
        let mut bundle = [0; 6];
        bundle[color.index()] = 1;
        let id = format!("{}:static:front:intrinsic-mana-{subtype}", card.id);
        card.abilities.iter().any(|ability| {
            ability.id == id && ability.targets.is_empty() && ability.instructions.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.cost.tap_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.costs_mana()
                        && activation.requirements.is_empty()
                        && activation.spend_restriction.is_none()
                        && activation.result == ActivationResult::Mana(np_program_mechanics::artifacts::ManaOutput::FixedBundle(bundle)))
        })
    })
}


pub(super) fn verified_v6_equip(ability: &np_program_mechanics::artifacts::AbilityDefinition, version: u16) -> bool {
    version >= 6
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery
                && activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack
                && !activation.cost.tap_source
                && !activation.cost.sacrifice_source
                && activation.spend_restriction.is_none()
                && activation.requirements.attachment
                    == Some(np_program_mechanics::artifacts::activation_requirements::AttachmentActivation::Equip))
        && is_ordinary_equip_target_for_version(&ability.targets, version)
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { target: 0 }]
        )
}

fn is_land_only_library_filter(filter: &np_program_mechanics::artifacts::private_selection::LibraryCardFilter) -> bool {
    filter.validate().is_ok()
        && filter.types_all == [CardType::Land]
        && filter.types_any.is_empty()
        && filter.excluded_types.is_empty()
        && filter.colors_any.is_empty()
        && filter.colorless.is_none()
        && filter.names.is_empty()
        && filter.mana_value.is_none()
        && !filter.mana_value_at_most_announced_x
        && !filter.mana_value_equal_discarded_source
        && filter.any_of.is_empty()
}

pub(super) fn nonmana_search_land_for_version(ability: &np_program_mechanics::artifacts::AbilityDefinition, version: u16) -> bool {
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.timing == ActivationTiming::Priority
            && activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
            && activation.result == ActivationResult::Stack
            && activation.cost.tap_source
            && activation.cost.sacrifice_source
            && !activation.cost.costs_mana()
            && activation.spend_restriction.is_none())
        && ability.costs.is_none()
        && ability.targets.is_empty()
        && ability.modes.is_empty()
        && match ability.instructions.as_slice() {
            [Operation::Library {
                instruction: np_program_mechanics::artifacts::library::LibraryInstruction::SearchBasicLand {
                    destination: np_program_mechanics::artifacts::library::BasicLandDestination::BattlefieldTapped,
                }
            }] => true,
            [Operation::Library {
                instruction: np_program_mechanics::artifacts::library::LibraryInstruction::Selection {
                    selection: np_program_mechanics::artifacts::private_selection::LibrarySelection::SearchLibrary {
                        filter,
                        max_count,
                        max_count_expr: None,
                        destination:
                            np_program_mechanics::artifacts::private_selection::LibrarySearchDestination::Battlefield
                            | np_program_mechanics::artifacts::private_selection::LibrarySearchDestination::BattlefieldTapped,
                        ..
                    }
                }
            }] => version >= 6 && *max_count >= 1 && is_land_only_library_filter(filter),
            [Operation::Library {
                instruction: np_program_mechanics::artifacts::library::LibraryInstruction::Selection {
                    selection: np_program_mechanics::artifacts::private_selection::LibrarySelection::SearchLand { search }
                }
            }] => {
                version >= 6
                    && matches!(
                        search.placement,
                        np_program_mechanics::artifacts::private_selection::LandPlacement::Battlefield
                            | np_program_mechanics::artifacts::private_selection::LandPlacement::BattlefieldTapped
                    )
            }
            _ => false,
        }
}

pub(super) fn check_static_shell(
    spell_only: bool,
    ability: &np_program_mechanics::artifacts::AbilityDefinition,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if spell_only || !ability.has_static_shell() {
        return Err(invalid("unsupported static ability form"));
    }
    Ok(())
}

/// Distinct derivative slots may encode two copies of the same printed Haunt reward.
pub(super) fn plain_haunt_token_pair<'a>(
    entry: &'a np_program_mechanics::artifacts::AbilityDefinition, death: &'a np_program_mechanics::artifacts::AbilityDefinition,
) -> Option<(&'a str, &'a str)> {
    match (entry.instructions.as_slice(), death.instructions.as_slice()) {
        ([Operation::CreateToken {
            token: lhs, count: left, recipient: None, tapped: false, attacking: false, cleanup: None,
        }], [Operation::CreateToken {
            token: rhs, count: right, recipient: None, tapped: false, attacking: false, cleanup: None,
        }]) if *left > 0 && left == right => Some((lhs.as_str(), rhs.as_str())),
        _ => None,
    }
}

pub(super) fn validate_haunt_token_derivatives(
    card: &CardDefinition, tokens: &[TokenDefinition],
) -> Result<(), ArtifactError> {
    let Some(death) = card.abilities.iter().find(|ability| matches!(ability.kind,
        AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied })) else { return Ok(()) };
    let mut entries = card.abilities.iter().filter(|ability| {
        matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
            && ability.targets == death.targets && ability.target_groups == death.target_groups
            && ability.modes == death.modes && ability.mode_count == death.mode_count
            && ability.min_modes == death.min_modes && ability.max_modes == death.max_modes
            && ability.allow_repeat_modes == death.allow_repeat_modes
    }).filter_map(|entry| plain_haunt_token_pair(entry, death).map(|(left,right)| (entry,left,right)));
    let Some((entry, left, right)) = entries.next() else { return Ok(()) };
    if entries.next().is_some() {
        return Err(ArtifactError::new(format!("{}: Haunt token reward has multiple entry owners", card.id)));
    }
    let derivative = |id: &str, parent: &str| tokens.iter().find(|token| {
        token.id == id && token.parent_card == card.id && token.parent_ability == parent
    });
    let equivalent = |left: &TokenDefinition, right: &TokenDefinition| {
        left.abilities.is_empty() && right.abilities.is_empty()
            && left.name == right.name && left.card_types == right.card_types
            && left.legendary == right.legendary && left.subtypes == right.subtypes
            && left.colors == right.colors && left.power == right.power
            && left.toughness == right.toughness && left.keywords == right.keywords
    };
    if left == right || !derivative(left, &entry.id).zip(derivative(right, &death.id))
        .is_some_and(|(left, right)| equivalent(left, right))
    {
        return Err(ArtifactError::new(format!(
            "{}: Haunt requires independently bound token derivatives with identical printed characteristics", card.id
        )));
    }
    Ok(())
}

