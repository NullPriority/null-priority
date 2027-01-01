//! Resolution-time current object selection for simultaneous token copying.

use crate::game::artifacts::instruction::TokenCopyBatchSubjects;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers;
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State};
use crate::game::wire::Error;

pub(super) fn subjects(
    state: &State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry,
    subjects: TokenCopyBatchSubjects,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::wire::Target;
    let actor = entry.object.controller;
    let context = crate::game::effects::bindings::target_context(entry);
    if subjects == TokenCopyBatchSubjects::TargetPlayerCreatures {
        let [Target::Player { seat }] = entry.object.targets.as_slice() else {
            return Err(crate::game::effects::invalid_state("target-player copy batch lost its declared player"));
        };
        if !state.player(*seat).is_ok_and(|player| player.in_game) {
            return Ok(Vec::new());
        }
        return controlled_sources(state, catalog, *seat, subjects);
    }
    if let Some(group) = subjects.announced_group() {
        let mut selected = Vec::new();
        for target in crate::game::effects::bindings::bound_target_group(entry, group.id.0)? {
            let Target::Object { object } = *target else {
                return Err(crate::game::effects::invalid_state("selected copy batch requires objects"));
            };
            if crate::game::actions::target_is_legal(state, catalog, context, &group.requirement, target)? {
                selected.push(object);
            }
        }
        return Ok(selected);
    }
    controlled_sources(state, catalog, actor, subjects)
}

pub(super) fn controlled_sources(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    subjects: TokenCopyBatchSubjects,
) -> Result<Vec<ObjectRef>, Error> {
    let mut sources = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| !card.phased_out && card.controller == actor)
    {
        let object = card.reference();
        let token = card.kind == ObjectKind::Token;
        let eligible = match subjects {
            TokenCopyBatchSubjects::Tokens => token,
            TokenCopyBatchSubjects::CreatureTokens if token => {
                layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            }
            TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary if !token => {
                layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            }
            TokenCopyBatchSubjects::ControlledArtifactCreatures => {
                layers::current_characteristics(state, catalog, object)?.is_some_and(|facts| {
                    facts.has_type(CardType::Artifact) && facts.has_type(CardType::Creature)
                })
            }
            TokenCopyBatchSubjects::CreatureTokens
            | TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary => false,
            TokenCopyBatchSubjects::TargetPlayerCreatures => {
                layers::current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.has_type(CardType::Creature))
            }
            TokenCopyBatchSubjects::AnnouncedOpposingCreatures
            | TokenCopyBatchSubjects::AnnouncedControlledHastyCopies
            | TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies
            | TokenCopyBatchSubjects::AnnouncedPermanentMulticopies => {
                return Err(crate::game::effects::invalid_state(
                    "announced copies require their own target binding",
                ));
            }
        };
        if eligible {
            sources.push(object);
        }
    }
    Ok(sources)
}
