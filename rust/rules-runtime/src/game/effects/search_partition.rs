//! Search privately, publish only the found cards, then bind the public choice.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{LibraryInstruction, RevealedSearchPartition};
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::events::{
    self, EventId, EventKind, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use super::private_selection::{self, AuthorizedPrivatePrompt, PrivateOperand};
use super::static_permissions::LibrarySearchDecision;
use super::{
    EffectProgress, PendingInstruction, cause, completed, effect_error, invalid_state, library,
    path, pending_effect,
};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum Presentation {
    Search,
    SearchExactPair,
    ChooseForHand,
    ChooseForGraveyard,
    OrderGraveyard,
}

impl Presentation {
    pub(crate) fn title(self) -> &'static str {
        match self {
            Self::Search => "Choose cards to reveal from your library",
            Self::SearchExactPair => "Choose two different eligible names, or choose no cards",
            Self::ChooseForHand => "Choose the revealed card to put into hand",
            Self::ChooseForGraveyard => "Choose the revealed cards to put into the graveyard",
            Self::OrderGraveyard => "Order the graveyard cards, top first",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Revealed {
    domain: PrivateDomain,
    selected: Vec<ObjectRef>,
    approval: NativeDecisionReceipt,
    event: EventId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Partitioned {
    revealed: Revealed,
    chosen: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approval: Option<NativeDecisionReceipt>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Phase {
    Offer,
    Search {
        domain: PrivateDomain,
    },
    ChooseOpponent {
        revealed: Revealed,
    },
    Partition {
        revealed: Revealed,
    },
    Order {
        cards: Partitioned,
    },
    Move {
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        approval: Option<NativeDecisionReceipt>,
        movement: ZoneContinuation,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    path: InstructionPath,
    owner: SeatId,
    opponent: SeatId,
    partition: RevealedSearchPartition,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    search_approval: Option<NativeDecisionReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    opponent_event: Option<EventId>,
    phase: Phase,
}

pub(super) fn begin(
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
        request.validate(state, catalog, entry)?;
        return Ok(pending_effect(
            entry,
            PendingInstruction::SearchPartition { request },
        ));
    }
    let Some(opponent) = super::batch::bound_player(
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
        || !matches!(path::operation_at(catalog, entry, &path)?,
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition: actual } }
                if *actual == partition)
    {
        return Err(invalid_state(
            "public search lost its admitted resolving frame",
        ));
    }

    let Some(domain) = search_domain(state, catalog, entry, owner)? else {
        // Search prevention leaves the separately required shuffle intact.
        events::shuffle_library_for_effect(state, owner, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        events::publish_library_result(
            state,
            catalog,
            events::CommittedLibraryAction {
                actor: owner,
                library_owner: owner,
                cause: cause(entry),
                kind: events::LibraryActionKind::Search {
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
        return finish(state, catalog, entry, owner, 0);
    }
    Ok(pending_effect(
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<Option<PrivateDomain>, Error> {
    let scope = match private_selection::evaluate_search_decision(state, catalog, entry, owner)? {
        LibrarySearchDecision::Prohibited => return Ok(None),
        LibrarySearchDecision::Allowed => PrivateZoneScope::Library,
        LibrarySearchDecision::TopOnly { count } => PrivateZoneScope::LibraryTop {
            requested: usize::try_from(count)
                .map_err(|_| invalid_state("search prefix exceeds platform size"))?,
        },
    };
    state
        .inspect_private_domain(owner, owner, scope)
        .map(Some)
        .map_err(|error| effect_error(entry, error))
}

fn finish(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    moved: usize,
) -> Result<EffectProgress, Error> {
    library::finish_search(state, catalog, entry, owner, owner, moved)?;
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

impl Request {
    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn actor(&self) -> SeatId {
        match &self.phase {
            Phase::Offer
            | Phase::Search { .. }
            | Phase::ChooseOpponent { .. }
            | Phase::Order { .. } => self.owner,
            Phase::Partition { .. } => self.opponent,
            Phase::Move { movement, .. } => movement.choice().actor,
        }
    }

    pub(crate) fn zone_choice(&self) -> Option<&events::ZoneChoice> {
        match &self.phase {
            Phase::Move { movement, .. } => Some(movement.choice()),
            _ => None,
        }
    }

    fn validate_revealed(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        revealed: &Revealed,
    ) -> Result<(), Error> {
        if search_domain(state, catalog, entry, self.owner)?.as_ref() != Some(&revealed.domain)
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
        let accepted = revealed.approval.committed_effect_objects_event(
            state,
            entry,
            &self.path,
            &revealed.selected,
        )?;
        let mut public = revealed.selected.clone();
        public.sort_unstable();
        let event = events::event_at(state, revealed.event)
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
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &Partitioned,
    ) -> Result<(), Error> {
        self.validate_revealed(state, catalog, entry, &cards.revealed)?;
        let count = choose_count(self.partition, cards.revealed.selected.len());
        validate_subset(&cards.chosen, &cards.revealed.selected, count, count)?;
        match &cards.approval {
            Some(approval)
                if count < cards.revealed.selected.len() && approval.actor() == self.opponent =>
            {
                let event = approval.committed_effect_objects_event(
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

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if catalog.schema_version() < 6
            || !entry.targets_checked
            || self.stack != entry.id
            || self.owner != entry.object.controller
            || !matches!(path::operation_at(catalog, entry, &self.path)?,
                Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } }
                    if *partition == self.partition)
        {
            return Err(invalid_state(
                "public search continuation changed its authored frame",
            ));
        }
        self.validate_choice_actors(state, catalog, entry)?;
        match &self.phase {
            Phase::Offer => {}
            Phase::ChooseOpponent { revealed } => {
                self.validate_revealed(state, catalog, entry, revealed)?;
            }
            Phase::Search { domain } => {
                if domain.subjects().is_empty()
                    || search_domain(state, catalog, entry, self.owner)?.as_ref() != Some(domain)
                {
                    return Err(invalid_state(
                        "public search changed its private search scope",
                    ));
                }
            }
            Phase::Partition { revealed } => {
                self.validate_revealed(state, catalog, entry, revealed)?;
                if choose_count(self.partition, revealed.selected.len()) == revealed.selected.len()
                {
                    return Err(invalid_state(
                        "public search cannot offer a forced opponent selection",
                    ));
                }
            }
            Phase::Order { cards } => {
                self.validate_partition(state, catalog, entry, cards)?;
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
                self.validate_partition(state, catalog, entry, cards)?;
                match approval {
                    Some(approval) if top_first.len() > 1 && approval.actor() == self.owner => {
                        let partition = if let Some(pick) = &cards.approval {
                            pick.committed_effect_objects_event(
                                state,
                                entry,
                                &self.path,
                                &cards.chosen,
                            )?
                        } else {
                            cards.revealed.event
                        };
                        let ordered = approval
                            .committed_effect_objects_event(state, entry, &self.path, top_first)?;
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
                events::validate_zone_continuation(state, catalog, movement)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        Ok(())
    }

    fn is_optional_pair(&self) -> bool {
        self.partition == RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand
    }

    fn opponents(&self, state: &State) -> Vec<SeatId> {
        scheduler::apnap_order(state)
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
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !self.is_optional_pair() {
            let target = super::batch::bound_player(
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
        approval.validate_optional_effect(state, entry, &self.path)?;
        let reveal = match &self.phase {
            Phase::Search { .. } | Phase::ChooseOpponent { .. } => {
                if self.opponent != self.owner
                    || self.opponent_event.is_some()
                    || matches!(self.phase, Phase::ChooseOpponent { .. })
                        && self.opponents(state).len() < 2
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
        let opponents = self.opponents(state);
        if !opponents.contains(&self.opponent) {
            return Err(invalid_state(
                "optional pair chooser is not a live opponent",
            ));
        }
        if let Some(id) = self.opponent_event {
            let valid = id > reveal && opponents.len() > 1
                && events::event_at(state, id).is_some_and(|event| {
                    event.cause == Some(reveal) && matches!(&event.kind,
                        EventKind::Scheduler(scheduler::SchedulerEvent::LibraryPileReply {
                            actor, stack, path, reply: scheduler::LibraryPileReply::Opponent { seat },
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

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        if let Some(choice) = self.zone_choice() {
            return scheduler::zone_choice_slot(choice);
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
                    .opponents(state)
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

    pub(crate) fn prompt(
        &self,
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
        self.validate(state, catalog, entry)?;
        Ok(self
            .domain()
            .map(|(observed, _, _, stage)| AuthorizedPrivatePrompt {
                owner: self.owner,
                ordered: stage == Presentation::OrderGraveyard,
                observed,
                operand: PrivateOperand::SearchPartition(stage),
            }))
    }

    pub(super) fn resume(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, catalog, entry)?;
        if grant.actor() != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "public search reply belongs to another pilot",
            ));
        }
        let selected = if self.domain().is_some() {
            let slot = self.slot(state, catalog, entry)?;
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
                let Some(domain) = search_domain(state, catalog, entry, self.owner)? else {
                    return Ok(completed(false));
                };
                let approval = grant.seal_optional_effect(state, entry, &self.path)?;
                if domain.subjects().is_empty() {
                    return finish(state, catalog, entry, self.owner, 0);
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
                    || !self.opponents(state).contains(seat)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "opponent was outside the issued domain",
                    ));
                }
                let event = events::emit_caused(
                    state,
                    revealed.event,
                    EventKind::Scheduler(scheduler::SchedulerEvent::LibraryPileReply {
                        actor: self.owner,
                        stack: self.stack,
                        path: self.path.clone(),
                        reply: scheduler::LibraryPileReply::Opponent { seat: *seat },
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
                    return finish(state, catalog, entry, self.owner, 0);
                }
                let approval = grant.seal_effect_objects(state, entry, &self.path, &selected)?;
                let accepted =
                    approval.committed_effect_objects_event(state, entry, &self.path, &selected)?;
                let mut public = selected.clone();
                public.sort_unstable();
                let event = events::publish_selected_library_reveal(
                    state,
                    self.owner,
                    &public,
                    Some(accepted),
                )
                .map_err(|error| effect_error(entry, error))?
                .ok_or_else(|| invalid_state("public search did not disclose its found set"))?;
                let revealed = Revealed {
                    domain,
                    selected,
                    approval,
                    event,
                };
                if self.is_optional_pair() {
                    match self.opponents(state).as_slice() {
                        [opponent] => self.opponent = *opponent,
                        [] => return Err(invalid_state("revealed pair has no live opponent")),
                        _ => {
                            self.phase = Phase::ChooseOpponent { revealed };
                            return Ok(pending_effect(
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
                let approval = Some(grant.seal_effect_objects(state, entry, &self.path, &chosen)?);
                return self.order_or_move(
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
                let approval =
                    Some(grant.seal_effect_objects(state, entry, &self.path, &top_first)?);
                return self.prepare_move(state, catalog, entry, cards, top_first, approval);
            }
            Phase::Move {
                cards,
                top_first,
                approval,
                movement,
            } => {
                let response = scheduler::decode_zone_choice(movement.choice(), selection)?;
                let progress = events::resume_zone_change(state, catalog, movement, response)
                    .map_err(|error| effect_error(entry, error))?;
                return self
                    .complete_move(state, catalog, entry, cards, top_first, approval, progress);
            }
        }
        Ok(pending_effect(
            entry,
            PendingInstruction::SearchPartition { request: self },
        ))
    }

    fn order_or_move(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
    ) -> Result<EffectProgress, Error> {
        let grave = graveyard(self.partition, &cards);
        if grave.len() > 1 {
            self.phase = Phase::Order { cards };
            Ok(pending_effect(
                entry,
                PendingInstruction::SearchPartition { request: self },
            ))
        } else {
            self.prepare_move(state, catalog, entry, cards, grave, None)
        }
    }

    fn prepare_move(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: Partitioned,
        top_first: Vec<ObjectRef>,
        approval: Option<NativeDecisionReceipt>,
    ) -> Result<EffectProgress, Error> {
        let (proposals, options) = self.proposals(state, entry, &cards, &top_first)?;
        let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        self.complete_move(state, catalog, entry, cards, top_first, approval, progress)
    }

    fn complete_move(
        mut self,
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
                    entry,
                    PendingInstruction::SearchPartition { request: self },
                ))
            }
            ZoneProgress::Complete(draft) => {
                let arrivals = events::commit_zone_change(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                finish(state, catalog, entry, self.owner, arrivals.len())
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::{
        Game,
        artifacts::{
            AbilityKind, CardDefinition, CardType, ManaCost, TriggerEvent, fixture_ability,
            fixture_card_provenance, fixture_catalog_v6,
        },
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig},
        wire::{Action, ChoiceInput, Command, Viewer},
    };
    use std::sync::Arc;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

    fn definition(id: &str, name: &str, creature: bool) -> CardDefinition {
        let mut abilities = vec![fixture_ability(
            format!("{id}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        if creature {
            abilities.push(fixture_ability(
                format!("{id}:entry"),
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                },
                vec![],
                vec![Operation::Library {
                    instruction: LibraryInstruction::SearchAndPartition {
                        partition: RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand,
                    },
                }],
            ));
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![if creature {
                CardType::Creature
            } else {
                CardType::Artifact
            }],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: creature.then_some(2),
            toughness: creature.then_some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities,
            source: fixture_card_provenance(),
        }
    }

    fn issue(
        game: &Game,
        actor: SeatId,
        action: impl Fn(&Action) -> bool,
        choices: Vec<ChoiceInput>,
    ) -> Command {
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|row| action(&row.action))
            .unwrap();
        Command {
            pilot: actor,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection { choices },
        }
    }

    fn reply(game: &Game, actor: SeatId, slot: &str, values: Vec<ChoiceValue>) -> Command {
        issue(
            game,
            actor,
            |action| *action == Action::Choose,
            vec![ChoiceInput {
                slot: slot.into(),
                values,
            }],
        )
    }

    #[test]
    fn optional_pairs_bind_decline_and_the_later_opponent_to_the_revealed_pair() {
        let source = definition("76130fd8-10be-4edb-aaed-ffd2131188a0", "Pair Search", true);
        let first = definition("1ecd9e4f-0ea1-4eb2-9eed-bd07b1d14593", "First Relic", false);
        let second = definition(
            "8f8e652a-bb60-4496-b8b0-3700d71f2699",
            "Second Relic",
            false,
        );
        let catalog = Arc::new(
            fixture_catalog_v6(vec![source.clone(), first.clone(), second.clone()]).unwrap(),
        );
        let card = |definition: &CardDefinition, zone| FixtureCard {
            definition: definition.id.clone(),
            owner: A,
            controller: A,
            zone,
            tapped: false,
            commander: false,
        };
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "optional-revealed-pair".into(),
                seed: 27,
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
                    card(&source, Zone::Hand),
                    card(&source, Zone::Library),
                    card(&first, Zone::Library),
                    card(&second, Zone::Library),
                ],
            },
        )
        .unwrap();
        let reference = |game: &Game, definition: &CardDefinition| {
            game.trusted_state()
                .cards()
                .find(|card| card.definition == definition.id && card.zone == Zone::Library)
                .unwrap()
                .reference()
        };
        let ignored = reference(&game, &source);
        let first = reference(&game, &first);
        let second = reference(&game, &second);
        let cast = issue(
            &game,
            A,
            |action| matches!(action, Action::Cast { .. }),
            vec![],
        );
        game.submit(&cast).unwrap();
        for _ in 0..2 {
            for seat in [A, B, C] {
                let pass = issue(&game, seat, |action| *action == Action::Pass, vec![]);
                game.submit(&pass).unwrap();
            }
        }
        let optional = |game: &Game, name: &str| {
            reply(
                game,
                A,
                "optional_effect",
                vec![ChoiceValue::Option { id: name.into() }],
            )
        };
        let mut declined = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let decline = optional(&declined, "decline");
        assert!(
            declined
                .submit(&decline)
                .unwrap()
                .events
                .iter()
                .all(|event| !matches!(
                    event.kind,
                    EventKind::LibraryShuffled { .. } | EventKind::SelectedLibraryRevealed { .. }
                ))
        );
        let accept = optional(&game, "apply");
        game.submit(&accept).unwrap();
        let pick = |object| ChoiceValue::Target {
            target: Target::Object { object },
        };
        let bad = reply(
            &game,
            A,
            replies::SELECTION_CARDS,
            vec![pick(ignored), pick(first)],
        );
        let held = game.snapshot();
        assert_eq!(
            game.submit(&bad).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(game.snapshot(), held);
        let pair = reply(
            &game,
            A,
            replies::SELECTION_CARDS,
            vec![pick(first), pick(second)],
        );
        game.submit(&pair).unwrap();
        let opponent = reply(
            &game,
            A,
            "search_partition_opponent",
            vec![ChoiceValue::Target {
                target: Target::Player { seat: C },
            }],
        );
        game.submit(&opponent).unwrap();
        assert_eq!(game.decision_owner(), Some(C));
        assert!(game.observe(Viewer::Seat(B)).unwrap().decision.is_none());
        let mut replay = Game::restore(catalog, game.snapshot()).unwrap();
        let choose = reply(&game, C, replies::SELECTION_CARDS, vec![pick(second)]);
        let actual = game.submit(&choose).unwrap();
        assert_eq!(actual.events, replay.submit(&choose).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(
            game.trusted_state().card(first.id).unwrap().zone,
            Zone::Graveyard
        );
        assert_eq!(
            game.trusted_state().card(second.id).unwrap().zone,
            Zone::Hand
        );
        assert_eq!(
            game.trusted_state().object(ignored).unwrap().zone,
            Zone::Library
        );
    }
}
