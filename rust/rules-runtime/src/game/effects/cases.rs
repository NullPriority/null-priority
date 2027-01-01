//! Case solve trigger and exact-incarnation solved designation (CR 719).

use super::{EffectProgress, completed, effect_error, invalid_artifact};
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, Operation, TriggerEvent,
};
use crate::game::events::{
    self, Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing,
};
use crate::game::layers::PermanentStatusChange;
use crate::game::scheduler::{StackEntry, StackKind, Step};
use crate::game::state::{Card, State};
use crate::game::wire::Error;

pub(crate) fn is_printed_case(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Enchantment)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("case"))
}

pub(crate) fn is_case(catalog: &Catalog, card: &Card) -> bool {
    catalog.card(&card.definition).is_some_and(is_printed_case)
}

pub(crate) fn solve_condition_holds(
    state: &State, catalog: &Catalog, source: crate::game::state::ObjectRef,
    controller: crate::game::state::SeatId, condition: events::CaseSolveCondition,
) -> Result<bool, events::EventError> {
    use crate::game::artifacts::quantity::{EffectiveStat, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    use crate::game::layers::{MatchContext, ReadStage, read_quantity_wide};
    use crate::game::state::Zone;
    use events::CaseSolveCondition as Solve;

    let mut predicate = ObjectPredicate::default();
    let (domain, reduction, minimum) = match condition {
        Solve::DistinctCreaturesAttacked { minimum } => {
            let count = crate::game::layers::distinct_attackers_this_turn(state, None)
                .map_err(events::EventError::Dependency)?;
            return Ok(count >= usize::from(minimum));
        }
        Solve::InstantOrSorcerySpellsCast { minimum } =>
            (QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast { scope: ZoneScope::Controller }), QueryReduction::Count, minimum),
        Solve::LifeGained { minimum } =>
            (QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }), QueryReduction::Count, minimum),
        Solve::ControlledPermanentColors { minimum } =>
            (QueryDomain::Battlefield, QueryReduction::DistinctColors, u16::from(minimum)),
        Solve::ControlledLands { minimum } => {
            predicate.types_all = vec![CardType::Land];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledArtifacts { minimum } => {
            predicate.types_all = vec![CardType::Artifact];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledDetectives { minimum } => {
            predicate.subtypes_all = vec!["detective".into()];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledCreaturePower { minimum } => {
            predicate.types_all = vec![CardType::Creature];
            (QueryDomain::Battlefield, QueryReduction::Sum(EffectiveStat::Power), minimum)
        }
    };
    if domain == QueryDomain::Battlefield {
        predicate.zones = vec![Zone::Battlefield];
        predicate.controller = ControllerRelation::ContextController;
    }
    let quantity = QueryQuantity { domain, reduction, predicate };
    let stage = if quantity.needs_completed_stats() { ReadStage::Complete } else { ReadStage::StablePublic };
    let count = read_quantity_wide(state, catalog, &quantity, MatchContext {
        controller, source: Some(source),
    }, stage).map_err(events::EventError::Dependency)?;
    Ok(count.is_some_and(|count| count >= i64::from(minimum)))
}

fn is_solved_combat_keyword_grant(ability: &AbilityDefinition, sub: &Subscription) -> bool {
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
    use crate::game::state::Zone;
    matches!(sub.timing, Timing::Step {
        step: Step::BeginningCombat,
        player: StepPlayer::Controller(PlayerRelation::Controller),
        only_first_postcombat_main: false,
    })
        && sub.source == SourceRoster::Battlefield
        && sub.cardinality == Cardinality::EachMember
        && sub.limit.is_none()
        && ability.targets == [TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            },
        }]
        && matches!(ability.instructions.as_slice(), [Operation::ModifyTarget {
            target: 0, modifier, condition: None,
        }] if !modifier.keywords.is_empty()
            && modifier.power == 0 && modifier.toughness == 0
            && modifier.remove_keywords.is_empty() && modifier.protection.is_empty()
            && modifier.granted_abilities.is_empty() && modifier.validate().is_ok())
}

pub(crate) fn validate_card_roles(card: &CardDefinition, version: u16) -> Result<(), &'static str> {
    use crate::game::artifacts::{RecipientRef, quantity::PublicCondition};

    let is_case = version == 6 && card.secondary_face.is_none() && is_printed_case(card);
    for ability in card.all_face_abilities() {
        let modifiers = match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => std::slice::from_ref(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.as_slice(),
            _ => continue,
        };
        if modifiers.iter().any(|modifier| modifier.condition == Some(PublicCondition::SourceCaseSolved)
            && (!is_case || !modifier.is_case_solved_creature_anthem()))
        {
            return Err("solved Case static role requires its own Case permanent");
        }
    }

    let guarded = |ability: &AbilityDefinition| match &ability.kind {
        AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
            matches!(
                sub.intervening,
                Some(InterveningCondition::ToSolveEmptyHand
                    | InterveningCondition::ToSolveGraveyardCount { .. }
                    | InterveningCondition::ToSolveCase { .. }
                    | InterveningCondition::CaseSolved),
            )
        }),
        _ => false,
    };
    for ability in card.all_face_abilities().filter(|ability| guarded(ability)) {
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        } = &ability.kind
        else {
            return Err("Case guards require one exact subscription");
        };
        let combat_grant = sub.intervening == Some(InterveningCondition::CaseSolved)
            && is_solved_combat_keyword_grant(ability, sub);
        let body = match sub.intervening {
            Some(InterveningCondition::CaseSolved) if combat_grant => true,
            Some(InterveningCondition::ToSolveEmptyHand | InterveningCondition::ToSolveGraveyardCount { minimum: 1.. }) => {
                ability.instructions == [Operation::SolveCase]
            }
            Some(InterveningCondition::ToSolveCase { condition }) =>
                condition.is_valid() && ability.instructions == [Operation::SolveCase],
            Some(InterveningCondition::CaseSolved)
                if sub.timing == Timing::case_controller_instant_or_sorcery_cast() =>
                ability.instructions == [Operation::Draw { amount: 1 }],
            Some(InterveningCondition::CaseSolved)
                if sub.timing == Timing::case_controller_nonlegendary_creature_cast() =>
            {
                matches!(ability.instructions.as_slice(), [Operation::CopyStackItem {
                    source: crate::game::artifacts::instruction::StackCopySource::EventSpellCopySource,
                    target_mode: crate::game::artifacts::instruction::StackCopyTargetMode::RetainTargetsOnly,
                }])
            }
            Some(InterveningCondition::CaseSolved) => matches!(
                ability.instructions.as_slice(),
                [
                    Operation::DiscardHands {
                        players: RecipientRef::Controller,
                        random_count: None
                    },
                    Operation::Draw { amount: 2 }
                ],
            ),
            _ => false,
        };
        if !is_case
            || !body
            || ability.costs.is_some()
            || ability.has_mode_shape()
            || (!combat_grant && !ability.targets.is_empty())
            || !ability.target_groups.is_empty()
        {
            return Err("Case guard differs from its admitted role");
        }
    }
    Ok(())
}

pub(crate) fn valid_solve_ability(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    catalog.schema_version() >= 6
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(is_printed_case)
        && ability.targets.is_empty()
        && ability.target_groups.is_empty()
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.instructions == [Operation::SolveCase]
        && matches!(
            &ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                        only_first_postcombat_main: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::ToSolveEmptyHand
                        | InterveningCondition::ToSolveGraveyardCount { minimum: 1.. }
                        | InterveningCondition::ToSolveCase { .. }),
                }),
            }
        )
}

pub(super) fn resolve_solve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|key| catalog.ability(key))
            .is_some_and(|ability| valid_solve_ability(catalog, ability))
    {
        return Err(invalid_artifact("invalid resolving Case solve program"));
    }
    let Some(source) = entry.object.source else {
        return Ok(completed(false));
    };
    if !events::intervening_condition_holds(state, catalog, entry)
        .map_err(|error| effect_error(entry, error))?
    {
        return Ok(completed(false));
    }
    state
        .commit_permanent_status_change(source, PermanentStatusChange::SolveCase)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}
