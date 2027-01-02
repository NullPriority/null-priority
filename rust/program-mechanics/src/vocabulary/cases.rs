//! Immutable cases program contracts.

use crate::artifacts::AbilityDefinition;
use crate::artifacts::AbilityKind;
use crate::artifacts::CardDefinition;
use crate::artifacts::CardType;
use crate::artifacts::MechanicsCatalog;
use crate::artifacts::Operation;
use crate::artifacts::TriggerEvent;
use crate::artifacts::trigger::PlayerRelation;
use crate::event_spec::Cardinality;
use crate::event_spec::InterveningCondition;
use crate::event_spec::SourceRoster;
use crate::event_spec::StepPlayer;
use crate::event_spec::Subscription;
use crate::event_spec::Timing;
use np_game_types::turn::Step;

pub fn is_printed_case(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Enchantment)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("case"))
}

fn is_solved_combat_keyword_grant(ability: &AbilityDefinition, sub: &Subscription) -> bool {
    use crate::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
    use np_game_types::object::Zone;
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

pub fn validate_card_roles(card: &CardDefinition, version: u16) -> Result<(), &'static str> {
    use crate::artifacts::{RecipientRef, quantity::PublicCondition};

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
                    source: crate::artifacts::instruction::StackCopySource::EventSpellCopySource,
                    target_mode: crate::artifacts::instruction::StackCopyTargetMode::RetainTargetsOnly,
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

pub fn valid_solve_ability(catalog: &impl MechanicsCatalog, ability: &AbilityDefinition) -> bool {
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
