//! Resolution-time current object selection for simultaneous token copying.

use crate::game::artifacts::instruction::TokenCopyBatchSubjects;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers;
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State};
use crate::game::wire::Error;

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
            TokenCopyBatchSubjects::AnnouncedOpposingCreatures => {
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
