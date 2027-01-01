//! Search the prior controller's public and hidden zones after a target moves.

use serde::{Deserialize, Serialize};

use super::private_selection::{self, AuthorizedPrivatePrompt, PrivateOperand};
use super::static_permissions::LibrarySearchDecision;
use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, path,
    pending_effect,
};
use crate::game::artifacts::{Catalog, InstructionPath, Operation};
use crate::game::events::{self, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    movement: Option<Movement>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Movement {
    selected: Vec<ObjectRef>,
    approval: NativeDecisionReceipt,
    continuation: ZoneContinuation,
}

struct Domain {
    owner: SeatId,
    departure: events::EventId,
    observed: Vec<ObjectRef>,
    eligible: Vec<ObjectRef>,
    mandatory: Vec<ObjectRef>,
    searched_library: bool,
}

fn domain(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    at: &InstructionPath,
) -> Result<Option<Domain>, Error> {
    let Operation::SearchDepartedNameAcrossZones { all_matches } =
        path::operation_at(catalog, entry, at)?
    else {
        return Err(invalid_state("named exile lost its authored search"));
    };
    let Some(Target::Object { object }) = entry.object.targets.first() else {
        return Err(invalid_state("named exile lost its announced target"));
    };
    let Some(receipt) = events::departure(state, *object) else {
        return Ok(None);
    };
    let caused = events::event_at(state, receipt.event).is_some_and(|event|
        event.cause == super::cause(entry)
            && matches!(event.kind, events::EventKind::ZoneChanged { from: Some(from), .. } if from == *object));
    if !entry.targets_checked
        || !caused
        || receipt.before.object != *object
        || receipt.before.origin != Zone::Battlefield
        || receipt.cause != events::DepartureCause::Move
    {
        return Err(invalid_state(
            "named exile has no exact committed original target occurrence",
        ));
    }
    let facts = receipt
        .effective()
        .ok_or_else(|| invalid_state("named exile lost the target's last name"))?;
    let owner = facts.controller;
    if !state.player(owner)?.in_game {
        return Ok(None);
    }
    let search = private_selection::evaluate_search_decision(
        state,
        catalog,
        entry,
        entry.object.controller,
    )?;
    let searched_library = search != LibrarySearchDecision::Prohibited;
    let mut observed = match search {
        LibrarySearchDecision::Allowed => {
            state.scry_candidates(owner, state.objects_in(owner, Zone::Library).len())?
        }
        LibrarySearchDecision::TopOnly { count } => state.scry_candidates(
            owner,
            usize::try_from(count)
                .map_err(|_| invalid_state("restricted library search prefix overflow"))?,
        )?,
        LibrarySearchDecision::Prohibited => Vec::new(),
    };
    for zone in [Zone::Hand, Zone::Graveyard] {
        for id in state.objects_in(owner, zone) {
            let card = state
                .card(*id)
                .ok_or_else(|| invalid_state("named exile member is missing"))?;
            if card.zone != zone || card.owner != owner {
                return Err(invalid_state("named exile member escaped its search zone"));
            }
            observed.push(card.reference());
        }
    }
    observed.sort_unstable(); // Checking a library's contents never grants its order.
    let mut eligible = Vec::new();
    let mut mandatory = Vec::new();
    for &reference in &observed {
        let card = state.object(reference)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("searched card lacks its immutable definition"))?;
        if definition.name.eq_ignore_ascii_case(&facts.name) {
            eligible.push(reference);
            // A stated quality may be missed only in a hidden zone (CR 701.19b).
            if *all_matches && card.zone == Zone::Graveyard {
                mandatory.push(reference);
            }
        }
    }
    Ok(Some(Domain {
        owner,
        departure: receipt.event,
        observed,
        eligible,
        mandatory,
        searched_library,
    }))
}

impl Domain {
    fn validate_selection(&self, selected: &[ObjectRef]) -> Result<(), Error> {
        if self
            .mandatory
            .iter()
            .any(|object| !selected.contains(object))
            || selected.iter().enumerate().any(|(index, object)| {
                !self.eligible.contains(object) || selected[..index].contains(object)
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "search must include its mandatory public matching cards",
            ));
        }
        Ok(())
    }

    fn proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        selected: &[ObjectRef],
    ) -> Result<Vec<ZoneProposal>, Error> {
        self.validate_selection(selected)?;
        selected
            .iter()
            .map(|&object| {
                ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect()
    }

    fn options(&self) -> ZoneOptions {
        ZoneOptions {
            cause: Some(self.departure),
            ..Default::default()
        }
    }
}

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    at: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if domain(state, catalog, entry, at)?.is_some() {
        Ok(Request {
            stack: entry.id,
            path: at.clone(),
            actor: entry.object.controller,
            movement: None,
        }
        .pending(entry))
    } else {
        Ok(completed(false))
    }
}

fn finish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    domain: Domain,
    library_moves: usize,
) -> Result<EffectProgress, Error> {
    events::shuffle_library_for_effect(state, domain.owner, Some(domain.departure))
        .map_err(|error| effect_error(entry, error))?;
    events::publish_library_result(
        state,
        catalog,
        events::CommittedLibraryAction {
            actor: entry.object.controller,
            library_owner: domain.owner,
            cause: Some(domain.departure),
            kind: events::LibraryActionKind::Search {
                searched: domain.searched_library,
                moved: u32::try_from(library_moves)
                    .map_err(|_| invalid_state("library exile count exceeds its result bound"))?,
                shuffled: true,
            },
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

impl Request {
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }
    pub(crate) fn actor(&self) -> SeatId {
        self.movement
            .as_ref()
            .map_or(self.actor, |movement| movement.continuation.choice().actor)
    }

    pub(crate) fn zone_choice(&self) -> Option<&events::ZoneChoice> {
        self.movement
            .as_ref()
            .map(|movement| movement.continuation.choice())
    }

    fn checked_domain(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Domain, Error> {
        if entry.id != self.stack || entry.object.controller != self.actor {
            return Err(invalid_state(
                "named exile changed its resolving frame or authorized searcher",
            ));
        }
        let domain = domain(state, catalog, entry, &self.path)?
            .ok_or_else(|| invalid_state("named exile lost the prior controller's search"))?;
        if let Some(movement) = &self.movement {
            let proposals = domain.proposals(state, entry, &movement.selected)?;
            movement.approval.validate_effect_objects(
                state,
                entry,
                &self.path,
                &movement.selected,
            )?;
            if movement.approval.actor() != self.actor
                || proposals != movement.continuation.proposals()
                || &domain.options() != movement.continuation.options()
            {
                return Err(invalid_state(
                    "named exile continuation changed its declared movement",
                ));
            }
            events::validate_zone_continuation(state, catalog, &movement.continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        Ok(domain)
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.checked_domain(state, catalog, entry).map(|_| ())
    }

    pub(crate) fn prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if self.movement.is_some() {
            return Ok(None);
        }
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the searching player may inspect the held search",
            ));
        }
        let domain = self.checked_domain(state, catalog, entry)?;
        Ok(Some(AuthorizedPrivatePrompt {
            owner: domain.owner,
            ordered: false,
            observed: domain.observed,
            operand: PrivateOperand::SearchDepartedName,
        }))
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let domain = self.checked_domain(state, catalog, entry)?;
        if let Some(choice) = self.zone_choice() {
            return scheduler::zone_choice_slot(choice);
        }
        let max = u16::try_from(domain.eligible.len())
            .map_err(|_| invalid_state("named exile exceeds the wire domain"))?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min: domain.mandatory.len() as u16,
            max,
            options: domain
                .eligible
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(super) fn resume(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        let domain = self.checked_domain(state, catalog, entry)?;
        if grant.actor() != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "named exile decision belongs to a different pilot",
            ));
        }
        let (selected, approval, progress) = if let Some(movement) = self.movement.take() {
            let answer = scheduler::decode_zone_choice(movement.continuation.choice(), selection)?;
            let progress =
                events::resume_zone_change(state, catalog, movement.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
            (movement.selected, movement.approval, progress)
        } else {
            let selected = replies::decode_selection_cards(
                selection,
                &domain.eligible,
                domain.mandatory.len(),
                domain.eligible.len(),
            )?;
            domain.validate_selection(&selected)?;
            if selected.is_empty() {
                return finish(state, catalog, entry, domain, 0);
            }
            let approval = grant.seal_effect_objects(state, entry, &self.path, &selected)?;
            let progress = events::prepare_zone_with_options(
                state,
                catalog,
                domain.proposals(state, entry, &selected)?,
                domain.options(),
            )
            .map_err(|error| effect_error(entry, error))?;
            (selected, approval, progress)
        };
        match progress {
            ZoneProgress::Awaiting(continuation) => {
                self.movement = Some(Movement {
                    selected,
                    approval,
                    continuation,
                });
                Ok(self.pending(entry))
            }
            ZoneProgress::Complete(draft) => {
                let arrivals = events::commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                let library_moves = arrivals
                    .iter()
                    .filter(|arrival| arrival.departure.origin == Zone::Library)
                    .count();
                finish(state, catalog, entry, domain, library_moves)
            }
        }
    }

    fn pending(self, entry: &StackEntry) -> EffectProgress {
        pending_effect(
            entry,
            PendingInstruction::SearchDepartedName {
                request: Box::new(self),
            },
        )
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::{
        Game,
        artifacts::{
            AbilityKind, CardDefinition, CardType, ManaCost, ObjectPredicate, TargetRequirement,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig},
        wire::{Action, ChoiceInput, Command, Viewer},
    };
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn definition(
        id: &str,
        name: &str,
        card_type: CardType,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            source: fixture_card_provenance(),
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                targets,
                instructions,
            )],
        }
    }

    fn issue(
        game: &Game,
        actor: SeatId,
        predicate: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Command {
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| predicate(&offer.action))
            .unwrap();
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    }

    #[test]
    fn named_exile_retains_the_departed_controllers_search_and_public_obligation() {
        let grant = definition(
            "c2957918-ca3b-4e56-90cc-964ac38bdd11",
            "Search and Exile",
            CardType::Sorcery,
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact],
                    ..Default::default()
                },
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::Exile { target: 0 },
                    Operation::SearchDepartedNameAcrossZones { all_matches: true },
                ],
            }],
        );
        let matching = definition(
            "ef337234-95bc-4023-a4e7-3fe4fce55764",
            "Matching Relic",
            CardType::Artifact,
            vec![],
            vec![],
        );
        let other = definition(
            "09104835-baec-4753-9c9a-556cb32fa783",
            "Unrelated Relic",
            CardType::Artifact,
            vec![],
            vec![],
        );
        let catalog = Arc::new(
            fixture_catalog_v6(vec![grant.clone(), matching.clone(), other.clone()]).unwrap(),
        );
        let card = |definition: &CardDefinition, owner, controller, zone| FixtureCard {
            definition: definition.id.clone(),
            owner,
            controller,
            zone,
            tapped: false,
            commander: false,
        };
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "departed-name-retains-controller".into(),
                seed: 47,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    card(&grant, A, A, Zone::Hand),
                    card(&matching, C, B, Zone::Battlefield),
                    card(&matching, B, B, Zone::Graveyard),
                    card(&matching, B, B, Zone::Hand),
                    card(&matching, B, B, Zone::Library),
                    card(&other, B, B, Zone::Library),
                    card(&matching, C, C, Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let reference = |game: &Game, definition: &CardDefinition, zone, owner| {
            game.trusted_state()
                .cards()
                .find(|card| {
                    card.definition == definition.id && card.zone == zone && card.owner == owner
                })
                .unwrap()
                .reference()
        };
        let target = reference(&game, &matching, Zone::Battlefield, C);
        let grave = reference(&game, &matching, Zone::Graveyard, B);
        let spare = reference(&game, &matching, Zone::Hand, B);
        let library = reference(&game, &matching, Zone::Library, B);
        let foreign = reference(&game, &matching, Zone::Graveyard, C);
        let value = |object| ChoiceValue::Target {
            target: Target::Object { object },
        };
        let cast = |object| issue(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![value(object)],
            }],
        );
        let wrong_zone = cast(grave);
        let cast = cast(target);
        let before = game.snapshot();
        assert!(game.submit(&wrong_zone).is_err());
        assert_eq!(game.snapshot(), before);
        game.submit(&cast).unwrap();
        for actor in [A, B, C] {
            let pass = issue(&game, actor, |action| *action == Action::Pass, vec![]);
            game.submit(&pass).unwrap();
        }
        for observer in [B, C] {
            let view = game.observe(Viewer::Seat(observer)).unwrap();
            assert!(view.decision.is_none());
            assert!(view.private_selection_advice().is_none());
        }
        let view = game.observe(Viewer::Seat(A)).unwrap();
        let advice = view.private_selection_advice().unwrap();
        let previews: Vec<_> = advice.options.iter().map(|preview| preview.issued.clone()).collect();
        assert_eq!(previews.len(), 3);
        for object in [grave, spare, library] {
            assert!(previews.contains(&value(object)));
        }
        let reply = |game: &Game, selected: &[ObjectRef]| {
            issue(
                game,
                A,
                |action| *action == Action::Choose,
                vec![ChoiceInput {
                    slot: replies::SELECTION_CARDS.into(),
                    values: selected.iter().copied().map(value).collect(),
                }],
            )
        };
        let held = game.snapshot();
        for invalid in [reply(&game, &[library]), reply(&game, &[grave, foreign])] {
            assert_eq!(
                game.submit(&invalid).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(game.snapshot(), held);
        }
        let mut replay = Game::restore(catalog, held).unwrap();
        let chosen = reply(&game, &[grave, library]);
        let actual = game.submit(&chosen).unwrap();
        assert_eq!(actual.events, replay.submit(&chosen).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        for object in [target, grave, library] {
            assert_eq!(
                game.trusted_state().card(object.id).unwrap().zone,
                Zone::Exile
            );
        }
        assert_eq!(game.trusted_state().object(spare).unwrap().zone, Zone::Hand);
        assert_eq!(
            game.trusted_state().object(foreign).unwrap().zone,
            Zone::Graveyard
        );
        assert!(
            actual
                .events
                .iter()
                .any(|event| matches!(event.kind, crate::game::events::EventKind::LibraryShuffled { owner: B }))
        );
    }
}
