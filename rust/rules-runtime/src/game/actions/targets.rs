//! Authoritative target domains shared by announcement, placement and resolution.

use super::choice_values;
use crate::game::artifacts::{AbilityDefinition, CardType, Catalog, Keyword, TargetRequirement};
use crate::game::combat::mentor_eligible_target;
use crate::game::combat::protection::{ProtectionSource, protected_from};
use crate::game::events::{Trigger, TriggerContext};
use crate::game::layers::{CharacteristicRead, MatchContext, matches, printed_mana_value};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Copy, Debug)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

impl TargetContext {
    pub(super) fn announcing(actor: SeatId, source: ObjectRef) -> Self {
        Self {
            actor,
            source: Some(source),
            source_stack: None,
        }
    }
}

#[derive(Clone, Copy)]
struct TargetQuery {
    context: TargetContext,
    trigger: Option<TriggerContext>,
}

impl TargetQuery {
    fn current(context: TargetContext) -> Self {
        Self {
            context,
            trigger: None,
        }
    }

    fn for_trigger(trigger: &Trigger) -> Self {
        Self {
            context: TargetContext {
                actor: trigger.controller,
                source: trigger.source,
                source_stack: None,
            },
            trigger: Some(trigger.context),
        }
    }

    fn triggered(self, state: &State) -> Option<TriggerContext> {
        self.trigger.or_else(|| {
            let id = self.context.source_stack?;
            stack(state)
                .iter()
                .find(|entry| {
                    entry.id == id
                        && entry.object.kind == StackKind::TriggeredAbility
                        && entry.object.controller == self.context.actor
                        && entry.object.source == self.context.source
                })
                .map(|entry| entry.trigger_context)
        })
    }
}

pub fn target_is_legal(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    target_is_legal_in(
        &CharacteristicRead::new(state, catalog),
        TargetQuery::current(context),
        requirement,
        target,
    )
}

fn target_is_legal_in(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    let state = frame.state();
    let context = query.context;
    match target {
        Target::Player { seat } => {
            Ok((matches!(
                requirement,
                TargetRequirement::AnyTarget | TargetRequirement::Player
            ) || matches!(requirement, TargetRequirement::OpponentPlayer)
                && *seat != context.actor)
                && state.player(*seat).is_ok_and(|player| player.in_game))
        }
        Target::Object { object } => {
            if matches!(
                requirement,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::StackSpell { .. }
            ) {
                return Ok(false);
            }
            let Ok(card) = state.object(*object) else {
                return Ok(false);
            };
            // No private zone becomes inspectable through a target offer.
            if !matches!(card.zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
                || card.phased_out
                || card.face_down
            {
                return Ok(false);
            }
            let Some(facts) = frame.current(*object)? else {
                return Ok(false);
            };
            if card.zone == Zone::Battlefield
                && (facts.has_keyword(Keyword::Shroud)
                    || context.actor != card.controller && facts.has_keyword(Keyword::Hexproof))
            {
                return Ok(false);
            }
            if card.zone == Zone::Battlefield && !facts.protection.is_empty() {
                let source = match context.source {
                    Some(reference) => match frame.current(reference)? {
                        Some(source) => Some(ProtectionSource::from_facts(&source)),
                        None => crate::game::events::departure(state, reference)
                            .and_then(|receipt| receipt.effective())
                            .map(ProtectionSource::from_facts),
                    },
                    None => None,
                };
                if protected_from(&facts.protection, source)? {
                    return Ok(false);
                }
            }
            if let TargetRequirement::OwnGraveyard {
                maximum_mana_value: Some(maximum),
                ..
            } = requirement
            {
                let printed = frame.catalog().card(&card.definition).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "Missing own-graveyard card definition",
                    )
                })?;
                if printed_mana_value(printed) > *maximum {
                    return Ok(false);
                }
            }
            if matches!(requirement, TargetRequirement::MentorAttackingCreature) {
                let (
                    Some(source),
                    Some(TriggerContext::Attack {
                        declaration,
                        attacker,
                        ..
                    }),
                ) = (context.source, query.triggered(state))
                else {
                    return Ok(false);
                };
                return if source == attacker && card.zone == Zone::Battlefield {
                    mentor_eligible_target(frame.catalog(), state, declaration, source, *object)
                } else {
                    Ok(false)
                };
            }
            Ok(match requirement {
                TargetRequirement::AnyTarget => {
                    card.zone == Zone::Battlefield
                        && [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                            .into_iter()
                            .any(|kind| facts.has_type(kind))
                }
                TargetRequirement::Creature => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Creature)
                }
                TargetRequirement::OwnGraveyard { .. }
                    if card.owner != context.actor || card.zone != Zone::Graveyard =>
                {
                    false
                }
                TargetRequirement::Object { predicate }
                | TargetRequirement::OwnGraveyard { predicate, .. } => matches(
                    &facts,
                    predicate,
                    MatchContext {
                        controller: context.actor,
                        source: context.source,
                    },
                ),
                TargetRequirement::ObjectAlternatives { predicates } => {
                    crate::game::layers::matches_any(
                        &facts,
                        predicates,
                        MatchContext {
                            controller: context.actor,
                            source: context.source,
                        },
                    )
                }
                _ => false,
            })
        }
        Target::Stack { stack: id } => {
            let TargetRequirement::StackSpell {
                exclude_self,
                predicate,
            } = requirement
            else {
                return Ok(false);
            };
            if context.source_stack == Some(*id) {
                return Ok(false);
            }
            let Some(entry) = stack(state).iter().find(|entry| entry.id == *id) else {
                return Ok(false);
            };
            if entry.object.kind != StackKind::Spell
                || (*exclude_self
                    && context.source.is_some()
                    && entry.object.source == context.source)
            {
                return Ok(false);
            }
            let Some(predicate) = predicate else {
                return Ok(true);
            };
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            Ok(frame.current(source)?.is_some_and(|facts| {
                matches(
                    &facts,
                    predicate,
                    MatchContext {
                        controller: context.actor,
                        source: context.source,
                    },
                )
            }))
        }
    }
}

fn target_slot_id(index: usize) -> String {
    format!("target_{index}")
}

/// Map an issued target slot to its index in the same visible ability.
pub fn target_index(slot_id: &str) -> Option<usize> {
    let idx = slot_id.strip_prefix("target_")?.parse().ok()?;
    (target_slot_id(idx) == slot_id).then_some(idx)
}

fn candidates<'a>(
    state: &'a State,
    requirement: &'a TargetRequirement,
    actor: SeatId,
) -> Box<dyn Iterator<Item = Target> + 'a> {
    let players = || state.live_seats().map(|seat| Target::Player { seat });
    let battlefield = || {
        state.battlefield().map(|card| Target::Object {
            object: card.reference(),
        })
    };
    match requirement {
        TargetRequirement::Player | TargetRequirement::OpponentPlayer => Box::new(players()),
        TargetRequirement::Creature | TargetRequirement::MentorAttackingCreature => {
            Box::new(battlefield())
        }
        TargetRequirement::AnyTarget => Box::new(players().chain(battlefield())),
        TargetRequirement::Object { predicate } => Box::new(
            state
                .cards()
                .filter(|card| predicate.zones.contains(&card.zone))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::ObjectAlternatives { predicates } => Box::new(
            state
                .cards()
                .filter(|card| {
                    predicates
                        .iter()
                        .any(|predicate| predicate.zones.contains(&card.zone))
                })
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::OwnGraveyard { .. } => Box::new(
            state
                .objects_in(actor, Zone::Graveyard)
                .iter()
                .filter_map(|id| state.card(*id))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::StackSpell { .. } => Box::new(
            stack(state)
                .iter()
                .map(|entry| Target::Stack { stack: entry.id }),
        ),
    }
}

fn legal_candidates<'a>(
    frame: &'a CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &'a TargetRequirement,
) -> impl Iterator<Item = Result<Target, Error>> + 'a {
    candidates(frame.state(), requirement, query.context.actor).filter_map(move |target| {
        match target_is_legal_in(frame, query, requirement, &target) {
            Ok(true) => Some(Ok(target)),
            Ok(false) => None,
            Err(error) => Some(Err(error)),
        }
    })
}

pub(super) fn group_candidates(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirement: &TargetRequirement,
) -> Result<Vec<Target>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    legal_candidates(frame, query, requirement).collect()
}

/// Counts the current legal resolution domain without disclosing its members.
pub(crate) fn count_legal_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
) -> Result<usize, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    legal_candidates(&frame, TargetQuery::current(context), requirement)
        .try_fold(0, |count, target| target.map(|_| count + 1))
}

pub(super) fn target_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    requirement_slots_in(frame, context, &ability.targets)
}

pub(super) fn requirement_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    scoped_requirements_in(frame, context, None, requirements)
}

pub(super) fn scoped_requirements_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    scoped_slots(frame, query, requirements)
}

pub(crate) fn trigger_target_slots(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    super::modal_targets::trigger_declaration_slots(state, catalog, trigger, ability)
}

fn scoped_slots(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.targets");
    let mut slots = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let options = legal_candidates(frame, query, requirement)
            .map(|candidate| candidate.map(|target| ChoiceValue::Target { target }))
            .collect::<Result<Vec<_>, _>>()?;
        if options.is_empty() {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: target_slot_id(index),
            min: 1,
            max: 1,
            options,
        });
    }
    Ok(Some(slots))
}

pub(crate) fn announced_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_requirements(state, catalog, context, &ability.targets, selection)
}

pub(super) fn announced_requirements(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_scoped_requirements(state, catalog, context, None, requirements, selection)
}

pub(super) fn announced_scoped_requirements(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    announced_in(state, catalog, query, requirements, selection)
}

pub(crate) fn announced_trigger_targets(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_in(
        state,
        catalog,
        TargetQuery::for_trigger(trigger),
        &ability.targets,
        selection,
    )
}

fn announced_in(
    state: &State,
    catalog: &Catalog,
    query: TargetQuery,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut targets = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let [ChoiceValue::Target { target }] = choice_values(selection, &target_slot_id(index))
        else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Each announced target slot requires one target",
            ));
        };
        if !target_is_legal_in(&frame, query, requirement, target)? {
            return Err(Error::new(
                ErrorCode::IllegalAction,
                "An announced target is no longer legal",
            ));
        }
        targets.push(*target);
    }
    Ok(targets)
}
