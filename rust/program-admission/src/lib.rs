//! Checked ability-body admission over `np-program-ir`, `np-program-mechanics`,
//! and `np-program-admission-ops`.
//!
//! This crate owns ability header, behavior, target, amount/damage, ordered-leaf,
//! optional-occurrence, and selected-player admission checks without depending on
//! `np-card-program`, pack verification, or live game execution.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

mod amounts_and_damage;
pub use amounts_and_damage::is_hand_channel_damage_x;
mod behavior;
mod selected_players;
mod header;
mod ordered_leaves;
mod optional_occurrences;
mod targets;
pub use targets::operation_target_is_supported;

pub use np_program_admission_ops::{
    cycle_breakers, invalid_artifact, predicates, preparation, reanimated_forms,
    result_operands, AdmissionCatalog, MechanicsCatalog,
};

/// Host-supplied version-envelope and token checks still owned by `np-card-program`.
///
/// Implemented by `np_card_program::artifacts::Catalog`.
pub trait AdmissionHost: AdmissionCatalog {
    fn operation_requires_v4(&self, operation: &Operation) -> bool;
    fn operation_requires_v5(&self, operation: &Operation) -> bool;
    fn operation_requires_v6(&self, operation: &Operation) -> bool;
    fn validate_token_for_pack(
        &self,
        token: &np_program_mechanics::artifacts::TokenDefinition,
        version: u16,
    ) -> bool;
}
pub use np_program_admission_ops::{
    exact_player_draw_loss_and_counter, is_attached_creature_damage_binding,
    is_fixed_discard_x_activation,
};

use np_program_mechanics::vocabulary::{activation::stack_activation, keywords as modifiers, zone_results};
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, ModeDefinition, Operation,
    RecipientRef, TargetRequirement, TriggerEvent,
};
use np_program_mechanics::vocabulary::dungeon::DungeonRoomRef;
use np_program_mechanics::artifacts::effect_operands::{
    CanonicalEffect, normalize_with_controller_damage_authority,
};
use np_program_mechanics::artifacts::instruction_path::{InstructionPath, visit_instruction_paths};
use np_game_types::error::Error;
use amounts_and_damage::validate_target_reference;
use behavior::validate_target_use;
use header::{enclosing_choose_option_target, validate_header, validate_root};
pub use ordered_leaves::is_named_hand_cast_win;
use ordered_leaves::validate_ordered_leaf;
use predicates::{is_resolving_kind, is_self_tap, is_spell_or_triggered};

#[cfg(test)]
use np_program_mechanics::event_spec as events;
#[cfg(test)]
use np_program_mechanics::artifacts::{
    ActivationResult, ActivationTiming, ControllerRelation, CounterKind, Keyword,
    ObjectPredicate,
};
#[cfg(test)]
use np_program_mechanics::artifacts::library::LibraryInstruction;
#[cfg(test)]
use np_program_mechanics::artifacts::quantity::BoundAmountRef;
#[cfg(test)]
use np_game_types::object::Zone;
#[cfg(test)]
use predicates::subtype_only_selection_v6;
#[cfg(test)]
use targets::operation_target_is_supported;

pub struct AdmittedInstruction {
    pub path: InstructionPath,
    pub operand: CanonicalEffect,
}

#[derive(Debug)]
pub struct AdmissionFailure {
    pub path: Option<InstructionPath>,
    pub error: Error,
}

impl AdmissionFailure {
    fn body(error: Error) -> Self {
        Self { path: None, error }
    }

    fn instruction(path: &InstructionPath, error: Error) -> Self {
        Self {
            path: Some(path.clone()),
            error,
        }
    }
}

pub fn validate_ability_operations<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    admit_ability_body(catalog, ability, None).map_err(first_failure)?;
    for mode in &ability.modes {
        admit_ability_body(catalog, ability, Some(mode)).map_err(first_failure)?;
    }
    Ok(())
}

fn first_failure(failures: Vec<AdmissionFailure>) -> Error {
    failures
        .into_iter()
        .next()
        .map(|failure| failure.error)
        .unwrap_or_else(|| invalid_artifact("ability admission failed without a diagnostic"))
}

fn is_landfall_ordinal_ladder(ability: &AbilityDefinition, root: &Operation) -> bool {
    use np_program_mechanics::artifacts::{CardType, ControllerRelation, ManaColor, ObjectPredicate};
    use np_program_mechanics::artifacts::instruction::ManaRetention;
    use np_program_mechanics::artifacts::instruction_path::EffectCondition;
    use np_program_mechanics::artifacts::quantity::{AmountExpr, PublicCondition};
    use np_game_types::object::Zone;

    fn branches(operation: &Operation, expected: u32) -> Option<(&[Operation], &[Operation])> {
        let Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::AbilityResolutionOrdinal { ordinal }),
            then_body,
            else_body,
        } = operation else {
            return None;
        };
        (*ordinal == expected).then_some((then_body, else_body))
    }

    if !predicates::is_controlled_land_entry(&ability.kind)
        || ability.has_mode_shape()
        || ability.costs.is_some()
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.instructions.as_slice() != std::slice::from_ref(root)
    {
        return false;
    }
    let Some(([Operation::GainLife { amount: 4 }], [second])) = branches(root, 1) else {
        return false;
    };
    let Some((mana, [third])) = branches(second, 2) else {
        return false;
    };
    let Some(([Operation::DamageBatch { batch }], [])) = branches(third, 3) else {
        return false;
    };
    let colors = [ManaColor::White, ManaColor::Blue, ManaColor::Red, ManaColor::Green];
    let planeswalkers = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_all: vec![CardType::Planeswalker],
        ..ObjectPredicate::default()
    };
    mana.len() == colors.len()
        && mana.iter().zip(colors).all(|(operation, expected)| matches!(operation,
            Operation::AddMana {
                color, amount: AmountExpr::Fixed(1), retain_until: ManaRetention::EndOfStep,
                spend_restriction: None, recipient: None,
            } if *color == expected))
        && batch.amount == AmountExpr::Fixed(4)
        && matches!(batch.recipients.as_slice(),
            [RecipientRef::Opponents, RecipientRef::Battlefield { predicate }] if *predicate == planeswalkers)
}

/// Catalog invokes this once per admitted body (or selected-mode definition).
/// Source schema and cross-definition references are already registered.
pub fn admit_ability_body<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    mode: Option<&ModeDefinition>,
) -> Result<Vec<AdmittedInstruction>, Vec<AdmissionFailure>> {
    if let Some(subscription) = np_program_mechanics::vocabulary::optional_result::result_limit(ability)
        && (catalog.schema_version() < 6 || mode.is_some()
            || !np_program_mechanics::vocabulary::optional_result::valid_event_result(ability, subscription))
    {
        return Err(vec![AdmissionFailure::body(invalid_artifact(
            "once-per-turn optional result requires one exact counter or life receipt and body",
        ))]);
    }
    if let AbilityKind::AwakenedSpell { normal_ability, .. } = &ability.kind {
        let fail = || vec![AdmissionFailure::body(invalid_artifact("Awaken body differs from its ordinary spell"))];
        if catalog.schema_version() < 6 || mode.is_some() {
            return Err(fail());
        }
        let normal = catalog.ability(normal_ability).ok_or_else(fail)?;
        if !np_program_mechanics::artifacts::awaken::validates_pair(normal, ability)
            || !catalog.card_for_ability(&ability.id).is_some_and(|card| {
                card.abilities.iter().any(|p| p.id == ability.id)
                    && card.abilities.iter().any(|p| p.id == normal.id)
            })
        {
            return Err(fail());
        }
        let mut admitted = admit_ability_body(catalog, normal, None)?;
        for (index, operation) in ability.instructions.iter().enumerate().skip(normal.instructions.len()) {
            let path = InstructionPath::flat(index).ok_or_else(fail)?;
            catalog.validate_operation(operation).map_err(|error| vec![AdmissionFailure::instruction(&path, error)])?;
            let operand = normalize_with_controller_damage_authority(operation.clone(), false, |op| catalog.validate_operation(op))
                .map_err(|error| vec![AdmissionFailure::instruction(&path, error)])?;
            admitted.push(AdmittedInstruction { path, operand });
        }
        return Ok(admitted);
    }
    let (targets, instructions, target_groups) = match mode {
        Some(mode) => (
            mode.targets.as_slice(),
            mode.instructions.as_slice(),
            mode.target_groups.as_slice(),
        ),
        None => (
            ability.targets.as_slice(),
            ability.instructions.as_slice(),
            ability.target_groups.as_slice(),
        ),
    };
    validate_header(catalog, ability, targets, instructions, target_groups)
        .map_err(|error| vec![AdmissionFailure::body(error)])?;
    let mut target_used = false;
    let mut result = Vec::new();
    let mut failures = Vec::new();
    let topology = visit_instruction_paths(instructions, |path, operation| {
        let checked = (|| {
            if matches!(operation, Operation::ReturnGraveyardAuraAttached { .. })
                && (mode.is_some() || path.children().len() != 1
                    || !matches!(instructions, [Operation::OptionalControlled { optional }]
                        if optional.body == std::slice::from_ref(operation)))
            {
                return Err(invalid_artifact("graveyard Aura return needs its exact controller's optional child"));
            }
            if matches!(operation, Operation::WinOnAttackTotals)
                && (mode.is_some() || !path.children().is_empty()
                    || !np_program_mechanics::vocabulary::attack_milestone::valid(catalog, ability))
            {
                return Err(invalid_artifact("attack win needs its exact source attack trigger"));
            }
            if matches!(operation, Operation::SolveCase)
                && (mode.is_some() || !path.children().is_empty()
                    || !np_program_mechanics::vocabulary::cases::valid_solve_ability(catalog, ability))
            {
                return Err(invalid_artifact("Case solve requires its exact own-end-step trigger"));
            }
            if let Operation::DrawFromResult { result } = operation
                && (mode.is_some() || !path.children().is_empty()
                    || !np_program_mechanics::vocabulary::result_draws::valid(catalog, ability, *result))
            {
                return Err(invalid_artifact("draw result requires its exact source and complete body"));
            }
            if matches!(operation, Operation::FlipSourcePermanent) {
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::artifacts::{CardLayout, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, InterveningCondition, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;

                let front = catalog.card_for_ability(&ability.id).is_some_and(|card| {
                    card.layout == CardLayout::Flip && card.secondary_face.is_some()
                        && card.abilities.iter().any(|front| front.id == ability.id)
                });
                let step = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub)
                } if sub.source == SourceRoster::Battlefield && sub.limit.is_none()
                    && sub.cardinality == Cardinality::EachMember
                    && matches!(sub.intervening, Some(InterveningCondition::SourceCounterAtLeast {
                        minimum: 1.., ..
                    }))
                    && sub.timing == (Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    }));
                if !front || !step || catalog.schema_version() < 6 || mode.is_some()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || path.children().len() != 1
                    || !matches!(instructions, [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller && optional.body == [Operation::FlipSourcePermanent])
                {
                    return Err(invalid_artifact("self-flip requires a front-face end-step may with a source counter condition"));
                }
            }
            if let Operation::ModifySourceSubtypes { subtypes, modifier } = operation {
                use np_program_mechanics::artifacts::{ControllerRelation, CounterKind, Keyword, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                use np_program_mechanics::layer_spec::Modifier;
                use np_game_types::object::Zone;
                let dragon = |predicate: &np_program_mechanics::artifacts::ObjectPredicate| {
                    [vec!["dragon".to_owned()], vec![]].into_iter().any(|types_any| {
                        let types_all = if types_any.is_empty() { vec!["dragon".to_owned()] } else { vec![] };
                        predicate == &np_program_mechanics::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                            subtypes_any: types_any, subtypes_all: types_all, ..Default::default()
                        }
                    })
                };
                let exact_trigger = match &ability.kind {
                    AbilityKind::Triggered { event: TriggerEvent::EnteredBattlefield { predicate } } =>
                        dragon(predicate),
                    AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } =>
                        sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                                token: None, mana_value_at_most: None, equipped: None,
                            } if dragon(predicate)),
                    _ => false,
                };
                if !exact_trigger || subtypes != &["dragon"]
                    || *modifier != Some(Modifier { keywords: vec![Keyword::Flying], ..Default::default() })
                    || catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || mode.is_some()
                    || !matches!(instructions, [
                        Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }, second
                    ] if second == operation)
                {
                    return Err(invalid_artifact("source subtype and keyword gain require the exact Dragon entry and counter prefix"));
                }
                catalog.validate_operation(operation)?;
            }
            if let Operation::CreateTokenCopyBatch { subjects } = operation {
                use np_program_mechanics::artifacts::instruction::TokenCopyBatchSubjects;
                let correct_frame = match subjects {
                    TokenCopyBatchSubjects::CreatureTokens => matches!(&ability.kind,
                        AbilityKind::Activated { activation }
                            if stack_activation(&ability.kind)
                                && activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController),
                    TokenCopyBatchSubjects::ControlledArtifactCreatures => matches!(&ability.kind,
                        AbilityKind::OverloadedSpell { .. })
                        && catalog.face_for_ability(&ability.id).and_then(|face| face.spell_ability())
                            .is_some_and(|spell| {
                                use np_program_mechanics::artifacts::{CardType, ControllerRelation, TargetRequirement};
                                use np_program_mechanics::artifacts::instruction::CopySpecOrigin;
                                use np_game_types::object::Zone;
                                matches!(spell.targets.as_slice(), [TargetRequirement::Object { predicate }]
                                    if predicate == &np_program_mechanics::artifacts::ObjectPredicate {
                                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                                        types_all: predicate.types_all.clone(),
                                        ..Default::default()
                                    } && matches!(predicate.types_all.as_slice(),
                                        [CardType::Artifact, CardType::Creature] | [CardType::Creature, CardType::Artifact]))
                                    && spell.target_groups.is_empty() && !spell.has_mode_shape()
                                    && matches!(spell.instructions.as_slice(), [Operation::CreateTokenCopy {
                                        target: 0, amount: np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(1),
                                        recipient: None, tapped: false, attacking: false, cleanup: None,
                                        origin: CopySpecOrigin::Target, copy_exception: None, temporary_keywords,
                                        keyword_duration: None,
                                    }] if temporary_keywords.is_empty())
                            }),
                    TokenCopyBatchSubjects::Tokens | TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary
                    | TokenCopyBatchSubjects::AnnouncedOpposingCreatures
                    | TokenCopyBatchSubjects::TargetPlayerCreatures
                    | TokenCopyBatchSubjects::AnnouncedControlledHastyCopies
                    | TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies
                    | TokenCopyBatchSubjects::AnnouncedPermanentMulticopies => matches!(ability.kind, AbilityKind::Spell),
                };
                let correct_targets = if let Some(group) = subjects.announced_group() {
                    targets.is_empty() && target_groups == [group]
                } else if *subjects == TokenCopyBatchSubjects::TargetPlayerCreatures {
                    targets == [np_program_mechanics::artifacts::TargetRequirement::Player] && target_groups.is_empty()
                } else {
                    targets.is_empty() && target_groups.is_empty()
                };
                if !correct_frame || !correct_targets || !subjects.accepts_copy_batch_cost(ability.costs.as_ref())
                    || catalog.schema_version() < 6 || !path.children().is_empty()
                    || mode.is_some() || instructions.len() != 1
                {
                    return Err(invalid_artifact("controlled token copies require their exact untargeted resolution frame"));
                }
            }
            if matches!(operation, Operation::AnnouncedXTokenThreshold { .. })
                && (catalog.schema_version() != 6 || !path.children().is_empty() || mode.is_some()
                    || !targets.is_empty() || !target_groups.is_empty() || instructions != std::slice::from_ref(operation)
                    || !matches!(ability.kind, AbilityKind::Spell)
                    || !ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0))
            {
                return Err(invalid_artifact("token threshold requires its own untargeted announced-X spell"));
            }
            if matches!(operation, Operation::EntryXTokenCohort { .. }) {
                use np_program_mechanics::artifacts::TriggerEvent;
                if catalog.schema_version() < 6 || !path.children().is_empty() || mode.is_some()
                    || !targets.is_empty() || !target_groups.is_empty() || ability.costs.is_some()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                    || !catalog.face_for_ability(&ability.id).and_then(|face| face.spell_ability())
                        .and_then(|spell| spell.costs.as_ref()).is_some_and(|cost| cost.x_units > 0)
                {
                    return Err(invalid_artifact("entry-X token cohort requires its own announced-X spell and self-entry"));
                }
                catalog.validate_operation(operation)?;
            }
            if matches!(operation, Operation::Discover { .. }
                | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. })
                && (mode.is_some() || !(path.children().is_empty() && ability.is_terminal_discover(path.root())
                    || catalog.schema_version() == 6
                        && matches!(path.children(), [child]
                            if child.branch == np_program_mechanics::artifacts::instruction_path::InstructionBranch::Optional
                                && child.slot == 0)
                        && ability.terminal_optional_death_discover(path.root()) == Some(operation)))
            {
                return Err(invalid_artifact("Discover requires an exact terminal nonmodal resolving instruction"));
            }
            if matches!(operation, Operation::Incubate { .. }) && !targets.is_empty()
                && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_some() || !path.children().is_empty() || !target_groups.is_empty()
                    || !match targets {
                        [np_program_mechanics::artifacts::TargetRequirement::Creature] => true,
                        [np_program_mechanics::artifacts::TargetRequirement::Object { predicate }] =>
                            predicate.zones.as_slice() == [np_game_types::object::Zone::Battlefield]
                            && (predicate.types_all.contains(&np_program_mechanics::artifacts::CardType::Creature)
                                || predicate.types_any.as_slice() == [np_program_mechanics::artifacts::CardType::Creature]),
                        _ => false,
                    }
                    || !matches!(instructions, [Operation::Exile { target: 0 }, current] if current == operation))
            {
                return Err(invalid_artifact("targeted incubate requires its adjacent creature exile"));
            }
            if matches!(operation, Operation::DoubleControllerCounters)
                && (catalog.schema_version() < 6 || !stack_activation(&ability.kind)
                    || mode.is_none() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation))
            {
                return Err(invalid_artifact("controller counter doubling requires one untargeted activation mode"));
            }
            if matches!(operation, Operation::IncrementTargetCounterKinds { .. }) {
                use np_program_mechanics::artifacts::TargetRequirement;
                let exact_activation = matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == np_program_mechanics::artifacts::ActivationResult::Stack
                        && activation.timing == np_program_mechanics::artifacts::ActivationTiming::Sorcery
                        && activation.cost.tap_source && activation.cost.mana.generic == 0
                        && activation.cost.mana.colored == [0; 6]);
                if catalog.schema_version() < 6
                    || !(matches!(ability.kind, AbilityKind::Triggered { .. }) || exact_activation)
                    || !matches!(targets, [TargetRequirement::PermanentOrPlayer])
                    || !path.children().is_empty() || mode.is_some()
                    || !target_groups.is_empty() || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("counter-kind increment requires one declared permanent or player"));
                }
                catalog.validate_operation(operation)?;
            }
            if let Operation::AddEventPlusOneCounters { amount } = operation {
                use np_program_mechanics::artifacts::{DamageRecipientFilter, DamageSourceRelation, TriggerEvent};
                use np_program_mechanics::artifacts::instruction::EventPlusOneCounterAmount;
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Timing};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("event counter quantity requires its exact triggered ability"));
                };
                let bound = match amount {
                    EventPlusOneCounterAmount::CombatDamage => matches!(event, TriggerEvent::DamageDealtFiltered {
                        filter, batch: false, limit: None, intervening: None,
                    } if filter.source_relation == DamageSourceRelation::ControlledBySourceController
                        && filter.combat_only == Some(true) && filter.recipient == DamageRecipientFilter::Player),
                    EventPlusOneCounterAmount::DamagedPlayerLands => matches!(event, TriggerEvent::DamageDealtFiltered {
                        filter, batch: false, limit: None, intervening: None,
                    } if *filter == (np_program_mechanics::artifacts::DamageDealtFilter {
                        source_relation: DamageSourceRelation::Source, combat_only: Some(true),
                        recipient: DamageRecipientFilter::Player, ..Default::default()
                    })),
                    EventPlusOneCounterAmount::CastSpellColors => matches!(event, TriggerEvent::Subscription(sub)
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && sub.timing == Timing::any_spell_cast_by_controller()),
                    EventPlusOneCounterAmount::ExistingOnAttachedAttacker => matches!(event.subscriptions(),
                        [subscription] if subscription.source == SourceRoster::Battlefield
                            && subscription.cardinality == Cardinality::EachMember
                            && subscription.limit.is_none() && subscription.intervening.is_none()
                            && matches!(subscription.timing, Timing::Attack { subject: AttackSubject::AttachedCreature })),
                };
                if catalog.schema_version() < 6 || !bound || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty() || mode.is_some()
                    || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("event counter quantity lost its original observer and subject"));
                }
            }
            if matches!(operation, Operation::ChooseTurnMana { .. })
                && (!path.children().is_empty() || mode.is_some() || instructions.len() != 1)
            {
                return Err(invalid_artifact("retained mana requires a standalone trigger"));
            }
            if catalog.schema_version() < 4 && catalog.operation_requires_v4(operation) {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 4",
                ));
            }
            let targeted_prohibitions = || {
                matches!(ability.kind, AbilityKind::Spell)
                    && matches!(targets, [TargetRequirement::AnyTarget | TargetRequirement::PlayerOrPlaneswalker])
                    && matches!(instructions, [
                        Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only: false },
                        Operation::ProhibitPreventionUntilEndOfTurn,
                        Operation::Damage { target: 0, amount: 1.. },
                    ])
                    && path.children().is_empty()
            };
            if let Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only } = operation {
                let valid = if *opponents_only {
                    let selected_spell_mode = mode.is_some() && matches!(ability.kind, AbilityKind::Spell)
                        && !ability.allow_repeat_modes && ability.has_mode_shape();
                    (selected_spell_mode || (mode.is_none() && stack_activation(&ability.kind)))
                        && targets.is_empty() && path.children().is_empty()
                        && instructions == std::slice::from_ref(operation)
                } else {
                    mode.is_none() && path.root() == 0 && targeted_prohibitions()
                };
                if catalog.schema_version() < 6 || !target_groups.is_empty() || !valid {
                    return Err(invalid_artifact("life gain prohibition lacks its all-player spell or opponent activation"));
                }
            }
            if matches!(operation, Operation::DoubleTargetPowerAnnouncedX)
                && (catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape()
                    || targets != [TargetRequirement::Creature] || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || ability.costs.as_ref() != Some(&np_program_mechanics::artifacts::CostSpec {
                        x_units: 2, ..Default::default()
                    }))
            {
                return Err(invalid_artifact("repeated power doubling requires an exact twice-X creature spell"));
            }
            if let Operation::ChooseCardsApnap { selection } = operation
                && selection.is_announced_x_damage_target_discard()
                && (mode.is_some() || path.root() != 1 || !path.children().is_empty())
            {
                return Err(invalid_artifact("announced damage discard must follow damage in the main spell body"));
            }
            let announced_creature_cohort_damage = || {
                use np_program_mechanics::artifacts::instruction::CreatureDamageCohort;
                catalog.schema_version() == 6 && mode.is_none() && path.children().is_empty()
                    && matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
                    && targets == [TargetRequirement::Creature] && target_groups.is_empty()
                    && ability.costs.as_ref() == Some(&np_program_mechanics::artifacts::CostSpec {
                        x_units: 1, ..Default::default()
                    })
                    && matches!(instructions,
                        [Operation::AnnouncedXCreatureCohortDamage { cohort: CreatureDamageCohort::SharesColorWithLifeGain }]
                        | [Operation::ProhibitPreventionUntilEndOfTurn,
                            Operation::AnnouncedXCreatureCohortDamage { cohort: CreatureDamageCohort::SameControllerForOne }])
            };
            if matches!(operation, Operation::AnnouncedXCreatureCohortDamage { .. })
                && !announced_creature_cohort_damage()
            {
                return Err(invalid_artifact("creature cohort damage requires its exact announced X spell"));
            }
            if matches!(operation, Operation::ProhibitPreventionUntilEndOfTurn) {
                use np_program_mechanics::artifacts::instruction_path::{EffectCondition, InstructionBranch};
                use np_program_mechanics::artifacts::quantity::PublicCondition;

                let standalone = path.children().is_empty() && instructions.len() == 1
                    && targets.is_empty();
                let guarded_damage = targets == [TargetRequirement::AnyTarget]
                    && path.root() == 0
                    && matches!(path.children(), [child]
                        if child.branch == InstructionBranch::Then && child.slot == 0)
                    && matches!(instructions, [
                        Operation::Conditional {
                            condition: EffectCondition::PublicCondition(PublicCondition::ControllerCreatureNumericExists { .. }),
                            then_body, else_body,
                        },
                        Operation::Damage { target: 0, amount: 1.. },
                    ] if then_body.as_slice() == std::slice::from_ref(operation) && else_body.is_empty());
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_some() || !target_groups.is_empty()
                    || !(standalone || guarded_damage || announced_creature_cohort_damage()
                        || (path.root() == 1 && targeted_prohibitions()))
                {
                    return Err(invalid_artifact("turn prevention prohibition lacks its spell frame"));
                }
            }
            if let Operation::ProhibitNextUntapEventObject {
                source: np_program_mechanics::artifacts::instruction::EventObjectRef::AttackingSource, steps,
            } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
                let self_attack = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked | TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack { subject: AttackSubject::Source },
                        cardinality: Cardinality::EachMember,
                        limit: None, intervening: None,
                    })
                });
                if catalog.schema_version() < 6 || !self_attack || *steps != 1
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || instructions.len() != 1 || !path.children().is_empty()
                {
                    return Err(invalid_artifact("source untap prohibition requires a single self attack"));
                }
            }
            if let Operation::AdjustTimeCountersAcrossZones { amount, .. } = operation
                && (catalog.schema_version() < 6 || *amount != 2 || mode.is_none()
                    || !matches!(ability.kind, AbilityKind::Spell) || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty() || instructions.len() != 1)
            {
                return Err(invalid_artifact("global time-counter changes need their exact untargeted spell mode"));
            }
            if matches!(operation, Operation::TimeTravel)
                && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || !(matches!(&ability.kind, AbilityKind::Spell | AbilityKind::Triggered { .. })
                        || matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.result == np_program_mechanics::artifacts::ActivationResult::Stack)))
            {
                return Err(invalid_artifact("time travel requires a root untargeted resolving instruction"));
            }
            if matches!(operation, Operation::ProliferateForCreatureArrivals)
                && !(catalog.schema_version() >= 6 && matches!(&ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.result == np_program_mechanics::artifacts::ActivationResult::Stack)
                    && mode.is_none() && targets.is_empty() && target_groups.is_empty()
                    && instructions.len() == 1 && path.children().is_empty())
            {
                return Err(invalid_artifact("Repeated proliferate needs one untargeted stack activation"));
            }
            if matches!(operation, Operation::ProliferateThenPhaseOut)
                && !(catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
                    && mode.is_none() && targets.is_empty() && target_groups.is_empty()
                    && instructions.len() == 1 && path.children().is_empty())
            {
                return Err(invalid_artifact("controlled phase-out needs one untargeted proliferate spell"));
            }
            if let Operation::ChooseManaAmount { amount, .. } = operation {
                use np_program_mechanics::artifacts::quantity::AmountExpr;
                let scope = match amount {
                    AmountExpr::PublicQuery { .. } => matches!(ability.kind, AbilityKind::Triggered { .. }),
                    AmountExpr::Fixed(2) =>
                        amounts_and_damage::dragon_loyalty_mana(ability, instructions, operation),
                    _ => matches!(ability.kind, AbilityKind::Spell),
                };
                if !scope || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || !path.children().is_empty()
                {
                    return Err(invalid_artifact("variable mana needs its untargeted resolving frame"));
                }
            }
            if let Operation::ChooseCardsApnap { selection } = operation {
                use np_program_mechanics::artifacts::ApnapAction;
                if matches!(selection.action, ApnapAction::DiscardOrLoseLife { .. } | ApnapAction::SacrificeOrLoseFour) {
                    use np_program_mechanics::event_spec::Timing;
                    use np_game_types::turn::Step;
                    let AbilityKind::Triggered { event } = &ability.kind else {
                        return Err(invalid_artifact("object payment requires a triggered choice"));
                    };
                    let subs = event.subscriptions();
                    let timing_ok = match (selection.action, event, subs) {
                        (ApnapAction::DiscardOrLoseLife { loss: 5 },
                            np_program_mechanics::artifacts::TriggerEvent::SpellCast { predicate }, _) => {
                            use np_program_mechanics::artifacts::{ControllerRelation, ObjectPredicate};
                            use np_game_types::object::Zone;
                            catalog.schema_version() >= 6
                                && mode.is_none() && path.children().is_empty()
                                && instructions.len() == 1
                                && predicate == &ObjectPredicate {
                                    zones: vec![Zone::Stack],
                                    controller: ControllerRelation::Opponent,
                                    ..ObjectPredicate::default()
                                }
                        }
                        (action, _, [sub]) => matches!(
                            (action, &sub.timing),
                            (ApnapAction::DiscardOrLoseLife { loss: 5 }, Timing::SpellCast { .. })
                                | (ApnapAction::DiscardOrLoseLife { loss: 3 | 6 }, Timing::Step { step: Step::Upkeep, .. })
                                | (ApnapAction::SacrificeOrLoseFour, Timing::Step { step: Step::End, .. })
                        ),
                        _ => false,
                    };
                    if !timing_ok || !targets.is_empty() || !target_groups.is_empty() {
                        return Err(invalid_artifact("object payment lacks its occurrence binding"));
                    }
                    selection.validate()?;
                }
            }
            if let Operation::GiveControl {
                recipient: np_program_mechanics::artifacts::RecipientRef::UniquePlayerMaximum { metric }, ..
            } = operation {
                use np_program_mechanics::artifacts::{TriggerEvent, quantity::PublicCondition, trigger::PlayerRelation};
                use np_program_mechanics::event_spec::{InterveningCondition, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                if !targets.is_empty() || !target_groups.is_empty() || instructions.len() != 1
                    || !path.children().is_empty() || !ability.modes.is_empty()
                    || !matches!(&ability.kind, np_program_mechanics::artifacts::AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub)
                    } if sub.source == SourceRoster::Battlefield && sub.limit.is_none()
                        && matches!(sub.timing, Timing::Step {
                            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                        })
                        && matches!(&sub.intervening, Some(InterveningCondition::Public {
                            condition: PublicCondition::UniquePlayerMaximum { metric: guard }
                        }) if guard == metric))
                {
                    return Err(invalid_artifact("unique control recipient needs matching controller upkeep guard"));
                }
            }
            let targets = if let Operation::PlaceSourceDepartureCounters { target, death_only } = operation {
                use np_program_mechanics::artifacts::action_targets::TargetCount;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                let expected = if *death_only { ZoneTiming::Dies } else { ZoneTiming::Leave };
                let valid_trigger = matches!(&ability.kind, AbilityKind::Triggered {
                    event: np_program_mechanics::artifacts::TriggerEvent::Subscription(sub)
                } if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none()
                    && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::Zone {
                        transition, subject: SubjectRelation::Source, predicate, ..
                    } if *transition == expected && (*death_only ||
                        predicate.state_predicate.as_ref().and_then(|state| state.has_any_counter) == Some(true))));
                if !valid_trigger || *target != 0 || mode.is_some() || instructions.len() != 1
                    || !path.children().is_empty() || ability.costs.is_some()
                {
                    return Err(invalid_artifact("departure counters require a self-departure trigger"));
                }
                match (targets, target_groups) {
                    ([_], []) => targets,
                    ([], [group]) if *death_only
                        && (group.count == TargetCount::up_to(1) || group.count == TargetCount::UpTo(1))
                        && group.division.is_none() && group.division_spec.is_none() => {
                            std::slice::from_ref(&group.requirement)
                        }
                    _ => return Err(invalid_artifact("departure counters need a single creature slot")),
                }
            } else {
                targets
            };
            if matches!(operation, Operation::RemoveAllOpponentPlayerCounters)
                && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_none() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation))
            {
                return Err(invalid_artifact("opponent counter sweep requires its untargeted spell mode"));
            }
            if let Operation::ReanimateWithSubtypeEntryCounter { count, .. } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Timing};
                let qualified = match (&ability.kind, count) {
                    (AbilityKind::Spell, 2) => true,
                    (AbilityKind::Triggered { event }, 1) =>
                        matches!(event, TriggerEvent::SelfAttacked)
                            || matches!(event.subscriptions(), [subscription]
                                if subscription.source == SourceRoster::Battlefield
                                    && subscription.cardinality == Cardinality::EachMember
                                    && subscription.limit.is_none() && subscription.intervening.is_none()
                                    && matches!(subscription.timing, Timing::Attack { subject: AttackSubject::Source })),
                    _ => false,
                };
                if catalog.schema_version() < 6 || !qualified || !path.children().is_empty()
                    || targets.len() != 1 || !target_groups.is_empty() || mode.is_some()
                    || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("subtype entry counters require their exact reanimation source"));
                }
            }
            if matches!(operation, Operation::GiveOtherControlledPermanents)
                && (catalog.schema_version() < 6 || !path.children().is_empty()
                    || targets != [np_program_mechanics::artifacts::TargetRequirement::OpponentPlayer]
                    || !target_groups.is_empty() || mode.is_some() || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    }))
            {
                return Err(invalid_artifact("group transfer requires its exact original self-entry and opponent target"));
            }
            if matches!(operation, Operation::ExileOwnGraveyardPermanentForPlay)
                && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                    || !target_groups.is_empty()
                    || !matches!(targets, [target] if target.is_own_graveyard_permanent_card())
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield,
                    }))
            {
                return Err(invalid_artifact("graveyard play exile requires its exact self-entry target"));
            }
            if matches!(operation, Operation::RestoreNontokenPermanentControlToOwners) {
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                if catalog.schema_version() < 6 || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered { event }
                        if matches!(event.subscriptions(), [subscription]
                            if subscription.source == SourceRoster::Battlefield
                                && subscription.cardinality == Cardinality::EachMember
                                && subscription.limit.is_none() && subscription.intervening.is_none()
                                && matches!(subscription.timing, Timing::Step {
                                    step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                                    only_first_postcombat_main: false,
                                })))
                {
                    return Err(invalid_artifact("nontoken owner restoration needs each actual end step"));
                }
            }
            if matches!(operation, Operation::RestoreCreatureControlToOwners)
                && (!path.children().is_empty() || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || instructions.len() != 1
                    || !(matches!(ability.kind, AbilityKind::Triggered { .. }) || stack_activation(&ability.kind)))
            {
                return Err(invalid_artifact("restore creature control requires one untargeted trigger or activation"));
            }
            if let Operation::ChooseCardsApnap { selection } = operation
                && selection.players == (RecipientRef::AnnouncedTarget { slot: 0 })
                && matches!(selection.action,
                    np_program_mechanics::artifacts::ApnapAction::SacrificeGreatestManaValue
                    | np_program_mechanics::artifacts::ApnapAction::SacrificeGreatestPowerGainLife)
            {
                use np_program_mechanics::artifacts::ApnapAction;
                let target_ok = match selection.action {
                    ApnapAction::SacrificeGreatestManaValue => mode.is_some()
                        && targets == [TargetRequirement::OpponentPlayer],
                    ApnapAction::SacrificeGreatestPowerGainLife => mode.is_none()
                        && targets == [TargetRequirement::Player],
                    _ => false,
                };
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || !target_ok || !target_groups.is_empty() || !path.children().is_empty()
                    || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("targeted ranked sacrifice requires its exact spell recipient"));
                }
            }
            if let Operation::DiscardHands {
                players: players @ (RecipientRef::ContextPlayer | RecipientRef::DeclaredAttack),
                random_count,
            } = operation {
                use np_program_mechanics::artifacts::{TriggerEvent, trigger::PlayerRelation};
                use np_program_mechanics::event_spec::{DamageRecipientKind, SelfCombatDamageRecipient, StepPlayer, Timing};
                let occurrence = match (players, random_count, &ability.kind) {
                    (RecipientRef::ContextPlayer, Some(1), AbilityKind::Triggered { event })
                        => matches!(event, TriggerEvent::Subscription(sub) if matches!(sub.timing,
                            Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, .. }
                            | Timing::SelfDamageDealt { recipient: DamageRecipientKind::Player, .. }
                            | Timing::Step { step: np_game_types::turn::Step::Upkeep,
                                player: StepPlayer::Controller(PlayerRelation::Any), .. })),
                    (RecipientRef::ContextPlayer, None, AbilityKind::Triggered { event })
                        => matches!(event, TriggerEvent::Subscription(sub) if matches!(sub.timing,
                            Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only: true }
                            | Timing::SelfDamageDealt { recipient: DamageRecipientKind::Player, opponents_only: true, .. })),
                    (RecipientRef::DeclaredAttack, Some(1), AbilityKind::Triggered { event })
                        => matches!(event, TriggerEvent::Subscription(sub) if matches!(sub.timing,
                            Timing::BecomesBlocked { .. }
                            | Timing::Block { subject: np_program_mechanics::event_spec::BlockSubject::SourceBecomesBlocked })),
                    _ => false,
                };
                if !occurrence || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || instructions.len() != 1 || !path.children().is_empty()
                {
                    return Err(invalid_artifact("event discard needs its exact damage, upkeep or blocking occurrence"));
                }
            }
            if matches!(operation, Operation::DiscardRandomAmount { .. })
                && (!(matches!(ability.kind, AbilityKind::Spell)
                        || (catalog.schema_version() == 6 && mode.is_none()
                            && cycle_breakers::is_fixed_discard_x_activation(
                                ability, 2, np_program_mechanics::artifacts::ManaColor::Black)))
                    || !matches!(targets, [np_program_mechanics::artifacts::TargetRequirement::Player])
                    || !target_groups.is_empty() || instructions.len() != 1 || !path.children().is_empty()
                    || !ability.costs.as_ref().is_some_and(|price| price.x_units == 1))
            {
                return Err(invalid_artifact("random discard X needs a single player and one paid X"));
            }
            if let Operation::ExileTopWithTypeRewards { rewards } = operation {
                use np_program_mechanics::artifacts::{CardType, ManaColor, trigger::PlayerRelation};
                use np_program_mechanics::event_spec::{StepPlayer, Timing};
                use np_game_types::turn::Step;
                catalog.validate_operation(operation)?;
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("exile rewards require a trigger"));
                };
                let subs = event.subscriptions();
                let first = rewards[0].token_definition().and_then(|id| catalog.token(id));
                let second = rewards[1].token_definition().and_then(|id| catalog.token(id));
                if catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                    || instructions.len() != 1 || !targets.is_empty() || !target_groups.is_empty()
                    || subs.len() != 1 || !matches!(subs[0].timing, Timing::Step {
                        step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                    })
                    || !first.is_some_and(|card| card.card_types == [CardType::Creature]
                        && card.colors == [ManaColor::Red] && card.subtypes == ["dinosaur"]
                        && card.power == Some(3) && card.toughness == Some(1)
                        && card.keywords.is_empty() && card.abilities.is_empty() && !card.legendary)
                    || !second.is_some_and(|card| card.subtypes == ["treasure"]
                        && catalog.is_exact_ability_token(card))
                {
                    return Err(invalid_artifact("exile reward definitions or upkeep binding differ"));
                }
            }
            if matches!(operation, Operation::DrawForSourceDeathCounter { .. }
                | Operation::LoseLifeForSourceDeathCounter { .. })
            {
                let exact_body = match instructions {
                    [Operation::DrawForSourceDeathCounter { .. }] => true,
                    [Operation::DrawForSourceDeathCounter { counter: draw },
                     Operation::LoseLifeForSourceDeathCounter { counter: loss }] =>
                        draw == loss && *draw == np_program_mechanics::artifacts::CounterKind::PlusOnePlusOne,
                    _ => false,
                };
                if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || ability.costs.is_some() || !exact_body
                    || !path.children().is_empty() || !predicates::is_self_death(&ability.kind)
                {
                    return Err(invalid_artifact("death counter result requires its exact untargeted self-death body"));
                }
            }
            if let Operation::CreateTokenBySourceCounterThreshold { counter, .. } = operation {
                use np_program_mechanics::artifacts::{CardType, ControllerRelation, ObjectPredicate, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                let expected = ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield], types_all: vec![CardType::Artifact],
                    controller: ControllerRelation::ContextController, ..Default::default()
                };
                if catalog.schema_version() < 6 || mode.is_some() || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty()
                    || !matches!(instructions, [Operation::AddSourceCounters { kind, count: 1 }, next]
                        if kind == counter && next == operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.intervening.is_none() && sub.limit.is_none()
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                                predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                            } if predicate == &expected))
                {
                    return Err(invalid_artifact("threshold tokens require the preceding counter and original artifact entry"));
                }
            }
            if matches!(operation, Operation::CreateTokenIfCastSpellAllColors { .. }) {
                use np_program_mechanics::artifacts::{ObjectPredicate, TriggerEvent, library::LibraryInstruction};
                let expected = ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Stack],
                    controller: np_program_mechanics::artifacts::object_predicate::ControllerRelation::ContextController,
                    minimum_color_count: Some(2), ..ObjectPredicate::default()
                };
                if mode.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty()
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::SpellCast { predicate },
                    } if *predicate == expected)
                    || !matches!(instructions, [
                        Operation::Library { instruction: LibraryInstruction::Scry { count: 1 }},
                        Operation::CreateTokenIfCastSpellAllColors { .. },
                    ])
                {
                    return Err(invalid_artifact("all-colors token requires the exact scry and cast subscription"));
                }
                catalog.validate_operation(operation)?;
            }
            if matches!(operation, Operation::RemoveAllSourceCounters { .. })
                && (!targets.is_empty() || !target_groups.is_empty()
                    || !matches!(ability.kind, AbilityKind::Triggered { .. }))
            {
                return Err(invalid_artifact("named source counter removal requires an untargeted trigger"));
            }
            if let Operation::OfferFlexibleManaPayment { then_body, .. } = operation {
                let supported = matches!(then_body.as_slice(), [Operation::Draw { amount: 1 }])
                    && targets.is_empty()
                    || matches!(then_body.as_slice(), [Operation::ModifyTarget { target: 0, modifier, condition: None }]
                        if modifier.power == 0 && modifier.toughness == 0
                            && modifier.keywords == [np_program_mechanics::artifacts::Keyword::DoubleStrike]
                            && modifier.granted_abilities.is_empty() && modifier.remove_keywords.is_empty()
                            && modifier.protection.is_empty())
                        && (matches!(targets, [TargetRequirement::Creature])
                            || matches!(targets, [TargetRequirement::Object { predicate }]
                                if predicate.zones == [np_game_types::object::Zone::Battlefield]
                                    && (predicate.types_any == [np_program_mechanics::artifacts::CardType::Creature]
                                        || predicate.types_all == [np_program_mechanics::artifacts::CardType::Creature])));
                if catalog.schema_version() < 6 || !supported
                    || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || mode.is_some() || instructions.len() != 1 || !path.children().is_empty()
                    || !target_groups.is_empty() || ability.costs.is_some()
                {
                    return Err(invalid_artifact("Flexible mana payment requires its untargeted draw or announced creature result"));
                }
            }
            if let Operation::OptionalWholeHandRedraw { plan } = operation {
                use np_program_mechanics::artifacts::{TriggerEvent, instruction::OptionalHandRedrawPlan};
                let admitted = match plan {
                    OptionalHandRedrawPlan::Table { damage_to_discarding_opponents, .. } =>
                        targets.is_empty() && (matches!(ability.kind, AbilityKind::Spell)
                            || (mode.is_none() && damage_to_discarding_opponents.is_none()
                                && matches!(&ability.kind, AbilityKind::Triggered {
                                    event: TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
                                        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
                                        timing: np_program_mechanics::event_spec::Timing::Zone {
                                            transition: np_program_mechanics::event_spec::ZoneTiming::Dies,
                                            subject: np_program_mechanics::event_spec::SubjectRelation::Source, ..
                                        },
                                        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
                                        limit: None, intervening: None,
                                    }),
                                }))),
                    OptionalHandRedrawPlan::ControllerForTargetDamage { .. } =>
                        mode.is_none() && targets == [TargetRequirement::OpponentPlayer]
                            && matches!(&ability.kind, AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                                    | TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
                                        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
                                        timing: np_program_mechanics::event_spec::Timing::Zone {
                                            transition: np_program_mechanics::event_spec::ZoneTiming::Enter,
                                            subject: np_program_mechanics::event_spec::SubjectRelation::Source, ..
                                        },
                                        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
                                        limit: None, intervening: None,
                                    }),
                            }),
                };
                if catalog.schema_version() < 6 || !path.children().is_empty()
                    || instructions != std::slice::from_ref(operation) || !target_groups.is_empty()
                    || !admitted
                {
                    return Err(invalid_artifact("Optional redraw requires its exact spell or triggered body and targets"));
                }
            }
            if matches!(operation, Operation::CumulativeUpkeepLife { .. }
                | Operation::CumulativeUpkeepObjects { .. } | Operation::CumulativeUpkeepAddMana { .. }
                | Operation::CumulativeUpkeepHybrid { .. } | Operation::CumulativeUpkeepUnits { .. }) {
                use np_program_mechanics::artifacts::{TriggerEvent, trigger::PlayerRelation};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                if mode.is_some() || instructions.len() != 1 || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty() || ability.costs.is_some()
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(subscription),
                    } if matches!(subscription.source, SourceRoster::Battlefield)
                        && subscription.cardinality == Cardinality::EachMember
                        && subscription.limit.is_none() && subscription.intervening.is_none()
                        && matches!(subscription.timing, Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }))
                {
                    return Err(invalid_artifact("cumulative upkeep requires its exact untargeted upkeep trigger"));
                }
            }
            if matches!(operation, Operation::SiegeDefeatCast)
                && (catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || !catalog.card_for_ability(&ability.id).is_some_and(|definition| {
                        np_program_mechanics::vocabulary::siege::defeat_program(definition) == Some(ability)
                            && np_program_mechanics::vocabulary::siege::back_spell(definition).is_some()
                    }))
            {
                return Err(invalid_artifact("Siege defeat requires its own front trigger and reverse spell"));
            }
            if matches!(operation, Operation::DungeonThroneOfTheDeadThree) {
                let room = np_program_mechanics::vocabulary::dungeon::THRONE_ROOM;
                if catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || ability.costs.is_some() || ability.has_mode_shape()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::DungeonRoom { room: actual }
                    } if *actual == room)
                    || !dungeon_room(catalog, room).is_some_and(|(_, exact)| exact == ability)
                {
                    return Err(invalid_artifact("Throne requires its sole registered Undercity room trigger"));
                }
            }
            if matches!(operation, Operation::DungeonRunestoneCaverns | Operation::DungeonMadWizardLair) {
                use np_program_mechanics::vocabulary::dungeon::{DungeonId, DungeonRoomRef};
                let index = if matches!(operation, Operation::DungeonRunestoneCaverns) { 5 } else { 8 };
                let room = DungeonRoomRef::new(DungeonId::MadMage, index);
                if catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::DungeonRoom { room: actual }
                    } if *actual == room)
                    || !dungeon_room(catalog, room).is_some_and(|(_, expected)| expected == ability)
                {
                    return Err(invalid_artifact("room operation requires its sole authored dungeon trigger"));
                }
                if index == 5 {
                    return Err(invalid_artifact("Runestone Caverns requires resolving paid play, land quota and repeated child actions"));
                }
            }
            amounts_and_damage::validate_mill_count_binding(operation, targets)?;
            if matches!(operation, Operation::DrawForAmount { .. }) && !path.children().is_empty() {
                return Err(invalid_artifact("targeted X draw requires a top-level spell instruction"));
            }
            if catalog.schema_version() < 6 && catalog.operation_requires_v6(operation) {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 6",
                ));
            }
            if !path.children().is_empty()
                && matches!(operation, Operation::VentureIntoDungeon | Operation::VentureIntoUndercity | Operation::TakeInitiative)
            {
                return Err(invalid_artifact(
                    "dungeon progression requires complete admission of every reachable room",
                ));
            }
            if matches!(
                operation,
                Operation::CreateTokenCopy { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::OfferFlexibleManaPayment { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ModifyTargetSubtypes { .. }
                    | Operation::ReturnLinkedExiled { .. }
                    | Operation::Transform { .. }
                    | Operation::TransformSubtypeSet { .. }
                    | Operation::MadnessCastChoice { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
                    | Operation::TapPublicSetAndProhibitUntap { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::AddMana { .. }
                    | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::PutGraveyardTargetsInLibrary { .. }
                    | Operation::MoveSourceToOwnerZone { .. }
                    | Operation::MoveEnchantedCreature { .. }
                    | Operation::ReturnSpellToHand { .. }
                    | Operation::ReturnOpponentSpellOrNonlandToHand
                    | Operation::MoveSpellOrPermanent { .. }
                    | Operation::DiscardRandomAmount { .. } | Operation::DiscardHands { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::ShuffleHandThenDraw { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::OptionalWholeHandRedraw { .. }
                    | Operation::SearchNamedLibraryOrGraveyard { .. }
                    | Operation::SearchTargetNamedLibrary { .. }
                    | Operation::Exploit
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::TemptWithTheRing
                    | Operation::VentureIntoDungeon
                    | Operation::TakeInitiative
                    | Operation::CumulativeUpkeepLife { .. }
                    | Operation::CumulativeUpkeepAddMana { .. }
                    | Operation::CumulativeUpkeepObjects { .. }
                    | Operation::CumulativeUpkeep { .. }
                    | Operation::CumulativeUpkeepHybrid { .. }
                    | Operation::CumulativeUpkeepUnits { .. }
                    | Operation::ScheduleDelayedTrigger { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseTurnMana { .. }
                    | Operation::ChooseMana { .. }
                    | Operation::OfferManaForOpponentsIslands
                    | Operation::ChooseManaAmount { .. }
                    | Operation::Proliferate
                    | Operation::RevealColoredHandThenEffect { .. }
                    | Operation::ChooseUntapLands { .. }
                    | Operation::PlaceCountersOnTargetPlayerSet { .. }
                    | Operation::PlaceCountersOnSet { .. }
                    | Operation::DoubleCountersOnSet { .. }
                    | Operation::RestoreCreatureControlToOwners
                    | Operation::RestoreNontokenPermanentControlToOwners
                    | Operation::GiveOtherControlledPermanents
                    | Operation::GainControlSet { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::AddCountersAmount { .. }
                    | Operation::AddSourceCountersAmount { .. }
                    | Operation::EntrantPower { .. }
                    | Operation::AddEventObjectCounters { .. }
                    | Operation::ModifyBoundAttackerDynamic { .. }
                    | Operation::ModifyBoundEntryObject { .. }
                    | Operation::ModifyBoundPowerCostPermanent { .. }
                    | Operation::PlaceCountersOnSetAmount { .. }
                    | Operation::PlacePlayerCountersAmount { .. }
                    | Operation::ModifySourceCharacteristics { .. }
                    | Operation::ModifySelectionCharacteristics { .. }
                    | Operation::ModifyTargetCharacteristics { .. }
                    | Operation::ModifySourceAttachment { .. }
                    | Operation::UntapSourceAttachment { .. }
                    | Operation::RegenerateSourceAttachment { .. }
                    | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::Bolster { .. }
                    | Operation::ReturnCounterlessDeathTapped
                    | Operation::AddSourceTypesUntilEndOfTurn { .. }
                    | Operation::ReanimateDepartedPermanent
                    | Operation::DeathReturnWithCounter { .. }
                    | Operation::Amass { .. }
                    | Operation::Populate
                    | Operation::PopulateWithHasteAndCleanup
                    | Operation::CreatePromisedToken { .. }
                    | Operation::InvestigateSequential { .. }
                    | Operation::CreateAttackingOpponentToken { .. }
                    | Operation::CreateDeclaredAttackerToken { .. }
                    | Operation::CreateTokensForDepartureCounters { .. }
                    | Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters
                    | Operation::Renown { .. }
                    | Operation::SpellAscend
                    | Operation::BecomeSaddled
                    | Operation::ChangeSingleSpellTarget
                    | Operation::ChangeSingleStackTarget
                    | Operation::CopyStackItem { .. }
                    | Operation::PhaseOutTargets {}
                    | Operation::AirbendTargets { .. }
                    | Operation::PhaseOutControlledLands
                    | Operation::UntapAndHoldCreaturesWithTimeCounters
                    | Operation::PhaseOutTargetWhileSourceControlled
                    | Operation::PhaseOutEquippedCreature
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::Goad { .. }
                    | Operation::GoadCreatures { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTopWithCounters { .. }
                    | Operation::ManifestDreadAttachSource
                    | Operation::ManifestTop
                    | Operation::ManifestTopTwo | Operation::ManifestHand
                    | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
                    | Operation::ManifestDread
                    | Operation::ManifestTopAttachSourceAsAura
                    | Operation::KinshipReveal { .. }
                    | Operation::Discover { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
                    | Operation::Connive { .. }
                    | Operation::OfferModularCounterTransfer { .. }
                    | Operation::OfferGraftCounterMovement
                    | Operation::ChooseMyriadTokenDestinations
                    | Operation::EncoreTokens
                    | Operation::Extort
                    | Operation::RecycleGraveyardsIntoLibraries { .. }
                    | Operation::ReturnRandomGraveyardCards { .. }
                    | Operation::PrepareSource
                    | Operation::PrepareTarget { .. }
                    | Operation::GainClassLevel { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::AddCountersToTargets { .. }
                    | Operation::CounterContextStack { .. }
                    | Operation::SuspectSourceAttachment
                    | Operation::SuspectSource
                    | Operation::ClearSuspected { .. }
                    | Operation::Endure { .. }
                    | Operation::ReanimateWithFollowup { .. }
                    | Operation::ReanimateControllerGraveyardTop { .. }
                    | Operation::ReanimateContextCardLki { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ReanimateAttachmentDeparture { .. }
                    | Operation::ModifyTargets { .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::ExileSourceAttachment { .. }
                    | Operation::DestroySourceAttachment { .. }
                    | Operation::TapSourceAttachment { .. }
                    | Operation::TapEventObject { .. }
                    | Operation::ProhibitNextUntapEventObject { .. }
        | Operation::DestroyEventObject { .. }
                    | Operation::PhaseOutSource
                    | Operation::ApplyDelayedReferredObject { .. }
                    | Operation::MoveEventCardToOwnerZone { .. }
                    | Operation::ExileDeathArrivals
                    | Operation::ExileDeathForReflexive { .. }
                    | Operation::ExileDistinctControllerTargets
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReanimateGraveyardTargetsWithSelfDamage
                    | Operation::ExileDiscardedCardForPlay { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::CastTargetedGraveyardSpell { .. }
                    | Operation::GrantCastPermission { .. }
                    | Operation::ExileTopAndChooseForPlay { .. }
                    | Operation::GrantSetDeclarationRestriction { .. }
                    | Operation::DestroyAllWithFollowup { .. }
                    | Operation::MovePublicZoneSetWithFollowup { .. }
                    | Operation::AttachTargetEquipment { .. }
                    | Operation::AttachTargetAuraOrEquipment
                    | Operation::AttachSourceAura
                    | Operation::TapTargetForManaValue
                    | Operation::AttachTargetToEntry { .. }
                    | Operation::ReflexiveTrigger { .. }
                    | Operation::RemoveFromCombat { .. }
                    | Operation::GrantNextUncounterable { .. }
                    | Operation::GrantNextSpellCostReduction { .. }
            ) {
                catalog.validate_operation(operation)?;
            }

            if matches!(operation, Operation::PhaseOutControlledLands | Operation::ExileSourceWithAttacker
                | Operation::UntapAndHoldCreaturesWithTimeCounters | Operation::PhaseOutTargetWhileSourceControlled
                | Operation::PhaseOutEquippedCreature | Operation::RestorePermanentControlToOwners)
                && (mode.is_some() || !path.children().is_empty())
            {
                return Err(invalid_artifact("the bound operation requires its printed ability frame"));
            }
            if let Operation::RemoveFromCombat { untap_after:true, .. } = operation
                && (!stack_activation(&ability.kind) || targets.len()!=1 || !target_groups.is_empty()
                    || instructions.len()!=1 || mode.is_some() || !path.children().is_empty())
            {
                return Err(invalid_artifact("post-removal untap requires one activated combat target"));
            }
            if np_program_mechanics::vocabulary::counter_transfer::chosen_transfer(operation) {
                use np_program_mechanics::artifacts::action_targets::TargetCount;
                let [donor,recipient] = target_groups else { return Err(invalid_artifact("counter transfer requires two groups")); };
                if catalog.schema_version() < 6 || !stack_activation(&ability.kind)
                    || !path.children().is_empty() || instructions.len()!=1 || mode.is_some()
                    || !targets.is_empty() || ![donor,recipient].iter().all(|group| {
                        group.globally_distinct && group.count == TargetCount::Fixed(1)
                            && group.requirement.is_battlefield_object()
                            && group.division.is_none() && group.division_spec.is_none()
                    })
                    || !matches!(&donor.requirement, np_program_mechanics::artifacts::TargetRequirement::Object { predicate }
                        if predicate.controller == np_program_mechanics::artifacts::ControllerRelation::ContextController)
                {
                    return Err(invalid_artifact("invalid chosen counter transfer operands"));
                }
            }
            if let Operation::ClearSourceCountersThenUntap { counter, minimum } = operation {
                use np_program_mechanics::artifacts::instruction::CounterKind;
                use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
                use np_program_mechanics::artifacts::trigger::{LifeDirection, PlayerRelation, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing};
                if catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || path.root() != 1 || !targets.is_empty() || !target_groups.is_empty()
                    || ability.costs.is_some() || *counter != CounterKind::Ribbon || *minimum != 3
                    || !matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(sub.timing, Timing::Life {
                                recipient: PlayerRelation::Controller, direction: LifeDirection::Gain,
                            }))
                    || !matches!(instructions, [
                        Operation::AddSourceCountersAmount { kind: CounterKind::Ribbon,
                            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) },
                        reset,
                    ] if reset == operation)
                {
                    return Err(invalid_artifact("counter reset requires its exact ordered controller life-gain result"));
                }
            }
            if let Operation::TapWhileSourceControlled { optional } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing, ZoneTiming};
                let entry_trigger = match &ability.kind {
                    AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => true,
                    AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 1 | 2 } } =>
                        !*optional && catalog.card_for_ability(&ability.id)
                            .is_some_and(|card| card.saga_final_chapter.is_some_and(|chapter| chapter >= 2)),
                    AbilityKind::Triggered { event } => !event.subscriptions().is_empty()
                        && event.subscriptions().iter().all(|sub| {
                            sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember
                                && matches!(&sub.timing,
                                    Timing::Zone { transition: ZoneTiming::Enter, .. }
                                    | Timing::ZoneFiltered { transition: ZoneTiming::Enter, .. })
                        }),
                    _ => false,
                };
                if catalog.schema_version() < 6 || !entry_trigger || mode.is_some()
                    || !path.children().is_empty() || instructions.len() != 1 || ability.costs.is_some()
                    || !Operation::controlled_tap_targets_match(*optional, targets, target_groups)
                {
                    return Err(invalid_artifact("controlled-source restraint requires an entry creature target"));
                }
            }
            if matches!(operation, Operation::TapTargetForManaValue)
                && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_some() || !path.children().is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(targets, [np_program_mechanics::artifacts::TargetRequirement::Object { predicate }]
                        if predicates::battlefield_creature(predicate) && predicate.tapped == Some(false)
                            && predicate.controller == np_program_mechanics::artifacts::ControllerRelation::ContextController))
            {
                return Err(invalid_artifact("tap-for-mana-value needs one untapped creature controlled by the spell's actor"));
            }
            if let Operation::DamageToCommittedTarget { amount } = operation {
                use np_program_mechanics::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, TriggerEvent};
                if catalog.schema_version() < 6 || *amount != 2 || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty() || mode.is_some()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None }
                    } if filter == &DamageDealtFilter {
                        source_relation: DamageSourceRelation::OtherControlledBySourceController,
                        recipient: DamageRecipientFilter::Any, amount_exact: Some(1),
                        ..DamageDealtFilter::default()
                    })
                {
                    return Err(invalid_artifact("committed damage recipient lost its exact observer filter"));
                }
            }
            if let Operation::DestroyCreatureIf { target, condition } = operation {
                use np_program_mechanics::artifacts::instruction::CreatureDestructionCondition;
                use np_program_mechanics::artifacts::TriggerEvent;
                let typed_source = match condition {
                    CreatureDestructionCondition::ManaValueWithBattlefieldDeparture { maximum: 2, raised_maximum: 4 } =>
                        matches!(ability.kind, AbilityKind::Spell)
                            && instructions == std::slice::from_ref(operation) && path.children().is_empty(),
                    CreatureDestructionCondition::Tapped =>
                        matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::SpellCast { .. } | TriggerEvent::SpellCastObserved { .. },
                        }) && matches!(instructions, [Operation::OptionalControlled { optional }]
                            if optional.actor == np_program_mechanics::artifacts::RecipientRef::Controller
                                && optional.body.as_slice() == std::slice::from_ref(operation)),
                    _ => false,
                };
                if catalog.schema_version() < 6 || *target != 0 || !typed_source
                    || targets.len() != 1 || !target_groups.is_empty() || mode.is_some()
                {
                    return Err(invalid_artifact("conditional destruction lost its exact source and target"));
                }
            }
            if matches!(operation, Operation::AttachSourceAura)
                && (catalog.schema_version() < 6 || mode.is_some()
                    || !path.children().is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || !catalog.card_for_ability(&ability.id).is_some_and(|card|
                        card.aura_enchant.is_some()
                            && card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("aura")))
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                            && activation.result == np_program_mechanics::artifacts::ActivationResult::Stack
                            && !activation.cost.sacrifice_source && !activation.cost.exile_source))
            {
                return Err(invalid_artifact("Aura relocation requires its exact battlefield activation"));
            }
            if matches!(operation, Operation::AttachTargetAuraOrEquipment)
                && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                    || instructions.len() != 1 || !target_groups.is_empty()
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                            && activation.result == np_program_mechanics::artifacts::ActivationResult::Stack)
                    || !Operation::controlled_aura_or_equipment_targets_match(targets))
            {
                return Err(invalid_artifact("controlled Aura or Equipment attachment needs its two controlled targets"));
            }
            if let Operation::AttachTargetEquipment { to_source } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
                use np_game_types::turn::Step;
                let optional_entry = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield
                }) && !*to_source && matches!(instructions, [Operation::OptionalControlled { optional }]
                    if optional.actor == np_program_mechanics::artifacts::RecipientRef::Controller
                        && optional.body.as_slice() == std::slice::from_ref(operation))
                    && !path.children().is_empty()
                    && target_groups == Operation::optional_entry_equipment_groups().as_slice();
                let valid = match &ability.kind {
                    AbilityKind::Triggered { event } => {
                        let self_entry = matches!(event, TriggerEvent::SelfEnteredBattlefield);
                        let combat = matches!(event, TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Step {
                                step: Step::BeginningCombat,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            },
                            cardinality: Cardinality::EachMember, limit: None, intervening: None,
                        }));
                        (combat || (self_entry && !*to_source)) && targets.is_empty()
                            && ability.costs.is_none() && !ability.has_mode_shape()
                            && (optional_entry
                                || target_groups == Operation::triggered_equipment_groups(*to_source, self_entry).as_slice())
                    }
                    _ => {
                        let controlled = matches!(&ability.kind, AbilityKind::Activated { .. })
                            && stack_activation(&ability.kind);
                        (controlled || matches!(&ability.kind, AbilityKind::Spell))
                            && target_groups.is_empty()
                            && Operation::equipment_targets_match(targets, controlled, *to_source)
                    }
                };
                if catalog.schema_version() < 6 || !valid || mode.is_some()
                    || (!optional_entry && !path.children().is_empty()) || instructions.len() != 1
                {
                    return Err(invalid_artifact("invalid fixed Equipment attachment operands"));
                }
            }
            if let Operation::Library { instruction: np_program_mechanics::artifacts::LibraryInstruction::MillAndFollowup {
                followup: np_program_mechanics::artifacts::MillFollowup::ReturnOneOrSourceCounter { .. }, ..
            }} = operation {
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("entry mill requires a single untargeted trigger"));
                }
            }
            let targets = if matches!(operation, Operation::AttachTargetToEntry { .. }) {
                use np_program_mechanics::artifacts::action_targets::{
                    TargetCount, TargetGroup, TargetGroupId,
                };
                use np_program_mechanics::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing, ZoneTiming};
                use np_game_types::object::Zone;

                let expected_group = TargetGroup::new(
                    TargetGroupId(0),
                    TargetRequirement::Object {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["equipment".to_owned()],
                            ..ObjectPredicate::default()
                        },
                    },
                    TargetCount::UpTo(1),
                );
                let entry_trigger = matches!(&ability.kind, AbilityKind::Triggered { event }
                    if !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub|
                        sub.source == SourceRoster::Battlefield
                            && sub.cardinality == Cardinality::EachMember
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, ..
                            } | Timing::ZoneFiltered {
                                transition: ZoneTiming::Enter, ..
                            })
                    ));
                if catalog.schema_version() < 6
                    || !entry_trigger
                    || mode.is_some()
                    || !path.children().is_empty()
                    || ability.costs.is_some()
                    || instructions != [Operation::AttachTargetToEntry { target: 0 }]
                    || !targets.is_empty()
                    || target_groups != [expected_group]
                {
                    return Err(invalid_artifact(
                        "entry attachment needs one up-to-one controlled Equipment group and a per-entry trigger",
                    ));
                }
                // Check the one *possible* slot using the existing scalar operand
                // validators. Never flatten the actual zero-or-one declaration.
                std::slice::from_ref(&target_groups[0].requirement)
            } else {
                targets
            };
            if let Operation::DamageBatchWithFollowup { batch, followup } = operation {
                use np_program_mechanics::artifacts::{TriggerEvent, recipient::DamageBatchFollowup};
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;

                let source = if *followup == DamageBatchFollowup::TapOriginalRecipients {
                    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                } else {
                    matches!(ability.kind, AbilityKind::Spell)
                    || (*followup == DamageBatchFollowup::GainLifeEqualToDealt
                        && matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(sub),
                        } if sub.source == SourceRoster::Battlefield
                            && sub.cardinality == Cardinality::EachMember
                            && matches!(sub.timing, Timing::Step {
                                step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                            })))
                };
                if catalog.schema_version() < 6 || !source || !batch.admits_followup(*followup)
                    || mode.is_some() || ability.has_mode_shape() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("damage result rider requires its exact untargeted spell or upkeep trigger"));
                }
            }
            if matches!(operation, Operation::LoseLifeByPlayerCount { .. }) {
                use np_program_mechanics::artifacts::instruction_path::{EffectCondition, InstructionBranch};
                use np_program_mechanics::artifacts::quantity::PublicCondition;

                let direct = instructions == std::slice::from_ref(operation) && path.children().is_empty();
                let spent_mana_branch = matches!(ability.kind, AbilityKind::Spell)
                    && matches!(path.children(), [child] if child.branch == InstructionBranch::Then && child.slot == 0)
                    && matches!(instructions.get(path.root()), Some(Operation::Conditional {
                        condition: EffectCondition::PublicCondition(PublicCondition::ManaSpentAtLeast { .. }),
                        then_body, else_body,
                    }) if then_body.as_slice() == std::slice::from_ref(operation) && else_body.is_empty());
                if catalog.schema_version() < 6 || mode.is_some() || ability.has_mode_shape()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || (!(direct && (matches!(ability.kind, AbilityKind::Spell) || stack_activation(&ability.kind)))
                        && !spent_mana_branch)
                {
                    return Err(invalid_artifact("per-player count loss requires its untargeted spell or activation"));
                }
            }
            if let Operation::DamageByPlayerCount { predicate, multiplier, opponents_only } = operation {
                use np_program_mechanics::artifacts::{CardType, ControllerRelation, ObjectPredicate, TriggerEvent};
                use np_game_types::object::Zone;
                catalog.validate_operation(operation)?;
                let entry_nonbasic = matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                }) && *multiplier == 1 && !*opponents_only && *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land], supertypes_none: vec!["basic".into()], ..Default::default()
                });
                if catalog.schema_version() < 6 || !(matches!(ability.kind, AbilityKind::Spell) || entry_nonbasic)
                    || ability.has_mode_shape() || !path.children().is_empty()
                    || !targets.is_empty() || !target_groups.is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("per-player count damage needs one untargeted spell operation"));
                }
            }
            if let Operation::ScheduleExtraCombat { plan } = operation
                && matches!(plan.untap, np_program_mechanics::artifacts::ExtraCombatUntapScope::ControlledModifiedCreatures
                    | np_program_mechanics::artifacts::ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack)
                && (catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some() || ability.has_mode_shape() || !path.children().is_empty()
                    || instructions != std::slice::from_ref(operation)
                    || !matches!(&ability.kind, AbilityKind::Triggered { event }
                        if match plan.untap {
                            np_program_mechanics::artifacts::ExtraCombatUntapScope::ControlledModifiedCreatures =>
                                np_program_mechanics::artifacts::ExtraCombatPlan::is_limited_modified_attack(event),
                            _ => np_program_mechanics::artifacts::ExtraCombatPlan::is_first_attack_at_most_life(event),
                        }))
            {
                return Err(invalid_artifact("attack untap requires its original qualified declaration"));
            }
            if let Operation::ScheduleExtraCombat { plan } = operation
                && matches!(plan.untap, np_program_mechanics::artifacts::instruction::ExtraCombatUntapScope::Source
                    | np_program_mechanics::artifacts::instruction::ExtraCombatUntapScope::TargetCreature)
            {
                use np_program_mechanics::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
                    ExtraCombatUntapScope, TargetRequirement, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Timing};
                let valid = match (plan.untap, &ability.kind) {
                    (ExtraCombatUntapScope::TargetCreature, AbilityKind::Spell) =>
                        matches!(targets, [TargetRequirement::Creature])
                            || matches!(targets, [TargetRequirement::Object { predicate }]
                                if predicates::battlefield_creature(predicate)),
                    (ExtraCombatUntapScope::Source, AbilityKind::Triggered { event }) =>
                        targets.is_empty() && (matches!(event, TriggerEvent::DamageDealtFiltered {
                            filter, batch: false, limit: None, intervening: None,
                        } if *filter == DamageDealtFilter {
                            combat_only: Some(true), source_relation: DamageSourceRelation::Source,
                            recipient: DamageRecipientFilter::Player, ..DamageDealtFilter::default()
                        }) || matches!(event.subscriptions(), [subscription]
                            if subscription.source == SourceRoster::Battlefield
                                && subscription.cardinality == Cardinality::EachMember
                                && subscription.limit.is_none() && subscription.intervening.is_none()
                                && matches!(subscription.timing, Timing::SelfCombatDamage {
                                    recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                                }))),
                    _ => false,
                };
                if catalog.schema_version() < 6 || !valid || mode.is_some() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("extra combat needs one exact resolving untap origin"));
                }
            }
            if matches!(operation, Operation::TapTargetPlayerLandsAndEmptyMana { .. })
                && (catalog.schema_version() < 6
                    || !matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [np_program_mechanics::artifacts::TargetRequirement::Player])
                    || mode.is_some()
                    || !target_groups.is_empty()
                    || !path.children().is_empty()
                    || instructions != std::slice::from_ref(operation))
            {
                return Err(invalid_artifact("tap and empty mana requires one resolving spell and one player target"));
            }
            if let Operation::TapPublicSetAndProhibitUntap { predicate, target_player, use_target_player_untap } = operation {
                use np_program_mechanics::artifacts::{CardType, ManaColor, ObjectPredicate, TargetRequirement, TriggerEvent};
                use np_program_mechanics::event_spec::{
                    Cardinality, CasterScope, InterveningCondition, SourceRoster, SubjectRelation, Timing, ZoneTiming,
                };
                let mut expected = ObjectPredicate { zones: vec![np_game_types::object::Zone::Battlefield],
                    ..ObjectPredicate::default() };
                let valid = match (&ability.kind, targets, target_player, use_target_player_untap) {
                    (AbilityKind::Spell, [TargetRequirement::Player], Some(0), true) => {
                        expected.types_all = vec![CardType::Creature];
                        true
                    }
                    (AbilityKind::Triggered { event: TriggerEvent::SagaChapter { .. } },
                        [TargetRequirement::OpponentPlayer], Some(0), false) => {
                        expected.types_none = vec![CardType::Land];
                        true
                    }
                    (AbilityKind::Triggered { event }, [], None, false) => {
                        expected.types_all = vec![CardType::Creature];
                        expected.colors_none = vec![ManaColor::Blue];
                        matches!(event.subscriptions(), [subscription]
                            if subscription.source == SourceRoster::Battlefield
                                && subscription.cardinality == Cardinality::EachMember
                                && subscription.limit.is_none()
                                && matches!(&subscription.timing, Timing::Zone {
                                    transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                                    predicate, token: None, mana_value_at_most: None, equipped: None,
                                } if predicate == &ObjectPredicate {
                                    zones: vec![np_game_types::object::Zone::Battlefield],
                                    ..ObjectPredicate::default()
                                })
                                && matches!(&subscription.intervening, Some(InterveningCondition::SourceEntryCast {
                                    origin: Some(np_game_types::object::Zone::Hand),
                                    caster: CasterScope::Controller, spent_color: None, paid_treasure: false,
                                })))
                    }
                    _ => false,
                };
                if catalog.schema_version() < 6 || !valid || predicate != &expected
                    || mode.is_some() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("tap snapshot lacks its exact battlefield cohort and untap owner"));
                }
            }
            if let Operation::AddManaForEntryLandSubtype { color, subtype } = operation {
                use np_program_mechanics::artifacts::{CardType, ControllerRelation, ObjectPredicate, RecipientRef};
                use np_program_mechanics::artifacts::quantity::AmountExpr;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                let controlled_land = ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..Default::default()
                };
                if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || mode.is_some()
                    || *color != np_program_mechanics::artifacts::ManaColor::Red || subtype != "mountain"
                    || !matches!(instructions, [Operation::DamageBatch { batch }, second]
                        if second == operation && batch.amount == AmountExpr::Fixed(1)
                            && batch.recipients == [RecipientRef::Opponents])
                    || !matches!(&ability.kind, AbilityKind::Triggered { event }
                        if matches!(event.subscriptions(), [sub]
                            if sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember
                                && sub.limit.is_none() && sub.intervening.is_none()
                                && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter,
                                    subject: SubjectRelation::Any, predicate, token: None,
                                    mana_value_at_most: None, equipped: None,
                                } if predicate == &controlled_land)))
                {
                    return Err(invalid_artifact("entry subtype mana requires controlled landfall after damage"));
                }
            }
            if let Operation::AddMana {
                color, amount, retain_until, spend_restriction: Some(np_program_mechanics::artifacts::ManaSpendRestriction::NoncastPayment), recipient,
            } = operation {
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                    || *color != np_program_mechanics::artifacts::ManaColor::Colorless
                    || *amount != np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(2)
                    || *retain_until != np_program_mechanics::artifacts::ManaRetention::EndOfStep || recipient.is_some()
                    || path.children().is_empty()
                    || !matches!(instructions, [Operation::OptionalControlled { optional }]
                        if optional.actor == np_program_mechanics::artifacts::RecipientRef::Controller
                            && optional.body.as_slice() == std::slice::from_ref(operation))
                    || !matches!(&ability.kind, AbilityKind::Triggered { event }
                        if matches!(event.subscriptions(), [subscription]
                            if subscription.source == SourceRoster::Battlefield
                                && subscription.cardinality == Cardinality::EachMember
                                && subscription.limit.is_none() && subscription.intervening.is_none()
                                && matches!(subscription.timing, Timing::Step { step: Step::Upkeep,
                                    player: StepPlayer::Controller(PlayerRelation::Controller),
                                    only_first_postcombat_main: false,
                                })))
                {
                    return Err(invalid_artifact("noncast mana needs its exact optional controller-upkeep body"));
                }
            }
            if let Operation::DamageFromOccurrence { amount, target } = operation {
                use np_program_mechanics::artifacts::{ObjectPredicate, TargetRequirement, TriggerEvent};
                use np_game_types::object::Zone;
                use np_program_mechanics::artifacts::quantity::{
                    AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic, QueryDomain, QueryReduction,
                };
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing, ZoneTiming};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("event damage requires a triggered ability"));
                };
                let power_occurrence = matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    }),
                );
                let each_zone_member = |transition| {
                    !event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| {
                        sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && match &sub.timing {
                                Timing::Zone { transition: actual, .. }
                                | Timing::ZoneFiltered { transition: actual, .. } => *actual == transition,
                                _ => false,
                            }
                    })
                };
                let received_occurrence = matches!(amount,
                    AmountExpr::Captured(BoundAmountRef::CommittedEventAmount));
                let attached_received = received_occurrence
                    && predicates::is_attached_creature_damage_binding(catalog.schema_version(), &ability.kind);
                let valid_received = || {
                    use np_program_mechanics::artifacts::damage_filter::DamageRecipientFilter;
                    let [TargetRequirement::DamageableOrPlayer { predicate: target }] = targets
                    else { return false; };
                    match event {
                        TriggerEvent::DamageDealtToSelf { .. } => target.exclude_source,
                        TriggerEvent::DamageDealtFiltered { filter, batch: false, .. } =>
                            matches!(&filter.recipient, DamageRecipientFilter::Permanent { predicate }
                                if target.subtypes_none.len() == 1 && !target.exclude_source
                                    && *predicate == (ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        controller: np_program_mechanics::artifacts::ControllerRelation::ContextController,
                                        subtypes_all: target.subtypes_none.clone(), ..Default::default()
                                    })),
                        TriggerEvent::Subscription(sub) =>
                            sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember
                                && target.exclude_source && matches!(sub.timing, Timing::DamageDealtToSelf { .. }),
                        _ => false,
                    }
                };
                let optional_entrant = matches!(amount, AmountExpr::Fixed(1..))
                    && targets == [TargetRequirement::OpponentPlayerOrPlaneswalker]
                    && path.root() == 0 && matches!(path.children(), [child]
                        if child.slot == 0 && child.branch == np_program_mechanics::artifacts::instruction_path::InstructionBranch::Optional)
                    && matches!(instructions, [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation))
                    && matches!(event.subscriptions(), [sub]
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: np_program_mechanics::event_spec::SubjectRelation::Any, predicate,
                                token: None, mana_value_at_most: None, equipped: None,
                            } if predicate == &ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: np_program_mechanics::artifacts::ControllerRelation::ContextController,
                                subtypes_any: vec!["beast".into()], ..Default::default()
                            } || predicate == &ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: np_program_mechanics::artifacts::ControllerRelation::ContextController,
                                subtypes_all: vec!["beast".into()], ..Default::default()
                            }));
                let valid = match amount {
                    _ if optional_entrant => true,
                    _ if attached_received => targets == [TargetRequirement::AnyTarget],
                    _ if received_occurrence => valid_received(),
                    _ if power_occurrence => match targets {
                        [TargetRequirement::AnyTarget] =>
                            matches!(event, TriggerEvent::EnteredBattlefield { .. })
                                || each_zone_member(ZoneTiming::Enter),
                        [TargetRequirement::PlayerOrPlaneswalker] =>
                            matches!(event, TriggerEvent::DiesObserverFiltered {
                                source: SourceRoster::Battlefield, ..
                            }) || each_zone_member(ZoneTiming::Dies),
                        _ => false,
                    },
                    AmountExpr::Fixed(1..) => predicates::is_attack_occurrence_binding(catalog.schema_version(), &ability.kind),
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                        if quantity.domain == QueryDomain::Battlefield
                            && quantity.reduction == QueryReduction::Count
                            && quantity.predicate.controller == np_program_mechanics::artifacts::ControllerRelation::ContextController
                            && quantity.predicate.subtypes_all.len() == 1 =>
                        matches!(event, TriggerEvent::EnteredBattlefield { .. })
                            || (!event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub|
                                sub.cardinality == Cardinality::EachMember
                                && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Enter, .. }))),
                    _ => false,
                };
                if catalog.schema_version() < 6 || !valid || *target != 0
                    || (!power_occurrence && !received_occurrence && !optional_entrant && !matches!(targets, [TargetRequirement::AnyTarget]))
                    || mode.is_some() || !target_groups.is_empty()
                    || (!optional_entrant && !path.children().is_empty()) || instructions.len() != 1
                {
                    return Err(invalid_artifact("damage must bind one event subject and one authorized target"));
                }
            }
            if matches!(operation, Operation::DamageOpponentsByArrivalCount) {
                use np_program_mechanics::artifacts::{CardType, ControllerRelation, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing, ZoneTiming};
                let qualified = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub)
                } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::OneOrMore
                    && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter, predicate, .. }
                        if predicate.controller == ControllerRelation::ContextController
                            && (predicate.types_all.contains(&CardType::Artifact)
                                || predicate.types_any == [CardType::Artifact])));
                if catalog.schema_version() < 6 || !qualified || !targets.is_empty()
                    || !target_groups.is_empty() || !path.children().is_empty()
                    || instructions.len() != 1 || mode.is_some()
                {
                    return Err(invalid_artifact("arrival count damage needs one controlled artifact arrival batch"));
                }
            }
            if let Operation::ProhibitNextUntapEventObject {
                source: np_program_mechanics::artifacts::instruction::EventObjectRef::BlockCounterpart,
                steps,
            } = operation {
                use np_program_mechanics::artifacts::{CardType, ObjectPredicate, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing};
                use np_game_types::object::Zone;
                if catalog.schema_version() < 6 || *steps != 1 || !targets.is_empty()
                    || mode.is_some() || !target_groups.is_empty() || !path.children().is_empty()
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub)
                    } if sub.source == SourceRoster::Battlefield
                        && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none()
                        && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::BlockPair { attacker: Some(predicate) }
                            if predicate == &ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            }))
                {
                    return Err(invalid_artifact("block counterpart untap prohibition requires its creature pair"));
                }
            }
            if matches!(operation, Operation::LoseTargetPlayer) {
                use np_program_mechanics::artifacts::TargetRequirement;
                if catalog.schema_version() < 6 || !stack_activation(&ability.kind)
                    || mode.is_some() || !path.children().is_empty()
                    || instructions != [Operation::LoseTargetPlayer] || !target_groups.is_empty()
                    || !matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
                {
                    return Err(invalid_artifact("target player loss requires a single stack activation"));
                }
            }
            if matches!(operation, Operation::LoseOnUnpaidUpkeep)
                && !(catalog.schema_version() >= 6
                    && mode.is_none() && !ability.has_mode_shape()
                    && targets.is_empty() && target_groups.is_empty()
                    && matches!(ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::DelayedBoundary
                    })
                    && matches!(instructions, [payment] if payment.is_upkeep_loss_payment())
                    && path.children().len() == 1)
            {
                return Err(invalid_artifact("upkeep loss requires its exact delayed payment branch"));
            }
            if matches!(operation, Operation::GoadAttackTargets)
                || target_groups.iter().any(|group| group.count ==
                    np_program_mechanics::artifacts::action_targets::TargetCount::OpponentsAttackedThisTurn)
            {
                use np_program_mechanics::artifacts::{CounterKind, TriggerEvent};
                use np_program_mechanics::artifacts::action_targets::TargetGroup;
                use np_program_mechanics::artifacts::instruction::MultiTargetCounterAmount;
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
                let ok = match operation {
                    Operation::GoadAttackTargets =>
                        target_groups == [TargetGroup::attack_history_creatures(false)]
                            && matches!(&ability.kind, AbilityKind::Triggered {
                                event: TriggerEvent::SelfAttacked | TriggerEvent::Subscription(Subscription {
                                    source: SourceRoster::Battlefield,
                                    timing:Timing::Attack {subject:AttackSubject::Source},
                                    cardinality:Cardinality::EachMember,limit:None,intervening:None,
                                })
                            }),
                    Operation::AddCountersToTargets {
                        targets:slots, kind:CounterKind::PlusOnePlusOne,
                        count:MultiTargetCounterAmount::Fixed(1), up_to:None,
                        support_source_context:None, announced_target_count:true,
                    } => slots.is_empty() && target_groups == [TargetGroup::attack_history_creatures(true)]
                        && matches!(&ability.kind, AbilityKind::Triggered {
                            event:TriggerEvent::Subscription(Subscription {
                                source:SourceRoster::Battlefield,
                                timing:Timing::Attack {subject:AttackSubject::Controlled},
                                cardinality:Cardinality::OneOrMore,limit:None,intervening:None,
                            })
                        }),
                    _ => false,
                };
                if !ok || catalog.schema_version() < 6 || mode.is_some()
                    || ability.has_mode_shape() || ability.costs.is_some() || !targets.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("attack-history targets require one exact group and attack trigger"));
                }
            }
            if matches!(operation, Operation::DestroySource) {
                if catalog.schema_version() < 6 || !path.children().is_empty()
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldAnyPlayer)
                {
                    return Err(invalid_artifact("public destruction requires its own activation"));
                }
            }
            if matches!(operation, Operation::DestroyBlockingPair) {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
                if catalog.schema_version() < 6 || mode.is_some() || ability.has_mode_shape()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::BlockPair { attacker: Some(_) },
                            cardinality: Cardinality::EachMember,
                            limit: None, intervening: None,
                        }),
                    })
                {
                    return Err(invalid_artifact("paired destruction requires one untargeted blocker trigger"));
                }
            }
            if matches!(operation, Operation::LifeBatch { batch }
                if batch.losers == RecipientRef::OccurrenceOwner)
                && (!path.children().is_empty() || mode.is_some())
            {
                return Err(invalid_artifact("graveyard owner loss requires its original trigger body"));
            }
            if matches!(operation, Operation::DamageEachPlayerHalfLife) {
                let exact_tap = matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == np_program_mechanics::artifacts::ActivationResult::Stack
                        && activation.timing == np_program_mechanics::artifacts::ActivationTiming::Priority
                        && activation.cost.tap_source && !activation.cost.untap_source
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source && !activation.cost.discard_source
                        && !activation.cost.costs_mana() && !activation.cost.has_non_mana_payment()
                        && activation.requirements.is_empty());
                if catalog.schema_version() < 6 || !exact_tap || ability.costs.is_some()
                    || !targets.is_empty() || !target_groups.is_empty() || ability.has_mode_shape()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("per-player half-life damage requires the untargeted tap activation"));
                }
            }
            if let Operation::TargetedDamageWithExcessPowerAndTrample { target, .. } = operation {
                use np_program_mechanics::artifacts::{CardType, ObjectPredicate, TargetRequirement};
                use np_game_types::object::Zone;
                let creature = |types: Vec<CardType>, required: bool| ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: if required { types.clone() } else { vec![] },
                    types_any: if required { vec![] } else { types }, ..Default::default()
                };
                let valid_target = targets == [TargetRequirement::Creature] || matches!(targets,
                    [TargetRequirement::Object { predicate }] if [false, true].into_iter()
                        .any(|required| *predicate == creature(vec![CardType::Creature], required)));
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || *target != 0 || !valid_target || !target_groups.is_empty() || ability.has_mode_shape()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("excess power and trample requires its sole creature target"));
                }
            }
            if matches!(operation, Operation::RepeatCombatDamageToOtherOpponents
                | Operation::AttackerDamageEachOpponent { .. } | Operation::TappedCreatureDamageEachOpponent { .. })
            {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("event damage requires a triggered ability"));
                };
                let exact = match (operation, event) {
                    (Operation::AttackerDamageEachOpponent { amount: 1.. },
                        TriggerEvent::SelfAttacked | TriggerEvent::Attacked { .. }) => true,
                    (Operation::AttackerDamageEachOpponent { amount: 1.. },
                        TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                            timing: Timing::Attack { subject: AttackSubject::Source | AttackSubject::Controlled },
                            limit: None, intervening: None,
                        })) => true,
                    (Operation::TappedCreatureDamageEachOpponent { amount: 1.. }, TriggerEvent::Subscription(sub)) =>
                        np_program_mechanics::event_spec::tap::is_exact_attachment_damage_subscription(sub)
                            && catalog.card_for_ability(&ability.id).is_some_and(|card|
                                card.card_types.contains(&np_program_mechanics::artifacts::CardType::Artifact)
                                    && card.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case("equipment"))),
                    (Operation::RepeatCombatDamageToOtherOpponents,
                        TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                            timing: Timing::SelfCombatDamage {
                                recipient: SelfCombatDamageRecipient::Player, opponents_only: true,
                            },
                            limit: None, intervening: None,
                        })) => true,
                    (Operation::RepeatCombatDamageToOtherOpponents,
                     TriggerEvent::DamageDealtFiltered {filter,batch:false,limit:None,intervening:None}) =>
                        *filter == np_program_mechanics::artifacts::DamageDealtFilter::controlled_commander_hits_opponent()
                            || (*filter == np_program_mechanics::artifacts::DamageDealtFilter::attached_creature_hits_opponent()
                                && catalog.card_for_ability(&ability.id).is_some_and(|card|
                                    card.aura_enchant.as_ref().is_some_and(|enchant| enchant.predicate.is_some()))),
                    _ => false,
                };
                if !exact || mode.is_some() || ability.has_mode_shape() || ability.costs.is_some()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("opponent damage requires its exact untargeted event"));
                }
            }
            if let Operation::CreateDamagePreventionShield {
                subject: np_program_mechanics::artifacts::instruction::DamagePreventionSubject::TargetAndCreaturesSharingColor { slot }, ..
            } = operation {
                use np_program_mechanics::artifacts::{CardType, ObjectPredicate, TargetRequirement};
                use np_game_types::object::Zone;
                let exact_target = targets == [TargetRequirement::Creature] || matches!(targets,
                    [TargetRequirement::Object { predicate }] if *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                    }));
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Activated { .. })
                    || *slot != 0 || !exact_target || !target_groups.is_empty() || ability.has_mode_shape()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("shared-color shield requires the exact activated creature target"));
                }
            }
            if let Operation::ChooseDamageSource { source_predicate, outcome:
                np_program_mechanics::artifacts::instruction::ChooseDamageSourceOutcome::ReflectNextToSourceController, ..
            } = operation {
                use np_program_mechanics::artifacts::instruction::ChooseDamageSourcePredicate;
                use np_game_types::object::Zone;
                let exact_sources = matches!(source_predicate, ChooseDamageSourcePredicate::Object { predicate }
                    if *predicate == (np_program_mechanics::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield, Zone::Command, Zone::Exile, Zone::Graveyard, Zone::Stack],
                        known_to_actor: Some(true), ..Default::default()
                    }));
                if catalog.schema_version() < 6 || !exact_sources || !matches!(ability.kind, AbilityKind::Spell)
                    || ability.has_mode_shape() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("next-damage reflection requires an untargeted resolving spell"));
                }
            }
            if let Operation::DamageSourceAttachmentController { amount, required_type } = operation {
                use np_program_mechanics::artifacts::{CardType, TriggerEvent};
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                let valid = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::Step {
                        step: Step::End, player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    }));
                let aura = catalog.card_for_ability(&ability.id).is_some_and(|card|
                    card.aura_enchant.as_ref().and_then(|enchant| enchant.predicate.as_ref())
                        .is_some_and(|predicate| predicate.types_all.contains(required_type)
                            || predicate.types_any.as_slice() == [*required_type]));
                if catalog.schema_version() != 6 || !valid || !aura || *amount == 0
                    || *required_type != CardType::Artifact || mode.is_some() || ability.has_mode_shape()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("attachment controller damage needs its exact artifact Aura end step"));
                }
            }
            if let Operation::DamageSourceAttachment { amount } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;

                let valid = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                }) || matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                    && matches!(sub.timing, Timing::Step {
                        step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), ..
                    }));
                let aura = catalog.card_for_ability(&ability.id).is_some_and(|card|
                    card.aura_enchant.as_ref().is_some_and(|enchant| enchant.predicate.is_some()));
                if catalog.schema_version() < 6 || !valid || !aura || *amount == 0
                    || mode.is_some() || ability.has_mode_shape() || ability.costs.is_some()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("attachment damage requires one Aura self-entry or upkeep trigger"));
                }
            }
            if matches!(operation, Operation::DamageEntrantWithDinosaurPower) {
                use np_program_mechanics::artifacts::{CardType, ControllerRelation, ObjectPredicate, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
                use np_game_types::object::Zone;

                let expected = ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController,
                    ..Default::default() };
                let typed = matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                        && sub.cardinality == Cardinality::EachMember && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Other, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &expected)));
                let legacy = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::EnteredBattlefield { predicate }
                } if *predicate == (ObjectPredicate { exclude_source: true, ..expected }));
                if catalog.schema_version() < 6 || !(typed || legacy) || mode.is_some() || ability.has_mode_shape()
                    || ability.costs.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("Dinosaur damage rider requires the exact other controlled creature"));
                }
            }
            if let Operation::DamageEntryObject { amount } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing, ZoneTiming};

                let entrant = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::EnteredBattlefield { .. }
                        | TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Zone { transition: ZoneTiming::Enter, .. },
                            cardinality: Cardinality::EachMember, ..
                        }),
                });
                if catalog.schema_version() < 6 || !entrant || *amount == 0
                    || mode.is_some() || ability.has_mode_shape() || ability.costs.is_some()
                    || !targets.is_empty() || !target_groups.is_empty()
                    || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("entrant damage requires one untargeted entry occurrence"));
                }
            }
            if let Operation::DamageBlockCounterpart { amount } = operation {
                use np_program_mechanics::artifacts::TriggerEvent;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};

                let pair = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::BlockCounterpartPair { counterpart: None }
                            | Timing::BecomesBlockedBy { blocker: Some(_) },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    })
                });
                if !pair || *amount == 0
                    || mode.is_some()
                    || ability.has_mode_shape()
                    || ability.costs.is_some()
                    || !targets.is_empty()
                    || !target_groups.is_empty()
                    || !path.children().is_empty()
                    || instructions.len() != 1
                {
                    return Err(invalid_artifact(
                        "block counterpart damage requires a single untargeted per-pair trigger",
                    ));
                }
            }
            if matches!(operation, Operation::CreaturePowerDamageBy {
                mode: np_program_mechanics::combat_spec::CreatureDamageMode::DoublePower, ..
            }) || (matches!(operation, Operation::CreaturePowerDamage {
                mode: np_program_mechanics::combat_spec::CreatureDamageMode::DoublePower, ..
            }) && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty())) {
                return Err(invalid_artifact("double power requires a schema 6 two-target spell body"));
            }
            if let Operation::TombChoice { room } = operation {
                let reference = np_program_mechanics::vocabulary::dungeon::tomb_room_reference(*room);
                if catalog.schema_version() < 6 || mode.is_some()
                    || !path.children().is_empty() || !target_groups.is_empty()
                    || !targets.is_empty() || ability.costs.is_some() || ability.has_mode_shape()
                    || instructions.len() != 1
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::DungeonRoom { room: actual },
                    } if *actual == reference)
                    || !dungeon_room(catalog, reference).is_some_and(|(_, program)| program == ability)
                {
                    return Err(invalid_artifact("Tomb choice requires its exact room program"));
                }
            }
            if matches!(operation, Operation::SoulbondChoice)
                && (mode.is_some()
                    || !path.children().is_empty()
                    || instructions != [Operation::SoulbondChoice]
                    || !targets.is_empty()
                    || ability.costs.is_some()
                    || !matches!(&ability.kind, AbilityKind::Triggered { event } if event.soulbond_role().is_some()))
            {
                return Err(invalid_artifact(
                    "soulbond requires its exact untargeted entry trigger and one choice",
                ));
            }
            if catalog.schema_version() < 5 && catalog.operation_requires_v5(operation) {
                return Err(invalid_artifact(
                    "effect operand requires artifact schema 5",
                ));
            }
            if let Operation::SelectFromHand {
                instruction: np_program_mechanics::artifacts::HandSelection::RecruitDiscard { token }
            } = operation {
                let exact_sequence = matches!(instructions,
                    [Operation::Sequence { body }] if body.len() == 2
                        && matches!(body[0],Operation::Draw { amount:1 }) && &body[1] == operation);
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. })
                    || mode.is_some() || !targets.is_empty() || !target_groups.is_empty()
                    || !exact_sequence || path.children().len() != 1 || token.is_empty()
                {
                    return Err(invalid_artifact("recruit requires one draw then its private discard"));
                }
            }
            let root = &instructions[path.root()];
            let announced_x_control_copy = catalog.schema_version() == 6 && mode.is_none()
                && ordered_leaves::is_announced_x_creature_control_copy(ability, targets, root);
            if matches!(operation, Operation::SpellAscend)
                && (path.root() != 0 || !path.children().is_empty() || mode.is_some())
            {
                return Err(invalid_artifact("spell ascend must be the first top-level instruction"));
            }
            if matches!(operation, Operation::CounterUnlessPaidAmount { result: Some(_), .. }
                | Operation::EntrantPower { .. })
                && (!path.children().is_empty() || instructions.len() != 1 || mode.is_some())
            {
                return Err(invalid_artifact("event or conditional payment must be a sole root"));
            }
            if matches!(operation, Operation::Haunt { .. }) {
                use np_program_mechanics::artifacts::{ObjectPredicate, TargetRequirement, TriggerEvent};
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
                use np_game_types::object::Zone;
                let source_death = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                        limit: None, intervening: None,
                        timing: Timing::Zone {
                            transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                            predicate, token: None, mana_value_at_most: None, equipped: None,
                        },
                    }),
                } if predicate == &(ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }));
                let creature = matches!(targets, [TargetRequirement::Creature])
                    || matches!(targets, [TargetRequirement::Object { predicate }]
                        if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_any: vec![np_program_mechanics::artifacts::CardType::Creature], ..Default::default() })
                        || *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                            types_all: vec![np_program_mechanics::artifacts::CardType::Creature], ..Default::default() }));
                if catalog.schema_version() < 6 || !source_death || !creature
                    || !target_groups.is_empty() || ability.has_mode_shape()
                    || mode.is_some() || !path.children().is_empty() || instructions.len() != 1
                {
                    return Err(invalid_artifact("haunt requires one creature target on a solitary self-death trigger"));
                }
                catalog.validate_operation(operation)?;
            }
            if matches!(operation, Operation::ExileDeathForReflexive { .. })
                && !(matches!(root, Operation::OptionalControlled { .. })
                    && path.children().len() == 1 && instructions.len() == 1 && mode.is_none())
            {
                return Err(invalid_artifact("death exile must be a single optional payment"));
            }
            if matches!(operation, Operation::ExileDistinctControllerTargets) {
                return Err(invalid_artifact("per-opponent exile requires the generated death trigger"));
            }
            if let Operation::Library { instruction: np_program_mechanics::artifacts::LibraryInstruction::Parley { reward } } = operation
                && reward.token().is_some_and(|token| catalog.token(token).is_none())
            {
                return Err(invalid_artifact("public reveal reward lacks its catalog token"));
            }
            if let Operation::Conditional {
                condition: np_program_mechanics::artifacts::instruction_path::EffectCondition::NamedHandCastAfterAnother { name }, ..
            } = operation
                && (catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || !ordered_leaves::is_named_hand_cast_win(ability, operation)
                    || !catalog.card_for_ability(&ability.id).is_some_and(|card|
                        card.layout == np_program_mechanics::artifacts::CardLayout::Single
                            && card.card_types == [np_program_mechanics::artifacts::CardType::Sorcery]
                            && card.name == *name))
            {
                return Err(invalid_artifact("named hand cast is bound to its exact spell and fallback"));
            }
            if matches!(operation, Operation::Conditional {
                condition: np_program_mechanics::artifacts::instruction_path::EffectCondition::OtherSpellCastThisTurn, ..
            }) && (catalog.schema_version() < 6 || mode.is_some() || !path.children().is_empty()
                || !ordered_leaves::has_damage_then_other_cast_draw(ability, targets, operation))
            {
                return Err(invalid_artifact("other-spell condition lacks its fixed damage and draw spell body"));
            }
            if matches!(operation, Operation::Conditional {
                condition: np_program_mechanics::artifacts::instruction_path::EffectCondition::AnnouncedXAtLeast { .. }, ..
            }) && !announced_x_control_copy
                && (catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                    || !ordered_leaves::has_damage_then_announced_scry(ability, targets, operation))
            {
                return Err(invalid_artifact("announced X threshold lacks its exact paid spell body"));
            }
            if matches!(operation, Operation::OptionalControlled { optional }
                if matches!(optional.body.as_slice(), [Operation::PlaceCountersOnSetAmount {
                    amount: np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                        np_program_mechanics::artifacts::quantity::BoundAmountRef::CommittedEventAmount),
                    ..
                }]))
                && np_program_mechanics::vocabulary::optional_result::result_limit(ability).is_none()
            {
                return Err(invalid_artifact("optional committed counter set lacks its usage rule"));
            }
            if let Operation::OptionalControlled { optional } = operation
                && optional.is_optional_creature_reveal_draw()
                && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || !path.children().is_empty() || !targets.is_empty() || !target_groups.is_empty()
                    || mode.is_some()
                    || !matches!(instructions, [
                        Operation::Library { instruction: np_program_mechanics::artifacts::LibraryInstruction::Scry { count: 3 } },
                        effect,
                    ] if effect == operation))
            {
                return Err(invalid_artifact("optional creature reveal requires its preceding scry"));
            }
            if let Operation::CreateTokenDynamicPT {
                amount, power_expr, toughness_expr, recipient, tapped, attacking, cleanup, ..
            } = operation {
                use np_program_mechanics::artifacts::{CardType, Keyword, ObjectPredicate};
                use np_program_mechanics::artifacts::damage_filter::{
                    DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
                };
                use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
                let captured = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
                if (power_expr.as_ref() == Some(&captured) || toughness_expr.as_ref() == Some(&captured))
                    && (catalog.schema_version() != 6 || mode.is_some() || !path.children().is_empty()
                        || instructions != std::slice::from_ref(operation) || ability.has_mode_shape()
                        || !targets.is_empty() || !target_groups.is_empty()
                        || *amount != AmountExpr::Fixed(1)
                        || power_expr.as_ref() != Some(&captured) || toughness_expr.as_ref() != Some(&captured)
                        || recipient.is_some() || *tapped || *attacking || cleanup.is_some()
                        || !matches!(&ability.kind, AbilityKind::Triggered {
                            event: np_program_mechanics::artifacts::TriggerEvent::DamageDealtFiltered {
                                filter: DamageDealtFilter {
                                    combat_only: Some(true),
                                    source_relation: DamageSourceRelation::ControlledBySourceController,
                                    recipient: DamageRecipientFilter::Player,
                                    source_predicate: Some(predicate), amount_min: None,
                                    amount_exact: None, source_power_above_base: None,
                                }, batch: true, limit: None, intervening: None,
                            },
                        } if (predicate.zones.is_empty() || predicate.zones == [np_game_types::object::Zone::Battlefield])
                            && *predicate == (ObjectPredicate {
                                zones: predicate.zones.clone(), types_all: vec![CardType::Creature],
                                keywords_all: vec![Keyword::Trample], ..Default::default()
                            })))
                {
                    return Err(invalid_artifact("damage-sized token requires its exact trample damage cohort"));
                }
            }
            if matches!(operation, Operation::TransformSubtypeSet { .. }) {
                use np_program_mechanics::artifacts::instruction::{
                    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
                };
                use np_program_mechanics::artifacts::prevention_scope::DamagePreventionScope;
                let expected = DamagePreventionScope {
                    source_characteristics_all: vec!["creature".into()],
                    source_characteristics_none: vec!["werewolf".into(), "wolf".into()],
                    ..Default::default()
                };
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || !targets.is_empty() || !target_groups.is_empty() || mode.is_some()
                    || !path.children().is_empty() || path.root() != 0
                    || !matches!(instructions, [first, Operation::CreateDamagePreventionShield {
                        subject: DamagePreventionSubject::Any, mode: DamagePreventionMode::All,
                        damage_kind: DamagePreventionKind::Combat, application_group: None,
                        scope: Some(scope), aftermath: None,
                    }] if first == operation && *scope == expected)
                {
                    return Err(invalid_artifact("mass transform requires its intrinsic untargeted combat shield"));
                }
            }
            if matches!(operation, Operation::Library {
                instruction: np_program_mechanics::artifacts::LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals,
            }) && (!path.children().is_empty() || mode.is_some() || !targets.is_empty()
                || !target_groups.is_empty()
                || !catalog.face_for_ability(&ability.id).is_some_and(|face| {
                    face.aura_enchant.is_some_and(|spec| spec.player == Some(np_program_mechanics::artifacts::attachment::PlayerEnchant::Any))
                }))
            {
                return Err(invalid_artifact("graveyard-arrival mill needs its authored player Aura"));
            }
            if matches!(operation, Operation::OfferOptionalPayment {
                cost: np_program_mechanics::artifacts::instruction::OptionalPaymentCost::PayEnergyForTargetManaValue,
                ..
            }) {
                validate_ordered_leaf(
                    ability,
                    targets,
                    operation,
                    path.children().len(),
                    instructions.len() > 1,
                    catalog.schema_version(),
                )?;
            }
            let ordered = matches!(
                root,
                Operation::Library { .. }
                    | Operation::Sequence { .. }
                    | Operation::Conditional { .. }
            );
            let departed_name = np_program_mechanics::vocabulary::zone_results::is_departed_name_search(root);
            if matches!(operation, Operation::SearchDepartedNameAcrossZones { .. })
                && (!departed_name || catalog.schema_version() < 6 || mode.is_some()
                    || !target_groups.is_empty() || !matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [target] if target.is_battlefield_object())
                    || instructions.len() != 1)
            {
                return Err(invalid_artifact("named multizone exile search needs the exact prior target move"));
            }
            let graveyard_life_or_draw = np_program_mechanics::vocabulary::zone_results::graveyard_creature_life_or_draw(root);
            if graveyard_life_or_draw && (catalog.schema_version() < 6 || mode.is_some()
                || !target_groups.is_empty() || !matches!(ability.kind, AbilityKind::Spell)
                || !matches!(targets, [target] if target.is_graveyard_object())
                || instructions.len() != 1)
            {
                return Err(invalid_artifact("graveyard life or draw requires a spell with one graveyard target"));
            }
            let graveyard_result = graveyard_life_or_draw
                || catalog.schema_version() >= 5 && np_program_mechanics::vocabulary::zone_results::is_creature_exile_body(root);
            let mut graveyard_token_condition = false;
            if let Operation::Conditional {
                condition: condition @ np_program_mechanics::artifacts::instruction_path::EffectCondition::PriorZoneCardType { .. },
                ..
            } = operation
                && let Some(token) = zone_results::graveyard_creature_exile_token(root)
            {
                use np_program_mechanics::artifacts::{ActivationAccess, ActivationResult, ActivationTiming, ObjectPredicate, TargetRequirement};
                use np_program_mechanics::artifacts::object_predicate::SeatRelation;
                use np_game_types::object::Zone;
                let any_graveyard = ObjectPredicate {
                    zones: vec![Zone::Graveyard], ..Default::default()
                };
                let opponent_graveyard = ObjectPredicate {
                    owner: Some(SeatRelation::Opponent), ..any_graveyard.clone()
                };
                let declared_target = matches!(targets,
                    [TargetRequirement::Object { predicate }] if *predicate == any_graveyard
                ) || matches!(targets,
                    [TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None }]
                        if *predicate == opponent_graveyard || *predicate == any_graveyard
                );
                if catalog.schema_version() < 6 || instructions.len() != 1 || mode.is_some()
                    || !target_groups.is_empty() || !declared_target
                    || !matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && activation.timing == ActivationTiming::Priority
                            && activation.result == ActivationResult::Stack)
                    || !catalog.token(token).is_some_and(|card| zone_results::admitted_graveyard_creature_token(card, |t| catalog.is_exact_ability_token_for_pack(t, 6)))
                {
                    return Err(invalid_artifact("graveyard creature token requires one public graveyard target and a fixed creature token"));
                }
                condition.validate()?;
                graveyard_token_condition = true;
            }
            let prior_zone_sequence = catalog.schema_version() >= 6
                && np_program_mechanics::vocabulary::zone_results::prior_zone_permanent_condition_target(root).is_some();
            let prior_zone_flat = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            np_program_mechanics::artifacts::instruction_path::EffectCondition::PriorZonePermanentCard {
                                slot, ..
                            },
                        ..
                    } if path
                        .root()
                        .checked_sub(1)
                        .and_then(|index| instructions.get(index))
                        .is_some_and(|prev| matches!(
                            prev,
                            Operation::Exile { target }
                                | Operation::Destroy { target }
                                | Operation::ReturnToHand { target }
                                | Operation::ShuffleTargetIntoOwnerLibrary { target }
                                if target == slot
                        ))
                );
            let return_draw = np_program_mechanics::vocabulary::zone_results::return_to_hand_draw_condition(root);
            if let Some((_, check)) = return_draw {
                use np_program_mechanics::artifacts::instruction_path::ReturnToHandCheck;
                use np_game_types::object::Zone;
                use np_program_mechanics::artifacts::{CardType, TargetRequirement};
                let target_matches = match check {
                    ReturnToHandCheck::ControlledByActor =>
                        matches!(targets, [TargetRequirement::Object { predicate }]
                            if predicate.zones == [Zone::Battlefield]
                                && predicate.types_none.contains(&CardType::Land)),
                    ReturnToHandCheck::GraveyardCardSubtype { .. } =>
                        matches!(targets, [target @ TargetRequirement::OwnGraveyard { .. }]
                            if target.is_graveyard_creature_card()),
                };
                if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
                    || mode.is_some() || !target_groups.is_empty() || instructions.len() != 1 || !target_matches
                {
                    return Err(invalid_artifact("return draw requires the exact authored spell and object target"));
                }
            }
            if matches!(operation, Operation::Conditional {
                condition: np_program_mechanics::artifacts::instruction_path::EffectCondition::ReturnToHandResult { .. }, ..
            }) && return_draw.is_none() {
                return Err(invalid_artifact("return condition lacks its own prior owner-hand move"));
            }
            let prior_zone_result = prior_zone_sequence || prior_zone_flat || return_draw.is_some();
            let public_condition_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            np_program_mechanics::artifacts::instruction_path::EffectCondition::PublicCondition(_),
                        ..
                    }
                );
            let paid_kicker_v6_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::Conditional {
                        condition:
                            np_program_mechanics::artifacts::instruction_path::EffectCondition::PaidKicker,
                        ..
                    }
                );
            let paid_kicker_general_child = paid_kicker_v6_root
                && !path.children().is_empty()
                && !matches!(
                    operation,
                    Operation::Library { .. }
                        | Operation::Conditional { .. }
                        | Operation::Sequence { .. }
                        | Operation::Draw { .. }
                        | Operation::DrawFor { .. }
                        | Operation::DiscardDrawUpTo { .. }
                        | Operation::GainLife { .. }
                        | Operation::AddCounters { .. }
                        | Operation::AddSourceCounters { .. }
                        | Operation::AddCountersAmount { .. }
                        | Operation::AddSourceCountersAmount { .. }
                );
            if ordered
                && !graveyard_result
                && !departed_name
                && !announced_x_control_copy
                && !graveyard_token_condition
                && !prior_zone_result
                && !public_condition_root
                && !paid_kicker_general_child
            {
                if catalog.schema_version() < 4 {
                    return Err(invalid_artifact(
                        "ordered and library operands require the current artifact version",
                    ));
                }
                validate_ordered_leaf(
                    ability,
                    targets,
                    operation,
                    path.children().len(),
                    instructions.len() > 1,
                    catalog.schema_version(),
                )?;
                if matches!(
                    operation,
                    Operation::TapTarget { .. }
                        | Operation::UntapTarget { .. }
                        | Operation::ModifyTargetSubtypes { .. }
                        | Operation::ModifyTargetCharacteristics { .. }
                        | Operation::GainControl { .. }
                        | Operation::GiveControl { .. }
                        | Operation::DestructionBatch { .. }
                        | Operation::Detain { .. }
                        | Operation::Suspect { .. }
                        | Operation::OfferModularCounterTransfer { .. }
                        | Operation::ProhibitNextUntap { .. }
                        | Operation::TapTargetWhileSourceRemainsTapped { .. }
                        | Operation::CreateToken {
                            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                            ..
                        }
                ) && !matches!(root, Operation::Sequence { .. })
                {
                    return Err(invalid_artifact(
                        "ordered tap, untap, subtype modify, gain control, destruction batch, detain, suspect, untap prohibition, and targeted token children require a sequence",
                    ));
                }
                if catalog.schema_version() >= 6
                    && !path.children().is_empty()
                    && matches!(root, Operation::Sequence { .. })
                {
                    if operation.target_slot().is_some()
                        || matches!(
                            operation,
                            Operation::CreateToken {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::CreateTokenAmount {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::CreateTokenDynamicPT {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::CreateTokenCopy {
                                recipient: Some(RecipientRef::AnnouncedTarget { .. }),
                                ..
                            } | Operation::GiveControl { .. }
                            | Operation::ExchangePermanentControl { .. }
                        )
                    {
                        let seq_prev = if matches!(operation, Operation::GiveControl { .. })
                            && let [child] = path.children()
                            && let Some(slot) = usize::from(child.slot).checked_sub(1)
                        {
                            child.branch.body(root).and_then(|body| body.get(slot))
                        } else {
                            None
                        };
                        validate_target_reference(
                            catalog,
                            ability,
                            targets,
                            target_groups,
                            operation,
                            seq_prev,
                            None,
                        )?;
                        target_used = true;
                    }
                    if let Some(token) = operation.token_definition()
                        && catalog.token(token).is_none()
                    {
                        return Err(invalid_artifact(format!(
                            "ability {} has no token definition for {token}",
                            ability.id
                        )));
                    }
                }
            }
            if public_condition_root
                && path.children().is_empty()
                && let Operation::Conditional {
                    condition:
                        condition @ np_program_mechanics::artifacts::instruction_path::EffectCondition::PublicCondition(_),
                    then_body,
                    else_body,
                } = operation
            {
                condition.validate()?;
                fn check_target_slots(
                    cond: &np_program_mechanics::artifacts::quantity::PublicCondition,
                    target_count: usize,
                ) -> Result<(), Error> {
                    use np_program_mechanics::artifacts::quantity::PublicCondition;
                    match cond {
                        PublicCondition::TargetMatches { slot, .. }
                        | PublicCondition::TargetEnteredThisTurn { slot }
                        | PublicCondition::TargetCharacteristicAtMost { slot, .. }
                        | PublicCondition::OriginalTargetControllerEqualsResolver { slot, .. } => {
                            if usize::from(*slot) >= target_count {
                                return Err(invalid_artifact(
                                    "target-slot public condition exceeds ability target count",
                                ));
                            }
                        }
                        PublicCondition::All { conditions }
                        | PublicCondition::Any { conditions } => {
                            for child in conditions {
                                check_target_slots(child, target_count)?;
                            }
                        }
                        _ => {}
                    }
                    Ok(())
                }
                let np_program_mechanics::artifacts::instruction_path::EffectCondition::PublicCondition(inner) = condition else {
                    unreachable!()
                };
                check_target_slots(inner, targets.len())?;
                if matches!(inner, np_program_mechanics::artifacts::quantity::PublicCondition::ControllerIsMonarch)
                    && then_body.iter().chain(else_body).any(ordered_leaves::is_grouped_player_mill)
                    && (!targets.is_empty() || mode.is_some() || instructions != std::slice::from_ref(operation)
                        || !ordered_leaves::has_upkeep_monarch_target_group_mill(ability, then_body, else_body))
                {
                    return Err(invalid_artifact("monarch mill lacks its exact upkeep and announced player group"));
                }
                if !is_resolving_kind(&ability.kind)
                    || (then_body.is_empty() && else_body.is_empty())
                    || (then_body
                        .iter()
                        .chain(else_body.iter())
                        .any(|child| matches!(child, Operation::Conditional { .. }))
                        && !is_landfall_ordinal_ladder(ability, operation))
                {
                    return Err(invalid_artifact(
                        "public condition requires a resolving frame, non-empty branch, and no nested conditional",
                    ));
                }
            }
            if prior_zone_result
                && let Operation::Conditional {
                    condition:
                        condition @ np_program_mechanics::artifacts::instruction_path::EffectCondition::PriorZonePermanentCard {
                            slot, ..
                        },
                    then_body,
                    else_body,
                } = operation
            {
                condition.validate()?;
                if !(is_spell_or_triggered(&ability.kind) || stack_activation(&ability.kind))
                    || usize::from(*slot) >= targets.len()
                    || (then_body.is_empty() && else_body.is_empty())
                {
                    return Err(invalid_artifact(
                        "prior-zone permanent condition requires a resolving frame, bound target slot, and non-empty branch",
                    ));
                }
            }
            let v6_branch_root = catalog.schema_version() >= 6
                && matches!(
                    root,
                    Operation::OfferOptionalManaPayment { .. } | Operation::OfferFlexibleManaPayment { .. }
                        | Operation::OfferOptionalPayment { .. }
                        | Operation::CollectiveSourceDamage { .. } | Operation::ChooseOption { .. }
                        | Operation::CounterStackFollowup { .. }
                        | Operation::CounterUnlessPaidAmount { result: Some(_), .. }
                        | Operation::Conditional {
                            condition:
                                np_program_mechanics::artifacts::instruction_path::EffectCondition::PaidKicker,
                            ..
                        }
                );
            if path.children().is_empty()
                || matches!(root, Operation::OptionalControlled { .. })
                || prior_zone_result
                || public_condition_root
                || v6_branch_root
                || announced_x_control_copy
            {
                let previous = if (public_condition_root || v6_branch_root)
                    && !path.children().is_empty()
                {
                    if let [child] = path.children()
                        && let Some(slot) = usize::from(child.slot).checked_sub(1)
                    {
                        child.branch.body(root).and_then(|body| body.get(slot))
                    } else if matches!(root, Operation::CounterStackFollowup { .. }
                        | Operation::CounterUnlessPaidAmount { result: Some(_), .. }) {
                        Some(root)
                    } else if public_condition_root && path.children().len() == 1 {
                        path.root()
                            .checked_sub(1)
                            .and_then(|index| instructions.get(index))
                    } else {
                        None
                    }
                } else {
                    path.root()
                        .checked_sub(1)
                        .and_then(|index| instructions.get(index))
                };
                let enclosing_choose_target = if catalog.schema_version() >= 6 {
                    enclosing_choose_option_target(root, path)
                } else {
                    None
                };
                target_used |= validate_root(
                    catalog,
                    ability,
                    targets,
                    instructions,
                    target_groups,
                    operation,
                    previous,
                    enclosing_choose_target,
                )?;
            }
            normalize_with_controller_damage_authority(
                operation.clone(),
                catalog.schema_version() < 6 || is_self_tap(&ability.kind),
                |op| catalog.validate_operation(op),
            )
        })();
        match checked {
            Ok(operand) => result.push(AdmittedInstruction {
                path: path.clone(),
                operand,
            }),
            Err(error) => failures.push(AdmissionFailure::instruction(path, error)),
        }
    });
    if let Err(error) = topology {
        failures.push(AdmissionFailure::body(invalid_artifact(error)));
    }
    if failures.is_empty()
        && let Err(error) = validate_target_use(catalog, ability, targets, target_used)
    {
        failures.push(AdmissionFailure::body(error));
    }
    if failures.is_empty() {
        Ok(result)
    } else {
        Err(failures)
    }
}

pub(crate) fn dungeon_room<C: AdmissionHost>(
    catalog: &C,
    room: DungeonRoomRef,
) -> Option<(&CardDefinition, &AbilityDefinition)> {
    if usize::from(room.index) >= room.dungeon.room_count() {
        return None;
    }
    let card = catalog.card(room.dungeon.oracle_id())?;
    let a = card.abilities.get(usize::from(room.index))?;
    (card.card_types == [CardType::Dungeon]
        && matches!(&a.kind, AbilityKind::Triggered { event: TriggerEvent::DungeonRoom { room: expected } } if *expected == room))
        .then_some((card, a))
}

#[cfg(test)]
mod test_support;
#[cfg(test)]
mod tests;
