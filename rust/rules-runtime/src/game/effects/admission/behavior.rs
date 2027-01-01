use super::{invalid_artifact, stack_activation};
use crate::game::events;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, Catalog,
    ControllerRelation, Keyword, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
    TriggerEvent,
};
use crate::game::state::Zone;
use crate::game::wire::Error;
use super::ordered_leaves::life_batch_recipients_admitted;
use super::predicates::{
    battlefield_creature, battlefield_only, is_creature_token,
    is_defending_player_occurrence_binding, is_granted_equip, is_occurrence_controller_binding,
    is_resolving_kind, is_self_death, is_spell_or_triggered, subtype_only_selection_v6,
    validate_battlefield_predicate,
};

pub(super) fn validate_behavior(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    if let Some(token) = operation.token_definition()
        && catalog.token(token).is_none()
    {
        return Err(invalid_artifact(format!(
            "ability {} has no token definition for {token}",
            ability.id
        )));
    }
    match operation {
        Operation::CounterStackTarget { target, .. }
        | Operation::CounterStackFollowup { target, .. } => {
            let allowed_kind = matches!(ability.kind, AbilityKind::Spell)
                || (catalog.schema_version() >= 6
                    && (matches!(ability.kind, AbilityKind::Triggered { .. })
                        || matches!(
                            &ability.kind,
                            AbilityKind::Activated { activation }
                                if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                                    && activation.result == ActivationResult::Stack
                        )));
            let self_spell_target = matches!(ability.kind, AbilityKind::Spell)
                && matches!(
                    targets.get(usize::from(*target)),
                    Some(TargetRequirement::StackSpell {
                        exclude_self: false,
                        ..
                    })
                );
            if !allowed_kind || self_spell_target {
                return Err(invalid_artifact(format!(
                    "ability {} is outside the supported spell counter form",
                    ability.id
                )));
            }
        }
        Operation::AttachSource { .. }
            if targets.iter().any(crate::game::artifacts::validation::opponent_attachment_target)
                && !(catalog.schema_version() >= 6
                    && crate::game::artifacts::validation::opponent_attachment_activation(ability)) =>
        {
            return Err(invalid_artifact("Opponent attachment requires a dedicated sorcery activation"));
        }
        Operation::AttachSource { .. }
            if !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && (activation.timing == ActivationTiming::Sorcery
                        || (catalog.schema_version() >= 6
                            && activation.timing == ActivationTiming::Priority
                            && activation.access
                                == crate::game::artifacts::activation::ActivationAccess::BattlefieldController))
                    && !activation.cost.tap_source && !activation.cost.sacrifice_source)
                && !is_granted_equip(catalog.schema_version(), &ability.kind)
                && !(catalog.schema_version() >= 3
                    && matches!(
                        ability.kind,
                        AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                        }
                    ))
                && !(catalog.schema_version() >= 6
                    && matches!(
                        &ability.kind,
                        AbilityKind::Triggered { event }
                            if !matches!(event, TriggerEvent::DelayedBoundary { .. })
                    )) =>
        {
            return Err(invalid_artifact(format!(
                "ability {} does not have a supported equip payment",
                ability.id
            )));
        }
        Operation::GainLife { amount } if i32::try_from(*amount).is_err() => {
            return Err(invalid_artifact(format!(
                "ability {} has a life gain outside the signed life range",
                ability.id
            )));
        }
        Operation::CreateToken {
            count, recipient, ..
        } => {
            if *count == 0 {
                return Err(invalid_artifact("token creation count must be positive"));
            }
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                ) && !(catalog.schema_version() >= 6
                    && matches!(value, RecipientRef::AnnouncedTarget { .. }))
            }) {
                return Err(invalid_artifact(
                    "token creation has an unsupported controller binding",
                ));
            }
            if let Some(RecipientRef::AnnouncedTarget { slot }) = recipient
                && !matches!(
                    targets.get(usize::from(*slot)),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                )
            {
                return Err(invalid_artifact(
                    "token creation recipient target must name a declared player slot",
                ));
            }
        }
        Operation::CreateTokenAmount { recipient, .. }
        | Operation::CreateTokenDynamicPT { recipient, .. }
        | Operation::CreateTokenCopy { recipient, .. } => {
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                ) && !(catalog.schema_version() >= 6
                    && matches!(value, RecipientRef::AnnouncedTarget { .. }))
            }) {
                return Err(invalid_artifact(
                    "token creation has an unsupported controller binding",
                ));
            }
            if let Some(RecipientRef::AnnouncedTarget { slot }) = recipient
                && !matches!(
                    targets.get(usize::from(*slot)),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                )
            {
                return Err(invalid_artifact(
                    "token creation recipient target must name a declared player slot",
                ));
            }
        }
        Operation::ProhibitNextUntap { steps, .. } => {
            if !matches!(*steps, 1 | 2) || !is_resolving_kind(&ability.kind) {
                return Err(invalid_artifact(
                    "next-untap prohibition requires 1 or 2 steps on a resolving ability",
                ));
            }
        }
        Operation::Transform { target: None }
            if matches!(
                ability.kind,
                AbilityKind::Spell
                    | AbilityKind::OverloadedSpell { .. }
                    | AbilityKind::CleavedSpell { .. }
            ) =>
        {
            return Err(invalid_artifact(
                "self-transform requires a permanent ability frame",
            ));
        }
        Operation::MadnessCastChoice { .. }
            if !matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            return Err(invalid_artifact(
                "madness cast choice requires a triggered exile frame",
            ));
        }
        Operation::CreateTokenAttackThisCombat { token } => {
            let creature = catalog.token(token).is_some_and(is_creature_token);
            let beginning_combat = matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub)
                } if matches!(
                    sub.timing,
                    events::Timing::Step {
                        step: crate::game::scheduler::Step::BeginningCombat,
                        ..
                    }
                )
            );
            if !creature || !beginning_combat {
                return Err(invalid_artifact(
                    "attack-this-combat token requires a creature token and beginning-combat trigger",
                ));
            }
        }
        Operation::CreateTokenFightOpponents { token } => {
            if !targets.is_empty() || !catalog.token(token).is_some_and(is_creature_token) {
                return Err(invalid_artifact(
                    "fight-cohort token requires an untargeted creature token definition",
                ));
            }
        }
        Operation::DrawEachPlayer { amount } if *amount == 0 => {
            return Err(invalid_artifact("draw-each-player amount must be positive"));
        }
        Operation::DrawControllerAndOpponents {
            controller_amount,
            opponent_amount,
        } if catalog.schema_version() < 6 || *controller_amount == 0 || *opponent_amount == 0 => {
            return Err(invalid_artifact(
                "controller-and-opponents draw requires schema 6+ and positive counts",
            ));
        }
        Operation::DiscardDrawUpTo {
            maximum,
            draw_offset,
        } if matches!(maximum, Some(0)) || *draw_offset > 1 => {
            return Err(invalid_artifact(
                "discard_draw_up_to requires positive fixed maximum and draw_offset in 0..=1",
            ));
        }
        Operation::RemoveAllCounters { predicate, .. } => {
            validate_battlefield_predicate(
                predicate,
                "counter removal predicate is outside the battlefield",
            )?;
        }
        Operation::LifeBatch { batch } => {
            if !life_batch_recipients_admitted(catalog.schema_version(), batch)
                || !(is_spell_or_triggered(&ability.kind)
                    || (catalog.schema_version() >= 6
                        && (stack_activation(&ability.kind)
                            || matches!(ability.kind, AbilityKind::OpeningHandReveal { .. }))))
            {
                return Err(invalid_artifact(
                    "scoped life lacks a proved source or recipients",
                ));
            }
            if batch.losers == RecipientRef::DeclaredAttack
                && !is_defending_player_occurrence_binding(catalog.schema_version(), &ability.kind)
            {
                return Err(invalid_artifact(format!(
                    "ability {} lacks a defending-player occurrence binding",
                    ability.id
                )));
            }
            if batch.losers == RecipientRef::ContextPlayer
                && !matches!(ability.kind, AbilityKind::Triggered { .. })
            {
                return Err(invalid_artifact(format!(
                    "ability {} lacks a trigger context player binding",
                    ability.id
                )));
            }
            if batch.losers == RecipientRef::OccurrenceController
                && !is_occurrence_controller_binding(catalog.schema_version(), &ability.kind)
            {
                return Err(invalid_artifact(format!(
                    "ability {} lacks an occurrence-controller trigger binding",
                    ability.id
                )));
            }
            if matches!(batch.losers, RecipientRef::TargetController { .. })
                && catalog.schema_version() < 6
            {
                return Err(invalid_artifact(
                    "target-controller life loss requires artifact schema 6",
                ));
            }
            if let RecipientRef::AnnouncedTarget { slot } = batch.losers
                && !matches!(
                    targets.get(usize::from(slot)),
                    Some(TargetRequirement::Player)
                )
                && !(catalog.schema_version() >= 6
                    && matches!(
                        targets.get(usize::from(slot)),
                        Some(TargetRequirement::OpponentPlayer)
                    ))
            {
                return Err(invalid_artifact(
                    "scoped life target must name a declared player slot",
                ));
            }
        }
        Operation::DestructionBatch { batch } if !batch.has_closed_recipients() => {
            return Err(invalid_artifact("destruction lacks a closed permanent set"));
        }
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            if !optional.has_closed_body()
                || !matches!(ability.kind, AbilityKind::Spell)
                || targets.len() != 1
                || catalog.schema_version() < 6
            {
                return Err(invalid_artifact(
                    "affected optional search needs its exact departed controller",
                ));
            }
        }
        Operation::OptionalControlled { optional }
            if !optional.has_closed_body()
                || (optional.has_controller_trigger_body()
                    && (catalog.schema_version() < 6
                        || !matches!(ability.kind, AbilityKind::Triggered { .. })
                        || !target_groups.is_empty()
                        || targets.len() != usize::from(optional_body_has_target(&optional.body))))
                || (if catalog.schema_version() >= 6 {
                    optional_body_has_target(&optional.body)
                        && targets.is_empty()
                        && target_groups.is_empty()
                } else {
                    optional_body_has_target(&optional.body) != !targets.is_empty()
                })
                || ((!targets.is_empty()
                    || (catalog.schema_version() >= 6 && !target_groups.is_empty()))
                    && if catalog.schema_version() >= 6 {
                        !is_resolving_kind(&ability.kind)
                    } else {
                        !current
                            || !matches!(
                                ability.kind,
                                AbilityKind::Triggered {
                                    event: TriggerEvent::SelfEnteredBattlefield
                                }
                            ) && !(catalog.schema_version() >= 5
                                && is_self_death(&ability.kind))
                    }) =>
        {
            return Err(invalid_artifact(
                "optional instruction lacks its proved controller or closed free body",
            ));
        }
        Operation::AddSourceCounters { .. } | Operation::AddSourceCountersAmount { .. }
            if !matches!(ability.kind, AbilityKind::Triggered { .. })
                && !(catalog.schema_version() >= 5 && stack_activation(&ability.kind)) =>
        {
            return Err(invalid_artifact(
                "source counter lacks its triggered battlefield binding",
            ));
        }
        _ => {}
    }
    Ok(())
}

pub(super) fn validate_modifiers(
    version: u16,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    operation: &Operation,
) -> Result<(), Error> {
    match operation {
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            if let Some(predicate) = condition {
                validate_battlefield_predicate(
                    predicate,
                    "target modifier condition is outside the battlefield",
                )?;
            }
            if !modifier.is_valid() || (version < 6 && !modifier.granted_abilities.is_empty()) {
                return Err(invalid_artifact("invalid temporary target modifier"));
            }
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            predicate.validate()?;
            let keyword_only = modifier.power == 0 && modifier.toughness == 0;
            if !battlefield_only(predicate)
                || (!keyword_only
                    && !battlefield_creature(predicate)
                    && !subtype_only_selection_v6(version, predicate))
                || !modifier.is_valid()
                || (version < 6 && !modifier.granted_abilities.is_empty())
            {
                return Err(invalid_artifact(
                    "invalid fixed creature selection modifier",
                ));
            }
        }
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            ..
        } => {
            use crate::game::artifacts::instruction::TargetBoundSelection;
            let (target_slot, predicate, expects_player) = match selector {
                TargetBoundSelection::SameNameAsTarget { target, predicate } => {
                    (usize::from(*target), predicate, false)
                }
                TargetBoundSelection::ControlledByTargetPlayer { target, predicate } => {
                    (usize::from(*target), predicate, true)
                }
            };
            predicate.validate()?;
            if !battlefield_only(predicate)
                || !modifier.is_valid()
                || (version < 6 && !modifier.granted_abilities.is_empty())
            {
                return Err(invalid_artifact(
                    "invalid target-bound selection modifier",
                ));
            }
            let Some(req) = targets.get(target_slot) else {
                return Err(invalid_artifact(
                    "target-bound selection modifier references missing target slot",
                ));
            };
            let is_player = matches!(
                req,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            );
            if expects_player != is_player {
                return Err(invalid_artifact(
                    "target-bound selection modifier target kind mismatch",
                ));
            }
        }
        Operation::ModifySelectionDynamic {
            predicate,
            keywords,
            ..
        } => {
            validate_battlefield_predicate(
                predicate,
                "dynamic selection modifier predicate is outside the battlefield",
            )?;
            if (!battlefield_creature(predicate)
                && !subtype_only_selection_v6(version, predicate))
                || !super::modifiers::keywords_unique(keywords)
                || (version < 6 && keywords.iter().copied().any(Keyword::requires_v6))
            {
                return Err(invalid_artifact(
                    "invalid dynamic creature selection modifier",
                ));
            }
        }
        Operation::ModifyTargetDynamic {
            keywords,
            condition,
            ..
        } => {
            if let Some(predicate) = condition {
                validate_battlefield_predicate(
                    predicate,
                    "target modifier condition is outside the battlefield",
                )?;
            }
            if !super::modifiers::keywords_unique(keywords) {
                return Err(invalid_artifact("invalid dynamic target modifier"));
            }
        }
        Operation::ModifySourceDynamic { keywords, .. } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            if !super::modifiers::keywords_unique(keywords) || !untargeted {
                return Err(invalid_artifact(
                    "dynamic source modifier lacks a supported source frame",
                ));
            }
        }
        Operation::ModifySourceCharacteristics { keywords, .. } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            if version < 6 || !super::modifiers::keywords_unique(keywords) || !untargeted {
                return Err(invalid_artifact(
                    "source characteristic modifier lacks a supported V6 source frame",
                ));
            }
        }
        Operation::ModifySelectionCharacteristics {
            predicate,
            keywords,
            ..
        } => {
            validate_battlefield_predicate(
                predicate,
                "selection characteristic modifier is outside the battlefield",
            )?;
            if version < 6 || !super::modifiers::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "selection characteristic modifier lacks a supported V6 frame",
                ));
            }
        }
        Operation::ModifyTargetCharacteristics { keywords, .. } => {
            if version < 6 || !super::modifiers::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "target characteristic modifier lacks a supported V6 frame",
                ));
            }
        }
        Operation::ModifySourceAttachment { modifier, .. } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            if version < 6 || !modifier.is_valid() || !untargeted {
                return Err(invalid_artifact(
                    "source attachment modifier lacks a supported V6 source frame",
                ));
            }
        }
        Operation::UntapSourceAttachment { .. }
        | Operation::RegenerateSourceAttachment { .. }
        | Operation::AddCountersToAttached { .. } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            if version < 6 || !untargeted {
                return Err(invalid_artifact(
                    "source attachment action lacks a supported V6 source frame",
                ));
            }
        }
        Operation::GrantSourceAttachmentDeclarationRestriction { restriction, .. } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            if version < 6 || !untargeted {
                return Err(invalid_artifact(
                    "source attachment declaration restriction lacks a supported V6 source frame",
                ));
            }
            restriction.validate(version)?;
        }
        Operation::GrantSetDeclarationRestriction { restriction, .. } => {
            if version < 6 || !is_resolving_kind(&ability.kind) {
                return Err(invalid_artifact(
                    "set declaration restriction lacks a supported V6 resolving frame",
                ));
            }
            restriction.validate(version)?;
        }
        Operation::RevealColoredHandThenEffect { .. } => {
            if version < 6 || !is_resolving_kind(&ability.kind) {
                return Err(invalid_artifact(
                    "reveal_colored_hand_then_effect requires a V6 resolving frame",
                ));
            }
        }
        Operation::ChooseUntapLands { .. } => {
            if version < 6 || !is_resolving_kind(&ability.kind) {
                return Err(invalid_artifact(
                    "choose_untap_lands requires a V6 resolving frame",
                ));
            }
        }
        Operation::OfferGraftCounterMovement => {
            if version < 6
                || !matches!(ability.kind, AbilityKind::Triggered { .. })
                || !targets.is_empty()
            {
                return Err(invalid_artifact(
                    "graft counter movement requires an untargeted V6 triggered ability",
                ));
            }
        }
        Operation::AddEventObjectCounters { .. } => {
            if version < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. }) {
                return Err(invalid_artifact(
                    "event counter placement requires a V6 triggered ability",
                ));
            }
        }
        Operation::ModifyBoundEntryObject { modifier } => {
            if version < 6
                || !matches!(ability.kind, AbilityKind::Triggered { .. })
                || !targets.is_empty()
                || !modifier.is_valid()
            {
                return Err(invalid_artifact(
                    "bound entry object modifier requires an untargeted V6 triggered ability",
                ));
            }
        }
        Operation::ModifyBoundAttackerDynamic { keywords, .. } => {
            if version < 6
                || !matches!(ability.kind, AbilityKind::Triggered { .. })
                || !targets.is_empty()
                || !super::modifiers::keywords_unique(keywords)
            {
                return Err(invalid_artifact(
                    "dynamic bound attacker modifier requires an untargeted V6 triggered ability",
                ));
            }
        }
        Operation::ModifySource { modifier } => {
            let untargeted = targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }));
            let targeted_return = version >= 6
                && stack_activation(&ability.kind)
                && admits_return_then_indestructible(targets, instructions);
            if !modifier.is_valid()
                || (version < 6 && !modifier.granted_abilities.is_empty())
                || !(untargeted || targeted_return)
            {
                return Err(invalid_artifact(
                    "fixed source modifier lacks a supported source frame",
                ));
            }
        }
        _ => {}
    }
    Ok(())
}

pub(super) fn optional_body_has_target(body: &[Operation]) -> bool {
    body.first().is_some_and(|op| match op {
        Operation::Sequence { body: seq } => {
            seq.iter().any(|child| !child.target_slots().is_empty())
        }
        other => !other.target_slots().is_empty(),
    })
}

pub(super) fn admits_return_then_indestructible(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    let controlled_human = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        subtypes_any: vec![String::from("human")],
        ..ObjectPredicate::default()
    };
    matches!(targets, [TargetRequirement::Object { predicate }] if predicate == &controlled_human)
        && matches!(instructions,
            [Operation::ReturnToHand { target: 0 }, Operation::ModifySource { modifier }]
                if modifier.power == 0 && modifier.toughness == 0
                    && modifier.keywords == [Keyword::Indestructible])
}

pub(super) fn validate_target_use(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    uses_target: bool,
) -> Result<(), Error> {
    let aura_target = matches!(ability.kind, AbilityKind::Spell)
        && targets.len() == 1
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(|card| card.aura_enchant.is_some());
    if !targets.is_empty() && !uses_target && !aura_target {
        return Err(invalid_artifact(format!(
            "ability {} declares an unused target",
            ability.id
        )));
    }
    Ok(())
}
