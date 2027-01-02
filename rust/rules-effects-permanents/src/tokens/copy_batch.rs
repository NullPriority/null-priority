//! Resolution-time current object selection for simultaneous token copying.

use crate::artifacts::instruction::TokenCopyBatchSubjects;
use crate::artifacts::{CardType, Catalog};
use crate::host::EffectsPermanentsHost;
use crate::state::{ObjectKind, ObjectRef, SeatId, State};
use crate::wire::Error;

pub fn subjects(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &crate::scheduler::StackEntry, subjects: TokenCopyBatchSubjects) -> Result<Vec<ObjectRef>, Error> {
    use crate::wire::Target;
    let actor = entry.object.controller;
    let context = host.target_context(entry);
    if subjects == TokenCopyBatchSubjects::TargetPlayerCreatures {
        let [Target::Player { seat }] = entry.object.targets.as_slice() else { return Err(crate::invalid_state("target-player copy batch lost its declared player")); };
        if !state.player(*seat).is_ok_and(|p| p.in_game) { return Ok(Vec::new()); }
        return controlled_sources(host, state, catalog, *seat, subjects);
    }
    if let Some(group) = subjects.announced_group() {
        let mut selected = Vec::new();
        for target in host.bound_target_group(entry, group.id.0)? {
            let Target::Object { object } = *target else { return Err(crate::invalid_state("selected copy batch requires objects")); };
            if host.target_is_legal(state, catalog, context, &group.requirement, target)? { selected.push(object); }
        }
        return Ok(selected);
    }
    controlled_sources(host, state, catalog, actor, subjects)
}

pub fn controlled_sources(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, actor: SeatId, subjects: TokenCopyBatchSubjects) -> Result<Vec<ObjectRef>, Error> {
    use crate::compat::CharacteristicFactsAccessExt as _;
    let mut sources = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out && c.controller == actor) {
        let object = card.reference();
        let token = card.kind == ObjectKind::Token;
        let eligible = match subjects {
            TokenCopyBatchSubjects::Tokens => token,
            TokenCopyBatchSubjects::CreatureTokens if token => host.current_characteristics(state, catalog, object)?.is_some_and(|f| f.has_type(CardType::Creature)),
            TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary if !token => host.current_characteristics(state, catalog, object)?.is_some_and(|f| f.has_type(CardType::Creature)),
            TokenCopyBatchSubjects::ControlledArtifactCreatures => host.current_characteristics(state, catalog, object)?.is_some_and(|f| f.has_type(CardType::Artifact) && f.has_type(CardType::Creature)),
            TokenCopyBatchSubjects::CreatureTokens | TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary => false,
            TokenCopyBatchSubjects::TargetPlayerCreatures => host.current_characteristics(state, catalog, object)?.is_some_and(|f| f.has_type(CardType::Creature)),
            TokenCopyBatchSubjects::AnnouncedOpposingCreatures | TokenCopyBatchSubjects::AnnouncedControlledHastyCopies
            | TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies | TokenCopyBatchSubjects::AnnouncedPermanentMulticopies =>
                return Err(crate::invalid_state("announced copies require their own target binding")),
        };
        if eligible { sources.push(object); }
    }
    Ok(sources)
}
