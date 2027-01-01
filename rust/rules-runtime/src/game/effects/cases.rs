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

pub(crate) fn validate_card_roles(card: &CardDefinition, version: u16) -> Result<(), &'static str> {
    use crate::game::artifacts::RecipientRef;

    let guarded = |ability: &AbilityDefinition| match &ability.kind {
        AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
            matches!(
                sub.intervening,
                Some(InterveningCondition::ToSolveEmptyHand | InterveningCondition::CaseSolved),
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
        let body = match sub.intervening {
            Some(InterveningCondition::ToSolveEmptyHand) => {
                ability.instructions == [Operation::SolveCase]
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
        if version != 6
            || !is_printed_case(card)
            || card.secondary_face.is_some()
            || !body
            || ability.costs.is_some()
            || ability.has_mode_shape()
            || !ability.targets.is_empty()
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
                    intervening: Some(InterveningCondition::ToSolveEmptyHand),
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
