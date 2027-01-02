//! Search privately, publish only the found cards, then bind the public choice.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::search_partition::{Presentation, Revealed, Partitioned, Phase, Request};

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use crate::compat::{cause, completed, effect_error, event_at, invalid_state, pending_effect, replies};
use crate::host::{
    CommittedLibraryAction, EffectProgress, EffectsPrivateHost, LibrarySearchDecision, ZoneProgress,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{LibraryInstruction, RevealedSearchPartition};
use np_card_program::artifacts::{Operation, RecipientRef};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::{EventKind, LibraryActionKind, ZoneChoice, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::{LibraryPileReply, NativeDecisionReceipt, SchedulerEvent, StackEntry};
use np_rules_state_data::state::{ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use super::private_selection::{self, AuthorizedPrivatePrompt, PrivateOperand};


pub trait PresentationExt: Sized {
    fn title(self) -> &'static str;
}

impl PresentationExt for Presentation {
    fn title(self) -> &'static str {
        match self {
            Self::Search => "Choose cards to reveal from your library",
            Self::SearchExactPair => "Choose two different eligible names, or choose no cards",
            Self::ChooseForHand => "Choose the revealed card to put into hand",
            Self::ChooseForGraveyard => "Choose the revealed cards to put into the graveyard",
            Self::OrderGraveyard => "Order the graveyard cards, top first",
        }
    }
}


pub fn begin(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    partition: RevealedSearchPartition,
) -> Result<EffectProgress, Error> {
    let owner = entry.object.controller;
    if partition == RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand {
        let request = Request {
            stack: entry.id,
            path,
            owner,
            opponent: owner,
            partition,
            search_approval: None,
            opponent_event: None,
            phase: Phase::Offer,
        };
        request.validate(host, state, catalog, entry)?;
        return Ok(pending_effect(
            host,
            entry,
            PendingInstruction::SearchPartition { request },
        ));
    }
    let Some(opponent) = host.batch_bound_player(
        state,
        catalog,
        entry,
        &RecipientRef::AnnouncedTarget { slot: 0 },
    )?
    else {
        return Ok(completed(false));
    };
    if !entry.targets_checked
        || catalog.schema_version() < 6
        || owner == opponent
        || !matches!(host.operation_at(catalog, entry, &path)?,
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition: actual } }
                if *actual == partition)
    {
        return Err(invalid_state(
            "public search lost its admitted resolving frame",
        ));
    }

    let Some(domain) = search_domain(host, state, catalog, entry, owner)? else {
        // Search prevention leaves the separately required shuffle intact.
        host.shuffle_library_for_effect(state, owner, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        host.publish_library_result(
            state,
            catalog,
            CommittedLibraryAction {
                actor: owner,
                library_owner: owner,
                cause: cause(entry),
                kind: LibraryActionKind::Search {
                    searched: false,
                    moved: 0,
                    shuffled: true,
                },
            },
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    };
    if domain.subjects().is_empty() {
        return finish(host, state, catalog, entry, owner, 0);
    }
    Ok(pending_effect(
        host,
        entry,
        PendingInstruction::SearchPartition {
            request: Request {
                stack: entry.id,
                path,
                owner,
                opponent,
                partition,
                search_approval: None,
                opponent_event: None,
                phase: Phase::Search { domain },
            },
        },
    ))
}

fn search_domain(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<Option<PrivateDomain>, Error> {
    let scope = match private_selection::evaluate_search_decision(host, state, catalog, entry, owner)? {
        LibrarySearchDecision::Prohibited => return Ok(None),
        LibrarySearchDecision::Allowed => PrivateZoneScope::Library,
        LibrarySearchDecision::TopOnly { count } => PrivateZoneScope::LibraryTop {
            requested: usize::try_from(count)
                .map_err(|_| invalid_state("search prefix exceeds platform size"))?,
        },
    };
    host.inspect_private_domain(state, owner, owner, scope)
        .map(Some)
        .map_err(|error| effect_error(entry, error))
}

fn finish(
    host: &dyn EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    moved: usize,
) -> Result<EffectProgress, Error> {
    host.library_finish_search(state, catalog, entry, owner, owner, moved)?;
    Ok(completed(true))
}

fn search_bounds(partition: RevealedSearchPartition, available: usize) -> (usize, usize) {
    match partition {
        RevealedSearchPartition::ThreeChooseOneForHand => (available.min(3), available.min(3)),
        RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand => {
            (0, if available >= 2 { 2 } else { 0 })
        }
        RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard => {
            (0, available.min(4))
        }
    }
}

fn choose_count(partition: RevealedSearchPartition, available: usize) -> usize {
    available.min(match partition {
        RevealedSearchPartition::ThreeChooseOneForHand
        | RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand => 1,
        RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard => 2,
    })
}

fn validate_subset(
    selected: &[ObjectRef],
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<(), Error> {
    if !(min..=max).contains(&selected.len())
        || selected.iter().copied().collect::<BTreeSet<_>>().len() != selected.len()
        || selected.iter().any(|object| !offered.contains(object))
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "search reply does not match its card set",
        ));
    }
    Ok(())
}

fn validate_names(
    state: &State,
    catalog: &Catalog,
    selected: &[ObjectRef],
    partition: RevealedSearchPartition,
) -> Result<(), Error> {
    if matches!(
        partition,
        RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard
            | RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand
    ) {
        let mut names = BTreeSet::new();
        for &object in selected {
            let row = state.object(object)?;
            let definition = catalog
                .card(&row.definition)
                .ok_or_else(|| invalid_state("searched card lacks its pinned definition"))?;
            if !private_selection::insert_distinct_name(&mut names, &definition.name) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "searched cards must have different names",
                ));
            }
        }
    }
    Ok(())
}

fn graveyard(partition: RevealedSearchPartition, cards: &Partitioned) -> Vec<ObjectRef> {
    cards
        .revealed
        .selected
        .iter()
        .copied()
        .filter(|object| match partition {
            RevealedSearchPartition::ThreeChooseOneForHand
            | RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand => {
                !cards.chosen.contains(object)
            }
            RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard => {
                cards.chosen.contains(object)
            }
        })
        .collect()
}

pub trait RequestExt8: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn zone_choice(&self) -> Option<&ZoneChoice>;
    fn validate_revealed(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        revealed: &Revealed,
    ) -> Result<(), Error>;
    fn validate_partition(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &Partitioned,
    ) -> Result<(), Error>;
    fn proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        cards: &Partitioned,
        top_first: &[ObjectRef],
    ) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error>;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn is_optional_pair(&self) -> bool;
    fn opponents(&self, host: &dyn EffectsPrivateHost, state: &State) -> Vec<SeatId>;
    fn validate_found(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn validate_choice_actors(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn domain(&self) -> Option<(Vec<ObjectRef>, usize, usize, Presentation)>;
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn prompt(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error>;
    fn resume(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
    fn order_or_move(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
    ) -> Result<EffectProgress, Error>;
    fn prepare_move(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        approval: Option<NativeDecisionReceipt>,
    ) -> Result<EffectProgress, Error>;
    fn complete_move(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        approval: Option<NativeDecisionReceipt>,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error>;
}

impl RequestExt8 for Request {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        match &self.phase {
            Phase::Offer
            | Phase::Search { .. }
            | Phase::ChooseOpponent { .. }
            | Phase::Order { .. } => self.owner,
            Phase::Partition { .. } => self.opponent,
            Phase::Move { movement, .. } => movement.choice().actor,
        }
    }
    fn zone_choice(&self) -> Option<&ZoneChoice> {
        match &self.phase {
            Phase::Move { movement, .. } => Some(movement.choice()),
            _ => None,
        }
    }
    fn validate_revealed(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        revealed: &Revealed,
    ) -> Result<(), Error> {
        if search_domain(host, state, catalog, entry, self.owner)?.as_ref() != Some(&revealed.domain)
            || revealed.approval.actor() != self.owner
            || revealed.selected.is_empty()
        {
            return Err(invalid_state(
                "public search lost its original private domain and decision",
            ));
        }
        let (min, max) = search_bounds(self.partition, revealed.domain.subjects().len());
        validate_subset(&revealed.selected, revealed.domain.subjects(), min, max)?;
        self.validate_found(state, catalog, entry, &revealed.selected)?;
        let accepted = host.receipt_committed_effect_objects_event(
            &revealed.approval,
            state,
            entry,
            &self.path,
            &revealed.selected,
        )?;
        let mut public = revealed.selected.clone();
        public.sort_unstable();
        let event = event_at(state, revealed.event)
            .filter(|row| row.cause == Some(accepted))
            .ok_or_else(|| {
                invalid_state("public search reveal differs from its accepted choice")
            })?;
        if !matches!(&event.kind, EventKind::SelectedLibraryRevealed { owner, contents }
            if *owner == self.owner && contents.len() == public.len()
                && contents.iter().zip(public.iter()).all(|(face, &object)|
                    face.object == object && state.object(object).is_ok_and(|card|
                        card.zone == Zone::Library && card.owner == self.owner
                            && card.definition == face.definition)))
        {
            return Err(invalid_state(
                "public search changed its disclosed set or card identities",
            ));
        }
        Ok(())
    }
    fn validate_partition(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &Partitioned,
    ) -> Result<(), Error> {
        self.validate_revealed(host, state, catalog, entry, &cards.revealed)?;
        let count = choose_count(self.partition, cards.revealed.selected.len());
        validate_subset(&cards.chosen, &cards.revealed.selected, count, count)?;
        match &cards.approval {
            Some(approval)
                if count < cards.revealed.selected.len() && approval.actor() == self.opponent =>
            {
                let event = host.receipt_committed_effect_objects_event(
                    approval,
                    state,
                    entry,
                    &self.path,
                    &cards.chosen,
                )?;
                if event <= cards.revealed.event {
                    return Err(invalid_state(
                        "opponent choice cannot precede the public search reveal",
                    ));
                }
            }
            None if count == cards.revealed.selected.len() => {}
            _ => {
                return Err(invalid_state(
                    "public search lost the exact opponent's choice",
                ));
            }
        }
        Ok(())
    }
    fn proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        cards: &Partitioned,
        top_first: &[ObjectRef],
    ) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
        let grave = graveyard(self.partition, cards);
        validate_subset(top_first, &grave, grave.len(), grave.len())?;
        // Graveyard arrivals are appended; the last appended object is on top.
        let order = top_first
            .iter()
            .rev()
            .copied()
            .map(|object| (object, Zone::Graveyard))
            .chain(
                cards
                    .revealed
                    .selected
                    .iter()
                    .copied()
                    .filter(|object| !grave.contains(object))
                    .map(|object| (object, Zone::Hand)),
            );
        let proposals = order
            .map(|(object, destination)| {
                ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))
            })
            .collect::<Result<_, _>>()?;
        Ok((
            proposals,
            ZoneOptions {
                cause: Some(cards.revealed.event),
                ..Default::default()
            },
        ))
    }
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if catalog.schema_version() < 6
            || !entry.targets_checked
            || self.stack != entry.id
            || self.owner != entry.object.controller
            || !matches!(host.operation_at(catalog, entry, &self.path)?,
                Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } }
                    if *partition == self.partition)
        {
            return Err(invalid_state(
                "public search continuation changed its authored frame",
            ));
        }
        self.validate_choice_actors(host, state, catalog, entry)?;
        match &self.phase {
            Phase::Offer => {}
            Phase::ChooseOpponent { revealed } => {
                self.validate_revealed(host, state, catalog, entry, revealed)?;
            }
            Phase::Search { domain } => {
                if domain.subjects().is_empty()
                    || search_domain(host, state, catalog, entry, self.owner)?.as_ref()
                        != Some(domain)
                {
                    return Err(invalid_state(
                        "public search changed its private search scope",
                    ));
                }
            }
            Phase::Partition { revealed } => {
                self.validate_revealed(host, state, catalog, entry, revealed)?;
                if choose_count(self.partition, revealed.selected.len()) == revealed.selected.len()
                {
                    return Err(invalid_state(
                        "public search cannot offer a forced opponent selection",
                    ));
                }
            }
            Phase::Order { cards } => {
                self.validate_partition(host, state, catalog, entry, cards)?;
                if graveyard(self.partition, cards).len() < 2 {
                    return Err(invalid_state(
                        "public search has no meaningful graveyard order",
                    ));
                }
            }
            Phase::Move {
                cards,
                top_first,
                approval,
                movement,
            } => {
                self.validate_partition(host, state, catalog, entry, cards)?;
                match approval {
                    Some(approval) if top_first.len() > 1 && approval.actor() == self.owner => {
                        let partition = if let Some(pick) = &cards.approval {
                            host.receipt_committed_effect_objects_event(
                                pick,
                                state,
                                entry,
                                &self.path,
                                &cards.chosen,
                            )?
                        } else {
                            cards.revealed.event
                        };
                        let ordered = host.receipt_committed_effect_objects_event(
                            approval,
                            state,
                            entry,
                            &self.path,
                            top_first,
                        )?;
                        if ordered <= partition {
                            return Err(invalid_state(
                                "graveyard order requires a distinct later reply",
                            ));
                        }
                    }
                    None if top_first.len() < 2 => {}
                    _ => {
                        return Err(invalid_state(
                            "public search graveyard order lost its exact decision",
                        ));
                    }
                }
                let (proposals, options) = self.proposals(state, entry, cards, top_first)?;
                if proposals != movement.proposals() || &options != movement.options() {
                    return Err(invalid_state(
                        "public search changed movement proposals after partition",
                    ));
                }
                host.validate_zone_continuation(state, catalog, movement)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        Ok(())
    }
    fn is_optional_pair(&self) -> bool {
        self.partition == RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand
    }
    fn opponents(&self, host: &dyn EffectsPrivateHost, state: &State) -> Vec<SeatId> {
        host.apnap_order(state)
            .into_iter()
            .filter(|seat| *seat != self.owner)
            .collect()
    }
    fn validate_found(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        validate_names(state, catalog, selected, self.partition)?;
        if !self.is_optional_pair() || selected.is_empty() {
            return Ok(());
        }
        let excluded = entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|id| catalog.card_for_ability(id))
            .ok_or_else(|| {
                invalid_state("optional pair lost its original authored excluded card")
            })?;
        if selected.len() != 2
            || selected.iter().any(|object| {
                state
                    .object(*object)
                    .ok()
                    .and_then(|card| catalog.card(&card.definition))
                    .is_none_or(|card| card.name.eq_ignore_ascii_case(&excluded.name))
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "choose no cards or two different names other than the excluded name",
            ));
        }
        Ok(())
    }
    fn validate_choice_actors(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !self.is_optional_pair() {
            let target = host.batch_bound_player(
                state,
                catalog,
                entry,
                &RecipientRef::AnnouncedTarget { slot: 0 },
            )?;
            return if self.owner != self.opponent
                && target == Some(self.opponent)
                && self.search_approval.is_none()
                && self.opponent_event.is_none()
                && !matches!(self.phase, Phase::Offer | Phase::ChooseOpponent { .. })
            {
                Ok(())
            } else {
                Err(invalid_state(
                    "targeted partition lost its announced opponent",
                ))
            };
        }

        if matches!(self.phase, Phase::Offer) {
            if self.search_approval.is_some()
                || self.opponent_event.is_some()
                || self.opponent != self.owner
            {
                return Err(invalid_state(
                    "optional pair offer contains a premature choice",
                ));
            }
            return Ok(());
        }

        let approval = self
            .search_approval
            .as_ref()
            .filter(|approval| approval.actor() == self.owner)
            .ok_or_else(|| {
                invalid_state("optional pair lacks the controller's permission to search")
            })?;
        host.receipt_validate_optional_effect(approval, state, entry, &self.path)?;
        let reveal = match &self.phase {
            Phase::Search { .. } | Phase::ChooseOpponent { .. } => {
                if self.opponent != self.owner
                    || self.opponent_event.is_some()
                    || matches!(self.phase, Phase::ChooseOpponent { .. })
                        && self.opponents(host, state).len() < 2
                {
                    return Err(invalid_state(
                        "optional pair has an invalid pending opponent selection",
                    ));
                }
                return Ok(());
            }
            Phase::Partition { revealed } => revealed.event,
            Phase::Order { cards } | Phase::Move { cards, .. } => cards.revealed.event,
            Phase::Offer => unreachable!("offer handled before approval"),
        };
        let opponents = self.opponents(host, state);
        if !opponents.contains(&self.opponent) {
            return Err(invalid_state(
                "optional pair chooser is not a live opponent",
            ));
        }
        if let Some(id) = self.opponent_event {
            let valid = id > reveal && opponents.len() > 1
                && event_at(state, id).is_some_and(|event| {
                    event.cause == Some(reveal) && matches!(&event.kind,
                        EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                            actor, stack, path, reply: LibraryPileReply::Opponent { seat },
                        }) if *actor == self.owner && *stack == self.stack && *path == self.path && *seat == self.opponent)
                });
            if !valid {
                return Err(invalid_state(
                    "optional pair lost the public opponent selection receipt",
                ));
            }
        } else if opponents.as_slice() != [self.opponent] {
            return Err(invalid_state("optional pair lacks the chosen opponent"));
        }
        Ok(())
    }
    fn domain(&self) -> Option<(Vec<ObjectRef>, usize, usize, Presentation)> {
        match &self.phase {
            Phase::Search { domain } => {
                let (min, max) = search_bounds(self.partition, domain.subjects().len());
                let mut candidates = domain.subjects().to_vec();
                // Searching the full library grants identity inspection, not its order.
                // A restricted prefix may likewise be inspected without disclosing its order.
                candidates.sort_unstable();
                Some((
                    candidates,
                    min,
                    max,
                    if self.is_optional_pair() {
                        Presentation::SearchExactPair
                    } else {
                        Presentation::Search
                    },
                ))
            }
            Phase::Partition { revealed } => {
                let count = choose_count(self.partition, revealed.selected.len());
                let mut candidates = revealed.selected.clone();
                candidates.sort_unstable();
                let presentation = match self.partition {
                    RevealedSearchPartition::ThreeChooseOneForHand
                    | RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand => {
                        Presentation::ChooseForHand
                    }
                    RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard => {
                        Presentation::ChooseForGraveyard
                    }
                };
                Some((candidates, count, count, presentation))
            }
            Phase::Order { cards } => {
                let mut candidates = graveyard(self.partition, cards);
                candidates.sort_unstable();
                let count = candidates.len();
                Some((candidates, count, count, Presentation::OrderGraveyard))
            }
            Phase::Offer | Phase::ChooseOpponent { .. } | Phase::Move { .. } => None,
        }
    }
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(choice) = self.zone_choice() {
            return host.zone_choice_slot(choice);
        }
        if matches!(self.phase, Phase::Offer) {
            return Ok(ChoiceSlot {
                id: "optional_effect".into(),
                min: 1,
                max: 1,
                options: ["apply", "decline"]
                    .into_iter()
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .collect(),
            });
        }
        if matches!(self.phase, Phase::ChooseOpponent { .. }) {
            return Ok(ChoiceSlot {
                id: "search_partition_opponent".into(),
                min: 1,
                max: 1,
                options: self
                    .opponents(host, state)
                    .into_iter()
                    .map(|seat| ChoiceValue::Target {
                        target: Target::Player { seat },
                    })
                    .collect(),
            });
        }
        let (mut candidates, min, mut max, presentation) = self
            .domain()
            .ok_or_else(|| invalid_state("public search lacks its scoped card options"))?;
        if presentation == Presentation::SearchExactPair {
            let excluded = entry
                .object
                .program
                .ability
                .as_deref()
                .and_then(|id| catalog.card_for_ability(id))
                .ok_or_else(|| invalid_state("optional pair lost its original excluded card"))?;
            let mut eligible = Vec::new();
            let mut names = BTreeSet::new();
            for object in candidates {
                let definition = catalog
                    .card(&state.object(object)?.definition)
                    .ok_or_else(|| invalid_state("optional pair candidate lacks its definition"))?;
                if !definition.name.eq_ignore_ascii_case(&excluded.name) {
                    eligible.push(object);
                    private_selection::insert_distinct_name(&mut names, &definition.name);
                }
            }
            max = if names.len() >= 2 { 2 } else { 0 };
            candidates = eligible;
        }
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min: min as u16,
            max: max as u16,
            options: candidates
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }
    fn prompt(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if viewer != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "public search decision belongs to another pilot",
            ));
        }
        self.validate(host, state, catalog, entry)?;
        Ok(self
            .domain()
            .map(|(observed, _, _, stage)| AuthorizedPrivatePrompt {
                owner: self.owner,
                ordered: stage == Presentation::OrderGraveyard,
                observed,
                operand: PrivateOperand::SearchPartition(stage),
            }))
    }
    fn resume(
        mut self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        if grant.actor() != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "public search reply belongs to another pilot",
            ));
        }
        let selected = if self.domain().is_some() {
            let slot = self.slot(host, state, catalog, entry)?;
            let candidates = slot
                .options
                .iter()
                .map(|value| match value {
                    ChoiceValue::Target {
                        target: Target::Object { object },
                    } => Ok(*object),
                    _ => Err(invalid_state(
                        "public search card offer lost its object domain",
                    )),
                })
                .collect::<Result<Vec<_>, _>>()?;
            Some(replies::decode_selection_cards(
                selection,
                &candidates,
                usize::from(slot.min),
                usize::from(slot.max),
            )?)
        } else {
            None
        };
        match self.phase.clone() {
            Phase::Offer => {
                let [input] = selection.choices.as_slice() else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "choose whether to search",
                    ));
                };
                let [ChoiceValue::Option { id }] = input.values.as_slice() else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "choose whether to search",
                    ));
                };
                if input.slot != "optional_effect" || !matches!(id.as_str(), "apply" | "decline") {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "unknown optional search response",
                    ));
                }
                if id == "decline" {
                    return Ok(completed(false));
                }
                let Some(domain) = search_domain(host, state, catalog, entry, self.owner)? else {
                    return Ok(completed(false));
                };
                let approval = host.receipt_seal_optional_effect(grant, state, entry, &self.path)?;
                if domain.subjects().is_empty() {
                    return finish(host, state, catalog, entry, self.owner, 0);
                }
                self.search_approval = Some(approval);
                self.phase = Phase::Search { domain };
            }
            Phase::ChooseOpponent { revealed } => {
                let [input] = selection.choices.as_slice() else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "choose one opponent from the issued domain",
                    ));
                };
                let [
                    ChoiceValue::Target {
                        target: Target::Player { seat },
                    },
                ] = input.values.as_slice()
                else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "choose one opponent from the issued domain",
                    ));
                };
                if input.slot != "search_partition_opponent"
                    || !self.opponents(host, state).contains(seat)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "opponent was outside the issued domain",
                    ));
                }
                let event = host
                    .emit_caused(
                        state,
                        revealed.event,
                        EventKind::Scheduler(SchedulerEvent::LibraryPileReply {
                            actor: self.owner,
                            stack: self.stack,
                            path: self.path.clone(),
                            reply: LibraryPileReply::Opponent { seat: *seat },
                        }),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                self.opponent = *seat;
                self.opponent_event = Some(event);
                self.phase = Phase::Partition { revealed };
            }
            Phase::Search { domain } => {
                let selected =
                    selected.ok_or_else(|| invalid_state("search reply lost its selection"))?;
                self.validate_found(state, catalog, entry, &selected)?;
                if selected.is_empty() {
                    // A legal zero-result search has no nonempty object grant to seal.
                    return finish(host, state, catalog, entry, self.owner, 0);
                }
                let approval =
                    host.receipt_seal_effect_objects(grant, state, entry, &self.path, &selected)?;
                let accepted = host.receipt_committed_effect_objects_event(
                    &approval,
                    state,
                    entry,
                    &self.path,
                    &selected,
                )?;
                let mut public = selected.clone();
                public.sort_unstable();
                let event = host
                    .publish_selected_library_reveal(state, self.owner, &public, Some(accepted))
                    .map_err(|error| effect_error(entry, error))?
                    .ok_or_else(|| invalid_state("public search did not disclose its found set"))?;
                let revealed = Revealed {
                    domain,
                    selected,
                    approval,
                    event,
                };
                if self.is_optional_pair() {
                    match self.opponents(host, state).as_slice() {
                        [opponent] => self.opponent = *opponent,
                        [] => return Err(invalid_state("revealed pair has no live opponent")),
                        _ => {
                            self.phase = Phase::ChooseOpponent { revealed };
                            return Ok(pending_effect(
                                host,
                                entry,
                                PendingInstruction::SearchPartition { request: self },
                            ));
                        }
                    }
                }
                if choose_count(self.partition, revealed.selected.len()) == revealed.selected.len()
                {
                    let chosen = revealed.selected.clone();
                    return self.order_or_move(
                        host,
                        state,
                        catalog,
                        entry,
                        Partitioned {
                            revealed,
                            chosen,
                            approval: None,
                        },
                    );
                }
                self.phase = Phase::Partition { revealed };
            }
            Phase::Partition { revealed } => {
                let chosen =
                    selected.ok_or_else(|| invalid_state("partition lost its selection"))?;
                let approval = Some(
                    host.receipt_seal_effect_objects(grant, state, entry, &self.path, &chosen)?,
                );
                return self.order_or_move(
                    host,
                    state,
                    catalog,
                    entry,
                    Partitioned {
                        revealed,
                        chosen,
                        approval,
                    },
                );
            }
            Phase::Order { cards } => {
                let top_first =
                    selected.ok_or_else(|| invalid_state("graveyard order lost its selection"))?;
                let approval = Some(
                    host.receipt_seal_effect_objects(grant, state, entry, &self.path, &top_first)?,
                );
                return self.prepare_move(host, state, catalog, entry, cards, top_first, approval);
            }
            Phase::Move {
                cards,
                top_first,
                approval,
                movement,
            } => {
                let response =
                    host.decode_zone_choice(movement.choice(), selection, grant.actor())?;
                let progress = host
                    .resume_zone_change(state, catalog, movement, response)
                    .map_err(|error| effect_error(entry, error))?;
                return self.complete_move(
                    host, state, catalog, entry, cards, top_first, approval, progress,
                );
            }
        }
        Ok(pending_effect(
            host,
            entry,
            PendingInstruction::SearchPartition { request: self },
        ))
    }
    fn order_or_move(
        mut self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
    ) -> Result<EffectProgress, Error> {
        let grave = graveyard(self.partition, &cards);
        if grave.len() > 1 {
            self.phase = Phase::Order { cards };
            Ok(pending_effect(
                host,
                entry,
                PendingInstruction::SearchPartition { request: self },
            ))
        } else {
            self.prepare_move(host, state, catalog, entry, cards, grave, None)
        }
    }
    fn prepare_move(
        self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        approval: Option<NativeDecisionReceipt>,
    ) -> Result<EffectProgress, Error> {
        let (proposals, options) = self.proposals(state, entry, &cards, &top_first)?;
        let progress = host
            .prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        self.complete_move(
            host, state, catalog, entry, cards, top_first, approval, progress,
        )
    }
    fn complete_move(
        mut self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        approval: Option<NativeDecisionReceipt>,
        progress: ZoneProgress,
    ) -> Result<EffectProgress, Error> {
        match progress {
            ZoneProgress::Awaiting(movement) => {
                self.phase = Phase::Move {
                    cards,
                    top_first,
                    approval,
                    movement,
                };
                Ok(pending_effect(
                    host,
                    entry,
                    PendingInstruction::SearchPartition { request: self },
                ))
            }
            ZoneProgress::Complete(draft) => {
                let arrivals = host
                    .commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                finish(host, state, catalog, entry, self.owner, arrivals.len())
            }
        }
    }
}
#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_pairs_bind_decline_and_the_later_opponent_to_the_revealed_pair() {}
}
