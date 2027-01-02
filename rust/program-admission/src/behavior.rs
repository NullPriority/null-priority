use super::{invalid_artifact, stack_activation, AdmissionHost};
use np_program_mechanics::event_spec as events;
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming,
    ControllerRelation, Keyword, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
    TriggerEvent,
};
use np_game_types::object::Zone;
use np_game_types::error::Error;
use super::ordered_leaves::life_batch_recipients_admitted;
use super::predicates::{
    battlefield_creature, battlefield_only, is_creature_token,
    is_defending_player_occurrence_binding, is_granted_equip, is_occurrence_controller_binding,
    is_resolving_kind, is_self_death, is_spell_or_triggered, subtype_only_selection_v6,
    validate_battlefield_predicate,
};

pub(super) fn validate_behavior<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    target_groups: &[np_program_mechanics::artifacts::action_targets::TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    super::selected_players::validate(catalog, ability, targets, target_groups, operation)?;
    if matches!(operation, Operation::CreateDamagePreventionShield {
        subject: np_program_mechanics::artifacts::instruction::DamagePreventionSubject::Any,
        mode: np_program_mechanics::artifacts::instruction::DamagePreventionMode::Amount { .. },
        ..
    }) {
        use np_program_mechanics::artifacts::ActivationAccess;
        let exact_activation = matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority
                && activation.result == ActivationResult::Stack
                && activation.cost.mana.generic == 2 && activation.cost.mana.colored == [0; 6]
                && !activation.cost.reserves_source() && !activation.cost.has_non_mana_payment()
                && activation.spend_restriction.is_none() && activation.requirements.is_empty());
        if catalog.schema_version() < 6 || !exact_activation || !targets.is_empty()
            || !target_groups.is_empty() || ability.has_mode_shape() || ability.costs.is_some()
            || ability.instructions.as_slice() != std::slice::from_ref(operation)
        {
            return Err(invalid_artifact("source prevention pool requires its untargeted battlefield mana price"));
        }
    }
    if matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(sub),
    } if matches!(sub.timing, events::Timing::Library {
        action: events::LibraryTiming::OwnLibrarySearcher, ..
    })) && (matches!(operation, Operation::ChooseCardsApnap { selection }
        if selection.players == RecipientRef::ContextPlayer)
        || matches!(operation, Operation::LifeBatch { batch }
            if batch.losers == RecipientRef::ContextPlayer))
    {
        use np_program_mechanics::artifacts::{ApnapAction, ApnapZone, CardType};
        use np_program_mechanics::artifacts::quantity::AmountExpr;
        use np_program_mechanics::artifacts::recipient::CompanionGain;
        if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
            || !ability.modes.is_empty()
            || !matches!(ability.instructions.as_slice(),
                [Operation::ChooseCardsApnap { selection }, Operation::LifeBatch { batch }]
                if selection.players == RecipientRef::ContextPlayer
                    && selection.action == ApnapAction::Sacrifice
                    && selection.zone == ApnapZone::Battlefield
                    && selection.count == 1 && selection.count_expr.is_none()
                    && selection.minimum.is_none() && selection.alternative_discard.is_none()
                    && !selection.hidden && selection.predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    })
                    && batch.losers == RecipientRef::ContextPlayer
                    && matches!(batch.amount, AmountExpr::Fixed(1..))
                    && matches!(batch.gain, CompanionGain::None))
        {
            return Err(invalid_artifact("library searcher needs a mandatory creature sacrifice followed by independent life loss"));
        }
    }
    if let Some(token) = operation.token_definition()
        && catalog.token(token).is_none()
    {
        return Err(invalid_artifact(format!(
            "ability {} has no token definition for {token}",
            ability.id
        )));
    }
    if let AbilityKind::Triggered { event } = &ability.kind
        && let Some(reflexive) = event.subscriptions().iter().find_map(|sub| match sub.timing {
            events::Timing::SelfEnlisted { reflexive } => Some(reflexive),
            _ => None,
        })
    {
        use np_program_mechanics::artifacts::{LibraryInstruction, quantity::{
            AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
        }};
        let exact_body = if reflexive {
            matches!(operation, Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power, read: ObjectRead::CurrentOrDeparture,
                }),
                toughness: AmountExpr::Fixed(0), keywords,
            } if keywords.is_empty())
        } else {
            matches!(operation, Operation::Library { instruction: LibraryInstruction::Scry { count: 1..=3 } })
        };
        if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
            || ability.has_mode_shape() || ability.costs.is_some() || !exact_body
            || ability.instructions.as_slice() != std::slice::from_ref(operation)
            || !matches!(event, TriggerEvent::Subscription(_))
        {
            return Err(invalid_artifact("Enlist needs its exact untargeted source-bound result"));
        }
    }
    match operation {
        Operation::SelectFromHand { instruction:np_program_mechanics::artifacts::HandSelection::PutAttacking { .. } } => {
            use np_program_mechanics::event_spec::{AttackSubject,Cardinality,SourceRoster,Timing};
            let exact = matches!(&ability.kind,AbilityKind::Triggered {event}
                if matches!(event,TriggerEvent::SelfAttacked) || matches!(event.subscriptions(),[sub]
                    if sub.source==SourceRoster::Battlefield && sub.cardinality==Cardinality::EachMember
                        && sub.intervening.is_none() && sub.limit.is_none() && matches!(sub.timing,
                            Timing::Attack {subject:AttackSubject::Source | AttackSubject::SourceWithMinTotalPower {minimum:6}})));
            if catalog.schema_version()!=6 || !exact || !targets.is_empty() || !target_groups.is_empty()
                || ability.has_mode_shape() || ability.instructions.as_slice()!=std::slice::from_ref(operation)
            { return Err(invalid_artifact("attacking hand entry needs the exact declaring trigger")); }
        }
        Operation::SelectFromHand {
            instruction:np_program_mechanics::artifacts::HandSelection::ShuffleSelectedThenDraw,
        } => {
            if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                || ability.has_mode_shape() || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || !matches!(&ability.kind, AbilityKind::Activated {activation}
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack && activation.cost.sacrifice_source)
            {
                return Err(invalid_artifact("selected hand shuffle requires its exact sacrificed source"));
            }
        }
        Operation::SelectFromHand {
            instruction: np_program_mechanics::artifacts::HandSelection::BottomThenDraw { all, event_player, draw_offset },
        } => {
            use np_program_mechanics::artifacts::trigger::PlayerRelation;
            use np_game_types::turn::Step;
            let correct_source = match (&ability.kind, *all, *event_player, *draw_offset) {
                (AbilityKind::Spell, false, false, 1) => true,
                (AbilityKind::Triggered { event: TriggerEvent::SpellCast { predicate } }, true, false, 0) => {
                    predicate == &ObjectPredicate {
                        controller: np_program_mechanics::artifacts::ControllerRelation::ContextController,
                        zones: vec![Zone::Stack], ..Default::default()
                    }
                }
                (AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }, true, true, 0) => {
                    sub.source == events::SourceRoster::Battlefield
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(sub.timing, events::Timing::Step {
                            step: Step::Draw,
                            player: events::StepPlayer::Controller(PlayerRelation::Any),
                            only_first_postcombat_main: false,
                        })
                }
                _ => false,
            };
            if catalog.schema_version() < 6 || !correct_source || !targets.is_empty()
                || !target_groups.is_empty() || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("bottom-and-draw requires a single exact hand redraw source"));
            }
        }
        Operation::CounterAbilityAndDestroySource => {
            if !matches!(ability.kind, AbilityKind::Triggered {
                event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield
            }) || !matches!(targets, [target] if target.is_artifact_or_enchantment_ability())
                || !matches!(ability.instructions.as_slice(), [Operation::CounterAbilityAndDestroySource])
                || !ability.modes.is_empty()
            {
                return Err(invalid_artifact("countered-source destruction requires a single entry trigger"));
            }
        }
        Operation::ChooseOption { .. } if operation.is_announced_x_color_damage_choice() => {
            if catalog.schema_version() != 6 || !matches!(ability.kind, AbilityKind::Spell)
                || !targets.is_empty() || !target_groups.is_empty() || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || ability.costs.as_ref() != Some(&np_program_mechanics::artifacts::CostSpec {
                    x_units: 1, ..Default::default()
                })
            {
                return Err(invalid_artifact("color cohort damage needs an untargeted exact X spell"));
            }
        }
        Operation::ChooseOption { .. } if operation.is_target_color_choice() => {
            if catalog.schema_version() < 6 || !super::stack_activation(&ability.kind)
                || !target_groups.is_empty() || ability.has_mode_shape()
                || !matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.zones == [Zone::Battlefield]
                        && predicate.controller == np_program_mechanics::artifacts::ControllerRelation::ContextController)
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("color choice needs its controlled permanent and exact activation"));
            }
        }
        Operation::ChooseOption { .. } if operation.is_spell_controller_damage_choice()
            && matches!(targets, [TargetRequirement::StackSpell { .. }]) =>
        {
            if catalog.schema_version() < 6
                || !matches!(ability.kind, AbilityKind::Spell)
                || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                || !target_groups.is_empty()
                || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("spell controller damage choice requires one other spell and a single resolution instruction"));
            }
        }
        Operation::AddDoublePlusCountersAndGainLife { target } => {
            if catalog.schema_version() != 6 || *target != 0
                || !matches!(ability.kind, AbilityKind::Spell)
                || targets != [TargetRequirement::Creature] || !target_groups.is_empty()
                || ability.has_mode_shape() || ability.costs.is_some()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("counter growth requires one creature and its full spell body"));
            }
        }
        Operation::CounterSpellIf { .. } => {
            catalog.validate_operation(operation)?;
            if catalog.schema_version() < 6
                || !matches!(ability.kind, AbilityKind::Spell)
                || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
                || !target_groups.is_empty()
                || ability.has_mode_shape()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("conditional counter requires one other spell and a single resolution instruction"));
            }
        }
        Operation::ReturnToHandTargets { targets: slots } if slots.len() > 4 => {
            use np_program_mechanics::artifacts::action_targets::TargetCount;
            if !targets.is_empty()
                || !matches!(target_groups, [group] if group.requirement.is_battlefield_object()
                    && matches!(group.count, TargetCount::Fixed(n) if usize::from(n) == slots.len())
                    && group.division.is_none() && group.division_spec.is_none())
                || !slots.iter().copied().eq(0..slots.len() as u8)
            {
                return Err(invalid_artifact("large permanent bounces require one exact distinct target group"));
            }
        }
        Operation::CounterSpellIfColor { .. } => {
            catalog.validate_operation(operation)?;
            if targets.len() != 1 || !matches!(ability.kind, AbilityKind::Spell) {
                return Err(invalid_artifact("conditional counter needs one resolving spell target"));
            }
        }
        Operation::CounterStackTarget { target, .. }
        | Operation::CounterStackFollowup { target, .. } => {
            if matches!(operation, Operation::CounterStackFollowup { follow_if_uncounterable: true, .. })
                && !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
            {
                return Err(invalid_artifact("counter followup needs one other spell on the stack"));
            }
            let cleaved_counter = catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::CleavedSpell { .. })
                && !ability.has_mode_shape() && ability.costs.is_none() && target_groups.is_empty()
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
                && matches!(ability.instructions.as_slice(), [only]
                    if only == operation && matches!(only, Operation::CounterStackTarget {
                        target: 0,
                        destination: np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
                    }));
            let allowed_kind = cleaved_counter || matches!(ability.kind, AbilityKind::Spell)
                || (catalog.schema_version() >= 6
                    && (matches!(ability.kind, AbilityKind::Triggered { .. })
                        || matches!(
                            &ability.kind,
                            AbilityKind::Activated { activation }
                                if activation.access == np_program_mechanics::artifacts::activation::ActivationAccess::BattlefieldController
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
            if targets.iter().any(np_program_mechanics::artifacts::opponent_attachment_target)
                && !(catalog.schema_version() >= 6
                    && np_program_mechanics::artifacts::opponent_attachment_activation(ability)) =>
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
                                == np_program_mechanics::artifacts::activation::ActivationAccess::BattlefieldController))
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
            if matches!(recipient, Some(RecipientRef::BattlefieldControllers { .. })) {
                return super::result_operands::tokens::qualified_creation_before_destruction(
                    catalog, ability, targets, target_groups, operation,
                );
            }
            if let Some(RecipientRef::AllPlayersExceptTarget { slot }) = recipient {
                if catalog.schema_version() < 6 || *slot != 0
                    || targets != [TargetRequirement::Player] || !ability.target_groups.is_empty()
                    || ability.has_mode_shape() || !matches!(ability.kind, AbilityKind::Spell)
                    || ability.instructions.as_slice() != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("token recipient exclusion requires a spell with exactly one player target"));
                }
                return catalog.validate_operation(operation);
            }
            if recipient.as_ref().is_some_and(|value| {
                !matches!(
                    value,
                    RecipientRef::Controller
                        | RecipientRef::TargetController { .. }
                        | RecipientRef::AllPlayers
                        | RecipientRef::Opponents
                ) && !(catalog.schema_version() >= 6
                    && matches!(value, RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetOwner { slot: 0 }))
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
                && !(catalog.schema_version() >= 6 && *value == RecipientRef::ContextPlayer
                    && matches!(operation, Operation::CreateTokenAmount { amount:
                        np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                            np_program_mechanics::artifacts::quantity::BoundAmountRef::CommittedCastManaValue
                        ), tapped: false, attacking: false, cleanup: None, ..
                    })
                    && targets.is_empty() && target_groups.is_empty()
                    && matches!(ability.instructions.as_slice(),
                        [Operation::CounterContextStack { destination:
                            np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard
                        }, following] if following == operation))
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
                    | AbilityKind::AwakenedSpell { .. }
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
        Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(), [Operation::PlaceCountersOnSet { .. } | Operation::AddEventObjectCounters { .. }]) =>
        {
            use np_program_mechanics::artifacts::instruction::EventCounterBinding;
            use np_program_mechanics::event_spec::{Timing, ZoneTiming};
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("optional event counters need a triggered ability"));
            };
            let timing_ok = match optional.body.as_slice() {
                [Operation::AddEventObjectCounters { binding:EventCounterBinding::CounterObject,.. }] =>
                    matches!(event.subscriptions(),[sub] if matches!(&sub.timing,
                        Timing::Tap { subject:events::SubjectRelation::Source, becomes_tapped:true, .. })),
                _ => matches!(event,TriggerEvent::EnteredBattlefield { .. })
                    || (!event.subscriptions().is_empty() && event.subscriptions().iter().all(|s|
                        matches!(&s.timing, Timing::Zone { transition:ZoneTiming::Enter,.. }
                            | Timing::ZoneFiltered { transition:ZoneTiming::Enter,.. }))),
            };
            if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                || !optional.has_controller_trigger_body() || !timing_ok
            {
                return Err(invalid_artifact("optional counter event does not match its subject"));
            }
        }
        Operation::OptionalControlled { optional } if optional.is_optional_controller_rad() => {
            if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                || !super::predicates::is_controlled_land_entry(&ability.kind)
                || ability.has_mode_shape() || ability.costs.is_some()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("optional rad counters need an untargeted controlled land entry"));
            }
        }
        Operation::CreateTokenWithTemporaryHaste { token, .. } => {
            if !is_resolving_kind(&ability.kind) || !catalog.token(token).is_some_and(is_creature_token) {
                return Err(invalid_artifact("temporary haste requires a resolving creature token effect"));
            }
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
                        step: np_game_types::turn::Step::BeginningCombat,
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
            if matches!(batch.losers, RecipientRef::AnnouncedPlayerSet { .. })
                && (catalog.schema_version() < 6 || !targets.is_empty()
                    || !super::result_operands::exact_drain_and_creature_clauses(ability, target_groups))
            {
                return Err(invalid_artifact("grouped drain needs an exact opponent and independent creature clauses"));
            }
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
            if batch.losers == RecipientRef::OccurrenceOwner {
                use np_program_mechanics::artifacts::quantity::{
                    AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
                };
                use np_program_mechanics::artifacts::{CardType, SeatRelation};
                let exact_entrant_predicate = ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    zones: vec![Zone::Battlefield],
                    owner: Some(SeatRelation::Opponent),
                    types_none: vec![CardType::Land],
                    ..ObjectPredicate::default()
                };
                let bound = matches!(&ability.kind,
                    AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                        if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && match (&sub.timing, &batch.amount) {
                            (events::Timing::Zone { transition: events::ZoneTiming::PutIntoGraveyard, .. },
                                AmountExpr::Fixed(1..)) => true,
                            (events::Timing::Zone {
                                transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Any,
                                predicate, token: None, mana_value_at_most: None, equipped: None,
                            }, AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                                characteristic: PaidObjectCharacteristic::ManaValue,
                                read: ObjectRead::CurrentOrDeparture,
                            })) => *predicate == exact_entrant_predicate
                                && sub.limit.is_none() && sub.intervening.is_none(),
                            _ => false,
                        });
                if !bound || !targets.is_empty() || !target_groups.is_empty()
                    || ability.instructions.len() != 1
                    || !matches!(batch.gain, np_program_mechanics::artifacts::recipient::CompanionGain::None)
                {
                    return Err(invalid_artifact("owner loss lacks one exact permanent occurrence"));
                }
            }
            if batch.losers == RecipientRef::OccurrenceController
                && !is_occurrence_controller_binding(catalog.schema_version(), &ability.kind)
                && !(super::predicates::is_attached_creature_damage_binding(catalog.schema_version(), &ability.kind)
                    && targets.is_empty()
                    && target_groups.is_empty()
                    && ability.instructions.as_slice() == std::slice::from_ref(operation)
                    && matches!(batch.amount, np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                        np_program_mechanics::artifacts::quantity::BoundAmountRef::CommittedEventAmount))
                    && matches!(batch.gain, np_program_mechanics::artifacts::recipient::CompanionGain::None))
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
                        Some(TargetRequirement::OpponentPlayer
                        | TargetRequirement::PlayerLostLifeThisTurn
                        | TargetRequirement::PlayerDamagedBySourceThisTurn)
                    ))
                && !(catalog.schema_version() >= 6 && targets.is_empty()
                    && matches!(ability.instructions.as_slice(), [_, loss, _] if loss == operation)
                    && super::result_operands::exact_player_draw_loss_and_counter(ability, target_groups))
            {
                return Err(invalid_artifact(
                    "scoped life target must name a declared player slot",
                ));
            }
        }
        Operation::ChooseCardsApnap { selection }
            if selection.players == RecipientRef::DeclaredAttack
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } if matches!(sub.timing, events::Timing::Unblocked { .. })) =>
        {
            use np_program_mechanics::artifacts::instruction::OptionalPaymentCost;
            use np_program_mechanics::artifacts::{ApnapAction, ApnapZone};
            let exact_frame = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(events::Subscription {
                    source: events::SourceRoster::Battlefield,
                    timing: events::Timing::Unblocked { subject: events::AttackSubject::Source },
                    cardinality: events::Cardinality::EachMember,
                    limit: None, intervening: None,
                }),
            });
            let exact_body = match (selection.count, ability.instructions.as_slice()) {
                (1, [discard]) => discard == operation,
                (3, [Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller,
                    cost: OptionalPaymentCost::SacrificeSource,
                    mandatory: false, then_body, else_body,
                }]) => then_body.as_slice() == std::slice::from_ref(operation) && else_body.is_empty(),
                _ => false,
            };
            if catalog.schema_version() < 6 || !exact_frame || !exact_body
                || !targets.is_empty() || !target_groups.is_empty() || ability.has_mode_shape()
                || !selection.hidden || selection.zone != ApnapZone::Hand
                || selection.action != ApnapAction::Discard
                || selection.count_expr.is_some() || selection.minimum.is_some()
                || selection.alternative_discard.is_some()
                || selection.predicate != (ObjectPredicate {
                    zones: vec![Zone::Hand], ..ObjectPredicate::default()
                })
            {
                return Err(invalid_artifact("unblocked discard requires its exact private discard body"));
            }
        }
        Operation::ChooseCardsApnap { selection }
            if selection.players == RecipientRef::DeclaredAttack
                && !super::predicates::is_attack_occurrence_binding(catalog.schema_version(), &ability.kind) =>
        {
            use np_program_mechanics::artifacts::{ApnapAction, ApnapZone, CardType};
            let mut expected = ObjectPredicate::default();
            match (selection.zone, selection.action, selection.hidden) {
                (ApnapZone::Hand, ApnapAction::Discard, true) => expected.zones.push(Zone::Hand),
                (ApnapZone::Battlefield, ApnapAction::Sacrifice, false) => {
                    expected.zones.push(Zone::Battlefield);
                    expected.types_all.push(CardType::Land);
                }
                _ => return Err(invalid_artifact("unsupported blocked-attacker selection")),
            }
            if !is_defending_player_occurrence_binding(catalog.schema_version(), &ability.kind)
                || !targets.is_empty() || !target_groups.is_empty() || selection.predicate != expected
                || selection.count != 1 || selection.minimum.is_some() || selection.count_expr.is_some()
                || selection.alternative_discard.is_some()
            {
                return Err(invalid_artifact("defending-player selection lacks its blocked-attacker frame"));
            }
        }
        Operation::CommittedSacrifice { spec } => {
            use np_program_mechanics::artifacts::private_selection::SacrificeFollowup;
            let admitted = match &spec.followup {
                SacrificeFollowup::PowerLifeDraw { .. } => matches!(ability.kind, AbilityKind::Triggered { .. }),
                SacrificeFollowup::TokenPerSacrifice { .. } =>
                    matches!(ability.kind, AbilityKind::Triggered { .. } | AbilityKind::Spell),
                _ => return Ok(()),
            };
            if !admitted || !targets.is_empty() || !target_groups.is_empty() || catalog.schema_version() < 6 {
                return Err(invalid_artifact("committed creature result requires its untargeted frame"));
            }
            spec.validate()?;
        }
        Operation::Library {
            instruction: np_program_mechanics::artifacts::LibraryInstruction::RevealDefendingTopLandToHand,
        } => {
            use np_program_mechanics::event_spec::{AttackSubject, SourceRoster, Timing};
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("defending reveal requires a source attack trigger"));
            };
            let source_attack = matches!(event, TriggerEvent::SelfAttacked)
                || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                    && matches!(sub.timing, Timing::Attack { subject: AttackSubject::Source })
                    && sub.intervening.is_none() && sub.limit.is_none());
            if !source_attack || !targets.is_empty() || !target_groups.is_empty()
                || ability.instructions.as_slice() != std::slice::from_ref(operation) || !ability.modes.is_empty()
            {
                return Err(invalid_artifact("defending reveal lost its original attack"));
            }
        }
        Operation::Library {
            instruction: np_program_mechanics::artifacts::LibraryInstruction::RevealTopToHandLife { result },
        } => {
            use np_program_mechanics::artifacts::library::RevealedTopLife;
            use np_program_mechanics::artifacts::quantity::PublicCondition;
            use np_program_mechanics::artifacts::trigger::PlayerRelation;
            use np_program_mechanics::event_spec::{Cardinality, InterveningCondition, SourceRoster, Timing};
            use np_game_types::turn::Step;
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("revealed top life result must be triggered"));
            };
            let admitted = match event.subscriptions() {
                [sub] if sub.source == SourceRoster::Battlefield && sub.limit.is_none() =>
                    match (result, &sub.timing, &sub.intervening) {
                        (RevealedTopLife::SaddledOpponentsOtherwiseControllerLoses, Timing::Attack {
                            subject: events::AttackSubject::Source,
                        }, None) => sub.cardinality == Cardinality::EachMember,
                        (RevealedTopLife::ControllerGain, Timing::SelfCombatDamage {
                            recipient: events::SelfCombatDamageRecipient::Player, opponents_only: false,
                        }, None) => sub.cardinality == Cardinality::EachMember,
                        (RevealedTopLife::OpponentsLose, Timing::ControlledCombatDamageToPlayer {
                            required_subtype: Some(kind), excluded_subtype: None,
                        }, None) => !kind.is_empty() && sub.cardinality == Cardinality::EachMember,
                        (RevealedTopLife::OpponentsLoseControllerGains, Timing::Step {
                            step: Step::Upkeep, player: events::StepPlayer::Controller(PlayerRelation::Controller), ..
                        }, Some(InterveningCondition::Public { condition: PublicCondition::ControllerHasCitysBlessing })) => true,
                        _ => false,
                    },
                _ => false,
            };
            // The legacy filtered combat trigger represents the same per-member
            // controlled-subtype occurrence without a Subscription.
            use np_program_mechanics::artifacts::damage_filter::{DamageRecipientFilter, DamageSourceRelation};
            let filtered = *result == RevealedTopLife::OpponentsLose
                && matches!(event, TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None }
                    if filter.combat_only == Some(true)
                        && filter.source_relation == DamageSourceRelation::ControlledBySourceController
                        && filter.recipient == DamageRecipientFilter::Player
                        && filter.source_predicate.as_ref().is_some_and(|p| !p.subtypes_any.is_empty() || !p.subtypes_all.is_empty())
                        && filter.amount_min.is_none() && filter.amount_exact.is_none()
                        && filter.source_power_above_base.is_none());
            let self_attacked = *result == RevealedTopLife::SaddledOpponentsOtherwiseControllerLoses
                && matches!(event, TriggerEvent::SelfAttacked);
            if !(admitted || filtered || self_attacked) || !targets.is_empty() || !target_groups.is_empty()
                || ability.instructions.as_slice() != std::slice::from_ref(operation) || !ability.modes.is_empty()
            {
                return Err(invalid_artifact("revealed top life result lost its combat or blessing binding"));
            }
        }
        Operation::Library {
            instruction: np_program_mechanics::artifacts::LibraryInstruction::RevealTopToHandLoseManaValue,
        } => {
            use np_program_mechanics::artifacts::trigger::PlayerRelation;
            use np_game_types::turn::Step;
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("reveal and lose life requires a controller upkeep or self-untap trigger"));
            };
            if !matches!(event.subscriptions(), [sub]
                if sub.source == events::SourceRoster::Battlefield
                    && sub.intervening.is_none()
                    && (matches!(sub.timing, events::Timing::Step {
                        step: Step::Upkeep,
                        player: events::StepPlayer::Controller(PlayerRelation::Controller), ..
                    }) || matches!(&sub.timing, events::Timing::Tap {
                        subject: events::SubjectRelation::Source,
                        predicate, becomes_tapped: false, mana_scope: events::TapManaScope::AnyTap,
                    } if sub.limit.is_none() && sub.cardinality == events::Cardinality::EachMember
                        && *predicate == np_program_mechanics::artifacts::ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Battlefield], ..Default::default()
                        })))
                || !targets.is_empty() || !target_groups.is_empty()
                || ability.instructions.len() != 1 || ability.instructions.first() != Some(operation)
                || !ability.modes.is_empty()
            {
                return Err(invalid_artifact("reveal and lose life lost its exact upkeep or self-untap frame"));
            }
        }
        Operation::ChooseCardsApnap { selection } => {
            use np_program_mechanics::artifacts::{ApnapAction, ApnapZone, CardType};
            use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
            if selection.is_announced_x_damage_target_discard() {
                if catalog.schema_version() != 6
                    || !matches!(ability.kind, AbilityKind::Spell)
                    || ability.has_mode_shape()
                    || !target_groups.is_empty()
                    || targets != [TargetRequirement::OpponentPlayerOrPlaneswalker]
                    || ability.costs.as_ref() != Some(&np_program_mechanics::artifacts::CostSpec {
                        x_units: 1, ..Default::default()
                    })
                    || !matches!(ability.instructions.as_slice(), [
                        Operation::DamageAmount {
                            target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        },
                        discard,
                    ] if discard == operation)
                {
                    return Err(invalid_artifact("announced damage and discard require the same paid target"));
                }
            } else if selection.count_expr == Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
                let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
                let exact_round = |op: &Operation, zone: ApnapZone, action: ApnapAction, hidden: bool, types_all: Vec<CardType>| {
                    matches!(op, Operation::ChooseCardsApnap { selection } if
                        selection.players == RecipientRef::AllPlayers && selection.zone == zone
                        && selection.action == action && selection.hidden == hidden
                        && selection.count == 1 && selection.count_expr.as_ref() == Some(&x)
                        && selection.minimum.is_none() && selection.alternative_discard.is_none()
                        && selection.predicate == (ObjectPredicate {
                            zones: vec![zone.as_zone()], types_all, ..Default::default()
                        }))
                };
                let exact = matches!(ability.instructions.as_slice(),
                    [Operation::LifeBatch { batch }, discard, creatures, lands]
                    if batch.losers == RecipientRef::AllPlayers && batch.amount == x
                        && batch.gain == np_program_mechanics::artifacts::recipient::CompanionGain::None
                        && exact_round(discard, ApnapZone::Hand, ApnapAction::Discard, true, vec![])
                        && exact_round(creatures, ApnapZone::Battlefield, ApnapAction::Sacrifice, false, vec![CardType::Creature])
                        && exact_round(lands, ApnapZone::Battlefield, ApnapAction::Sacrifice, false, vec![CardType::Land]));
                if catalog.schema_version() < 6 || !exact || !matches!(ability.kind, AbilityKind::Spell)
                    || !targets.is_empty() || !target_groups.is_empty() || ability.has_mode_shape()
                    || !ability.costs.as_ref().is_some_and(|costs| costs.x_units > 0)
                {
                    return Err(invalid_artifact("Announced-X APNAP choices require the ordered all-player cast sequence"));
                }
            }
            if matches!(selection.action, ApnapAction::DiscardDrawCount | ApnapAction::DiscardGreatestLifeLoss) {
                let timing = match (&ability.kind, selection.action) {
                    (AbilityKind::Spell, ApnapAction::DiscardDrawCount) => true,
                    (AbilityKind::Triggered { event }, ApnapAction::DiscardGreatestLifeLoss) =>
                        matches!(event, TriggerEvent::DamageDealt { combat: Some(true), .. })
                            || (event.subscriptions().len() == 1 && matches!(&event.subscriptions()[0].timing,
                                events::Timing::SelfCombatDamage { recipient: events::SelfCombatDamageRecipient::Player, .. })),
                    _ => false,
                };
                if !timing || !targets.is_empty() || !target_groups.is_empty() || ability.instructions.len() != 1
                    || !ability.modes.is_empty()
                {
                    return Err(invalid_artifact("committed discard result requires one exact untargeted instruction"));
                }
            }
            if matches!(selection.action, ApnapAction::PlaceCounters { kind: np_program_mechanics::artifacts::CounterKind::MinusOneMinusOne, .. }) {
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Timing};
                use np_game_types::turn::Step;
                if *selection != np_program_mechanics::artifacts::ApnapSelection::controller_blight_one()
                    || !targets.is_empty() || !target_groups.is_empty() || ability.has_mode_shape()
                    || !matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::Step { step: Step::End,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }))
                    || !matches!(ability.instructions.as_slice(), [Operation::Draw { amount:1 }, choice]
                        if choice == operation)
                {
                    return Err(invalid_artifact("blight requires its exact controller end-step draw sequence"));
                }
            }
            if let ApnapAction::CounterAttackChoice { goad } = selection.action {
                use np_program_mechanics::artifacts::trigger::PlayerRelation;
                use np_game_types::turn::Step;
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("counter choice needs a step trigger"));
                };
                let subscriptions = event.subscriptions();
                let required = if goad { Step::End } else { Step::Upkeep };
                if !targets.is_empty() || !target_groups.is_empty() || subscriptions.len() != 1
                    || !matches!(subscriptions[0].timing, events::Timing::Step {
                        step, player: events::StepPlayer::Controller(PlayerRelation::Controller), ..
                    } if step == required)
                {
                    return Err(invalid_artifact("counter choice lost its controller step"));
                }
            }
            if selection.action == ApnapAction::FirstLandSacrificeTopSource {
                use np_program_mechanics::event_spec::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("first sacrifice requires a self-entry trigger"));
                };
                let self_entry = matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                        && matches!(sub.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                        }));
                if !self_entry || !targets.is_empty() || !target_groups.is_empty()
                    || ability.instructions.len() != 1 || !ability.modes.is_empty()
                {
                    return Err(invalid_artifact("first sacrifice lost its self-entry frame"));
                }
            }
            if selection.action == ApnapAction::ExileGreatestManaValue
                && (!matches!(ability.kind, AbilityKind::Spell)
                    || !matches!(targets, [TargetRequirement::OpponentPlayer]) || !target_groups.is_empty())
            {
                return Err(invalid_artifact("greatest mana exile needs an opponent target"));
            }
            if selection.action == ApnapAction::ReturnSharedEntryType {
                let expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Artifact], ..Default::default()
                };
                let valid = matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } if sub.source == events::SourceRoster::Battlefield
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, events::Timing::Zone {
                        transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Any,
                        predicate, token: None, mana_value_at_most: None, equipped: None,
                    } | events::Timing::ZoneFiltered {
                        transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Any,
                        predicate, ..
                    } if predicate == &expected));
                if catalog.schema_version() < 6 || !valid || !targets.is_empty()
                    || !target_groups.is_empty() || !ability.modes.is_empty()
                {
                    return Err(invalid_artifact("shared type return needs the exact controlled nonartifact entry"));
                }
            }
            if let ApnapAction::KeepByType { mode, chooser } = selection.action {
                use np_program_mechanics::artifacts::private_selection::{KeepChoiceActor, KeepPermanentTypes};
                let admitted = match (&ability.kind, mode) {
                    (AbilityKind::Triggered { event }, KeepPermanentTypes::FourNonlandTypes) =>
                        chooser == KeepChoiceActor::AffectedPlayer
                            && (event == &TriggerEvent::SelfEnteredBattlefield || matches!(event.subscriptions(), [sub]
                                if sub.source == events::SourceRoster::Battlefield
                                    && matches!(sub.timing, events::Timing::Zone {
                                        transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Source, ..
                                    }))),
                    (AbilityKind::Activated { activation }, KeepPermanentTypes::AllPermanentTypes) =>
                        activation.cost.loyalty_delta.is_some() && stack_activation(&ability.kind),
                    (AbilityKind::Spell, KeepPermanentTypes::ArtifactCreatureEnchantmentLand
                        | KeepPermanentTypes::OneCreatureOrPlaneswalker) => true,
                    (AbilityKind::Spell, KeepPermanentTypes::FourNonlandTypes) =>
                        chooser == KeepChoiceActor::ControllerIfBlackAndRedSpent,
                    (AbilityKind::Spell, KeepPermanentTypes::FourTypesKeepLands) =>
                        chooser == KeepChoiceActor::Controller,
                    _ => false,
                };
                if catalog.schema_version() < 6 || !admitted || !targets.is_empty()
                    || !target_groups.is_empty() || !ability.modes.is_empty()
                {
                    return Err(invalid_artifact("keep-by-type lacks its exact resolving source and APNAP scope"));
                }
            }
            let required_step = match selection.action {
                ApnapAction::SacrificeForSourceCounters => Some((np_game_types::turn::Step::Upkeep,
                    np_program_mechanics::artifacts::trigger::PlayerRelation::Any)),
                ApnapAction::KeepUpToThenSacrifice => Some((np_game_types::turn::Step::End,
                    np_program_mechanics::artifacts::trigger::PlayerRelation::Opponent)),
                ApnapAction::SacrificeForLife { .. } if selection.players == RecipientRef::Controller =>
                    Some((np_game_types::turn::Step::Upkeep,
                        np_program_mechanics::artifacts::trigger::PlayerRelation::Controller)),
                _ => None,
            };
            if required_step.is_some() || selection.action == ApnapAction::SacrificeLandLeaders {
                use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, StepPlayer, Timing};
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("sacrifice selection requires its resolving trigger"));
                };
                let unrestricted = |sub: &events::Subscription| sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember && sub.limit.is_none()
                    && sub.intervening.is_none();
                let matched = if let Some((expected_step, expected_player)) = required_step {
                    matches!(event.subscriptions(), [sub] if unrestricted(sub)
                        && matches!(sub.timing, Timing::Step { step,
                            player: StepPlayer::Controller(player), only_first_postcombat_main: false,
                        } if step == expected_step && player == expected_player))
                } else {
                    matches!(event, TriggerEvent::SelfAttacked)
                        || matches!(event.subscriptions(), [sub] if unrestricted(sub)
                            && matches!(sub.timing, Timing::Attack { subject: AttackSubject::Source }))
                };
                if !matched || catalog.schema_version() < 6 || !targets.is_empty()
                    || !target_groups.is_empty() || ability.has_mode_shape()
                    || ability.instructions.as_slice() != std::slice::from_ref(operation)
                {
                    return Err(invalid_artifact("sacrifice selection changed its step or attack scope"));
                }
            }
            if selection.action == ApnapAction::KeepThreeSacrificeRest {
                let lands = selection.predicate.types_all == [CardType::Land];
                if !targets.is_empty() || !target_groups.is_empty()
                    || !(matches!(ability.kind, AbilityKind::Spell) && !lands
                        || matches!(ability.kind, AbilityKind::Triggered { .. }) && lands)
                {
                    return Err(invalid_artifact("keep-three selection differs from its source"));
                }
            }
            if selection.action == ApnapAction::Discard && matches!(
                selection.count_expr, Some(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
            ) {
                let AbilityKind::Triggered { event } = &ability.kind else {
                    return Err(invalid_artifact("damage discard requires a combat trigger"));
                };
                let subs = event.subscriptions();
                if !targets.is_empty() || !target_groups.is_empty()
                    || selection.players != RecipientRef::ContextPlayer
                    || selection.zone != ApnapZone::Hand || !selection.hidden
                    || selection.predicate != (ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() })
                    || !(matches!(event, TriggerEvent::DamageDealt { combat: Some(true), .. })
                        || (subs.len() == 1 && matches!(&subs[0].timing, events::Timing::SelfCombatDamage {
                            recipient: events::SelfCombatDamageRecipient::Player, ..
                        })))
                {
                    return Err(invalid_artifact("damage discard requires the damaged player's own hand"));
                }
            }
        }
        Operation::DestructionBatch { batch }
            if matches!(batch.recipients, RecipientRef::BattlefieldExpandIfKicked { .. }) =>
        {
            let exact_entry = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(sub.timing, events::Timing::Zone {
                                transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, ..
                            })));
            if !exact_entry || !targets.is_empty() || !target_groups.is_empty()
                || ability.has_mode_shape()
                || !matches!(ability.instructions.as_slice(), [Operation::DestructionBatch { .. }])
            {
                return Err(invalid_artifact("kicked destruction requires its own entry trigger"));
            }
        }
        Operation::DestructionBatch { batch }
            if matches!(
                batch.recipients,
                RecipientRef::BattlefieldSameName { .. }
                    | RecipientRef::BattlefieldControlledByTarget { .. }
            ) =>
        {
            let loyalty_lands = catalog.schema_version() >= 6
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Sorcery
                        && activation.result == ActivationResult::Stack
                        && activation.cost.loyalty_delta.is_some_and(|delta| delta < 0))
                && targets == [TargetRequirement::Player]
                && matches!(&batch.recipients, RecipientRef::BattlefieldControlledByTarget { predicate, .. }
                    if predicate == &ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![np_program_mechanics::artifacts::CardType::Land],
                        ..ObjectPredicate::default()
                    })
                && batch.regeneration == np_program_mechanics::artifacts::recipient::RegenerationPolicy::Allowed;
            if (!matches!(ability.kind, AbilityKind::Spell) && !loyalty_lands)
                || targets.len() != 1
                || !target_groups.is_empty()
                || ability.has_mode_shape()
                || batch.recipients.announced_slot() != Some(0)
                || !matches!(ability.instructions.as_slice(), [Operation::DestructionBatch { .. }])
            {
                return Err(invalid_artifact(
                    "anchored destruction requires one target and an admitted spell or loyalty instruction",
                ));
            }
        }
        Operation::PublicLibraryPiles { .. } => {
            use np_program_mechanics::event_spec::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
            let allowed = match &ability.kind {
                AbilityKind::Spell => true,
                AbilityKind::Triggered { event } => matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                        && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. })),
                _ => false,
            };
            if !allowed || catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || ability.has_mode_shape()
            {
                return Err(invalid_artifact("public library piles need one untargeted spell or self-entry effect"));
            }
        }
        Operation::DestructionBatch { batch } if !batch.has_closed_recipients() => {
            return Err(invalid_artifact("destruction lacks a closed permanent set"));
        }
        Operation::OptionalControlled { optional } if optional.has_optional_occurrence_result() => {
            super::optional_occurrences::validate(catalog, ability, targets, target_groups, operation, optional)?;
        }
        Operation::OptionalControlled { optional } if optional.is_optional_entry_creature_bounce() => {
            use np_program_mechanics::event_spec::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("optional creature bounce needs a self-entry trigger"));
            };
            let self_entry = matches!(event, TriggerEvent::SelfEnteredBattlefield)
                || matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                    && matches!(sub.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                    }));
            if catalog.schema_version() < 6 || !self_entry || !targets.is_empty()
                || !matches!(target_groups, [group] if (matches!(group.requirement, TargetRequirement::Creature) || matches!(&group.requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate)))
                    && group.count.is_up_to() && group.count.fixed_maximum() == Some(2) && group.division.is_none()
                    && group.division_spec.is_none())
                || ability.instructions.len() != 1 || ability.instructions.first() != Some(operation)
                || !ability.modes.is_empty()
            {
                return Err(invalid_artifact("optional creature bounce lost its exact entry group"));
            }
        }
        Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::Controller
                && matches!(optional.body.as_slice(), [Operation::AttachTargetEquipment { to_source: false }])
                && !target_groups.is_empty() =>
        {
            if catalog.schema_version() < 6 || !targets.is_empty() || ability.has_mode_shape()
                || ability.costs.is_some() || ability.instructions.as_slice() != std::slice::from_ref(operation)
                || !matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                || target_groups != Operation::optional_entry_equipment_groups().as_slice()
            {
                return Err(invalid_artifact("optional entry attachment requires both exact controlled targets"));
            }
        }
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            // Result validation also checks the exact destruction, source and search.
            if !optional.has_closed_body()
                || !is_resolving_kind(&ability.kind)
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
        Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(),
                [Operation::SetLifeTotal {
                    value: np_program_mechanics::artifacts::instruction::SetLifeTotalValue::SourceChargeCounters,
                    ..
                }] | [Operation::GrantDeclarationRestriction {
                    restriction: np_program_mechanics::combat_spec::DeclarationRestriction::SourceBlockPair { .. },
                    ..
                }]) =>
        {
            if !super::predicates::is_controlled_land_entry(&ability.kind)
                || ability.has_mode_shape()
                || ability.costs.is_some()
                || ability.instructions.as_slice() != std::slice::from_ref(operation)
            {
                return Err(invalid_artifact("optional result requires one controlled land entry"));
            }
        }
        Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(), [Operation::AddSourceCountersAmount { .. }]) =>
        {
            use np_program_mechanics::artifacts::{CounterKind, DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
            use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("optional dynamic source counters need a trigger"));
            };
            let valid_event = match optional.body.as_slice() {
                [Operation::AddSourceCountersAmount { kind: CounterKind::Charge, .. }] =>
                    matches!(event, TriggerEvent::DamageDealtFiltered { filter, batch: false, .. }
                        if matches!(filter.recipient, DamageRecipientFilter::SourceController)),
                [Operation::AddSourceCountersAmount { kind: CounterKind::PlusOnePlusOne,
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }] =>
                    matches!(event, TriggerEvent::DamageDealtFiltered {
                        filter, batch: false, limit: None, intervening: None,
                    } if *filter == DamageDealtFilter {
                        source_relation: filter.source_relation,
                        recipient: DamageRecipientFilter::SourceController,
                        ..DamageDealtFilter::default()
                    } && matches!(filter.source_relation, DamageSourceRelation::Any | DamageSourceRelation::OpponentByZone))
                        && optional.actor == RecipientRef::Controller
                        && ability.instructions.as_slice() == std::slice::from_ref(operation),
                [Operation::AddSourceCountersAmount { kind: CounterKind::PlusOnePlusOne, .. }] =>
                    matches!(event, TriggerEvent::EnteredBattlefield { .. } | TriggerEvent::DiesObserverFiltered { .. })
                    || matches!(event.subscriptions(), [subscription]
                        if matches!(&subscription.timing,
                            events::Timing::Zone { transition: events::ZoneTiming::Enter | events::ZoneTiming::Dies, .. }
                            | events::Timing::ZoneFiltered { transition: events::ZoneTiming::Enter | events::ZoneTiming::Dies, .. })),
                _ => false,
            };
            if catalog.schema_version() < 6 || !targets.is_empty() || !target_groups.is_empty()
                || !optional.has_closed_body() || !valid_event
            {
                return Err(invalid_artifact("optional dynamic counters require the matching event subject"));
            }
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

pub(super) fn validate_modifiers<C: AdmissionHost>(
    catalog: &C,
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
            use np_program_mechanics::artifacts::instruction::TargetBoundSelection;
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
        Operation::ModifySelectionAsymmetric { predicate, keywords, .. }
        | Operation::ModifySelectionDynamic {
            predicate,
            keywords,
            ..
        } => {
            validate_battlefield_predicate(
                predicate,
                "dynamic selection modifier predicate is outside the battlefield",
            )?;
            if let Operation::ModifySelectionAsymmetric { power, .. } = operation {
                use np_program_mechanics::artifacts::quantity::AmountExpr;
                catalog.validate_operation(operation)?;
                if version < 6
                    || !is_resolving_kind(&ability.kind)
                    || (matches!(power, AmountExpr::SourceStat { .. })
                        && !matches!(ability.kind,
                            AbilityKind::Triggered { .. } | AbilityKind::Activated { .. }))
                    || (matches!(power, AmountExpr::Adjusted { .. })
                        && !matches!(ability.kind, AbilityKind::Spell))
                {
                    return Err(invalid_artifact("asymmetric selection requires v6 and cast colors require a spell"));
                }
            }
            if (!battlefield_creature(predicate)
                && !subtype_only_selection_v6(version, predicate)
                && !direct_draw_hand_modifier(version, ability, instructions, targets, operation))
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
            use np_program_mechanics::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
            let paired = version >= 6 && stack_activation(&ability.kind)
                && targets.len() == 1
                && matches!(instructions, [
                    Operation::ModifyTargetDynamic {
                        target: 0, power: AmountExpr::Fixed(0),
                        toughness: AmountExpr::Adjusted { expr, arithmetic },
                        keywords: first_keywords, condition: None, up_to: None,
                    },
                    Operation::ModifySourceDynamic {
                        power: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        toughness: AmountExpr::Fixed(0), keywords: second_keywords,
                    },
                ] if matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                    && *arithmetic == (AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() })
                    && first_keywords.is_empty() && second_keywords.is_empty());
            let destroyed_artifact = version >= 6 && stack_activation(&ability.kind)
                && ability.target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.zones == [np_game_types::object::Zone::Battlefield]
                        && predicate.types_any == [np_program_mechanics::artifacts::CardType::Artifact])
                && matches!(instructions, [
                    Operation::DestructionBatch { batch },
                    Operation::ModifySourceDynamic {
                        power: np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                            np_program_mechanics::artifacts::quantity::BoundAmountRef::TargetCharacteristic {
                                slot: 0, characteristic: np_program_mechanics::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                            }),
                        toughness: np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(0), keywords,
                    }
                ] if keywords.is_empty() && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 }));
            if !super::modifiers::keywords_unique(keywords) || !(untargeted || paired || destroyed_artifact) {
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
        Operation::ChooseUntapLands { maximum, controller_scope } => {
            use np_program_mechanics::artifacts::UntapLandsControllerScope;
            let scheduled = *controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer;
            let valid_upkeep = *maximum == 1 && targets.is_empty() && ability.target_groups.is_empty()
                && !ability.has_mode_shape() && ability.instructions.as_slice() == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(events::Subscription {
                        source:events::SourceRoster::Battlefield, cardinality:events::Cardinality::EachMember,
                        timing:events::Timing::Step { step:np_game_types::turn::Step::Upkeep,
                            player:events::StepPlayer::Controller(
                                np_program_mechanics::artifacts::trigger::PlayerRelation::Any),
                            only_first_postcombat_main:false },
                        limit:None,intervening:None,
                    }),
                });
            if version < 6 || !is_resolving_kind(&ability.kind) || (scheduled && !valid_upkeep) {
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
        Operation::AddEventObjectCounters {
            binding: np_program_mechanics::artifacts::instruction::EventCounterBinding::TransformedObject,
            kind, count,
        } => {
            if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                || instructions != std::slice::from_ref(operation)
                || *kind != np_program_mechanics::artifacts::CounterKind::PlusOnePlusOne || *count != 1
                || !matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(events::Subscription {
                        timing: events::Timing::Transformed {
                            predicate,
                        }, ..
                    })
                } if predicate.subtypes_any.as_slice() == ["phyrexian"])
            {
                return Err(invalid_artifact("transformed counter recipient lacks its exact observer"));
            }
        }
        Operation::AddEventObjectCounters {
            binding: np_program_mechanics::artifacts::instruction::EventCounterBinding::AttachedTappedObject,
            count, ..
        } => {
            let predicate = np_program_mechanics::artifacts::ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Battlefield],
                is_source_attached_object: Some(true), ..Default::default()
            };
            if version < 6 || *count == 0 || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape() || instructions != std::slice::from_ref(operation)
                || !matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(events::Subscription {
                        source: events::SourceRoster::Battlefield, cardinality: events::Cardinality::EachMember,
                        limit: None, intervening: None,
                        timing: events::Timing::Tap { subject: events::SubjectRelation::Any,
                            predicate: actual, becomes_tapped: true, mana_scope: events::TapManaScope::AnyTap,
                        },
                    })
                } if *actual == predicate)
            {
                return Err(invalid_artifact("attached tap counters require their exact attached-object observer"));
            }
        }
        Operation::AddEventObjectCounters {
            binding: np_program_mechanics::artifacts::instruction::EventCounterBinding::DamageRecipientObject,
            kind: np_program_mechanics::artifacts::CounterKind::MinusOneMinusOne, count: 1,
        } if matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { filter, .. }
        } if filter.source_relation == np_program_mechanics::artifacts::DamageSourceRelation::Source) => {
            use np_program_mechanics::artifacts::{CardType, DamageRecipientFilter};
            if version < 6 || !targets.is_empty() || !ability.target_groups.is_empty()
                || ability.has_mode_shape() || instructions != std::slice::from_ref(operation)
                || !matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None }
                } if filter.combat_only == Some(true)
                    && matches!(&filter.recipient, DamageRecipientFilter::Permanent { predicate }
                        if predicate.zones.as_slice() == [np_game_types::object::Zone::Battlefield]
                            && (predicate.types_any.as_slice() == [CardType::Creature]
                                || predicate.types_all.as_slice() == [CardType::Creature])))
            {
                return Err(invalid_artifact("damage counters require one creature combat-damage occurrence"));
            }
        }
        Operation::AddEventObjectCounters { .. } => {
            if version < 6 || !matches!(ability.kind, AbilityKind::Triggered { .. }) {
                return Err(invalid_artifact(
                    "event counter placement requires a V6 triggered ability",
                ));
            }
        }
        Operation::ModifyBoundPowerCostPermanent { modifier } => {
            use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, TapManaScope, Timing};
            let exact = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event.subscriptions(), [sub]
                    if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::Tap {
                            subject: SubjectRelation::Source, predicate, becomes_tapped: true,
                            mana_scope: TapManaScope::CrewPayment | TapManaScope::CrewOrSaddlePaymentInOwnMain,
                        } if predicate == &np_program_mechanics::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield], ..Default::default()
                        })));
            if version < 6 || !exact || !targets.is_empty() || !ability.target_groups.is_empty()
                || !ability.modes.is_empty() || instructions != std::slice::from_ref(operation)
                || !modifier.is_valid()
            {
                return Err(invalid_artifact("power cost modifier requires its untargeted contributor receipt"));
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
        Operation::ModifyBoundAttackerDynamic { keywords, per, .. } => {
            if version < 6
                || (per.is_some() && !super::predicates::is_attack_occurrence_binding(version, &ability.kind))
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
                || !(untargeted || targeted_return || (version >= 6
                    && stack_activation(&ability.kind)
                    && targets == [TargetRequirement::Creature]
                    && ability.target_groups.is_empty() && !ability.has_mode_shape()
                    && matches!(instructions, [Operation::ModifySource { .. },
                        Operation::ModifyTarget { target: 0, condition: None, .. }])))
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

pub(super) fn validate_target_use<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    uses_target: bool,
) -> Result<(), Error> {
    let aura_target = matches!(ability.kind, AbilityKind::Spell)
        && targets.len() == 1
        && catalog
            .face_for_ability(&ability.id)
            .is_some_and(|card| card.aura_enchant.is_some());
    if !targets.is_empty() && !uses_target && !aura_target {
        return Err(invalid_artifact(format!(
            "ability {} declares an unused target",
            ability.id
        )));
    }
    Ok(())
}


fn direct_draw_hand_modifier(
    version: u16, ability: &AbilityDefinition, instructions: &[Operation],
    targets: &[TargetRequirement], operation: &Operation,
) -> bool {
    use np_program_mechanics::artifacts::{ControllerRelation, ObjectPredicate, TriggerEvent};
    use np_program_mechanics::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryReduction, ZoneScope};
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use np_game_types::object::Zone;
    let Operation::ModifySelectionDynamic { predicate,
        amount: AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, keywords,
    } = operation else { return false };
    version >= 6 && !ability.has_mode_shape() && targets.is_empty()
        && ability.target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        && keywords.is_empty()
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::Draw {
                    player: PlayerRelation::Controller, ordinal: Some(5),
                }, cardinality: Cardinality::EachMember, limit: None, intervening: None,
            })
        })
        && matches!(quantity.domain, QueryDomain::ControllerHandCount | QueryDomain::Hand { scope: ZoneScope::Controller })
        && quantity.reduction == QueryReduction::Count
        && quantity.predicate == (ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() })
        && *predicate == (ObjectPredicate {
            zones: vec![Zone::Battlefield], any_of: vec![
                ObjectPredicate { zones: vec![Zone::Battlefield], is_source: true, ..Default::default() },
                ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    subtypes_all: vec!["drake".into()], exclude_source: true, ..Default::default() },
            ], ..Default::default()
        })
}
