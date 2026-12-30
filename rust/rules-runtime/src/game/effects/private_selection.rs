//! Scope an ordinary authored private choice without mutating game state.

use super::{effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::private_selection::{
    ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement, LandSearch,
    LandSelector, LibraryRestDestination, LibrarySelection,
};
use crate::game::artifacts::{CardDefinition, CardType, Catalog, Operation};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum PrivateOperand {
    Library(LibrarySelection),
    Hand(HandSelection),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PrivateChoice {
    stack: StackId,
    path: InstructionPath,
    operand: PrivateOperand,
    domain: PrivateDomain,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Placement {
    Hand,
    Battlefield,
    BattlefieldTapped,
    GraveyardAsDiscard,
    Graveyard,
    LibraryTop,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ChosenMove {
    pub object: ObjectRef,
    pub placement: Placement,
    pub reveal: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum AcceptedPrivateChoice {
    OrderedTop(Vec<ObjectRef>),
    SelectTop {
        chosen: Option<ChosenMove>,
        put_bottom: Vec<ObjectRef>,
    },
    SelectTopAndRest {
        chosen: Vec<ChosenMove>,
        put_bottom: Vec<ObjectRef>,
        put_graveyard: Vec<ChosenMove>,
    },
    Search(Vec<ChosenMove>),
    Hand(Vec<ChosenMove>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ChoiceBounds {
    pub minimum: usize,
    pub maximum: usize,
    pub ordered: bool,
}

fn is_executable_library_selection(selection: LibrarySelection) -> bool {
    selection.validate().is_ok()
        && (selection.is_closed()
            || matches!(
                selection,
                LibrarySelection::TopToHandAndRest { .. }
                    | LibrarySelection::SearchLand {
                        search: LandSearch {
                            placement: LandPlacement::HandRevealed,
                            ..
                        },
                    }
            ))
}

fn is_executable_hand_selection(selection: HandSelection) -> bool {
    selection.validate().is_ok()
        && (selection.is_closed()
            || matches!(
                selection,
                HandSelection::DiscardAll | HandSelection::PutCardToLibraryTop { .. }
            ))
}

impl PrivateOperand {
    fn of(operation: &Operation) -> Option<Self> {
        match operation {
            Operation::Library {
                instruction: LibraryInstruction::Selection { selection },
            } if is_executable_library_selection(*selection) => Some(Self::Library(*selection)),
            Operation::Library {
                instruction: instruction @ LibraryInstruction::SearchTargetControllerBasic { .. },
            } => instruction.selection().map(Self::Library),
            Operation::SelectFromHand { instruction }
                if is_executable_hand_selection(*instruction) =>
            {
                Some(Self::Hand(*instruction))
            }
            _ => None,
        }
    }

    fn scope(self) -> PrivateZoneScope {
        match self {
            Self::Library(LibrarySelection::OrderTop { count }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(count),
            },
            Self::Library(LibrarySelection::TopToHand { look }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(look),
            },
            Self::Library(LibrarySelection::TopToHandAndRest { look, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(look),
                }
            }
            Self::Library(LibrarySelection::SearchLand { .. }) => PrivateZoneScope::Library,
            Self::Hand(_) => PrivateZoneScope::Hand,
        }
    }

    fn bounds(self, eligible: usize) -> ChoiceBounds {
        let (minimum, maximum, ordered) = match self {
            Self::Library(selection) => selection.selection_bounds(eligible),
            Self::Hand(selection) => selection.selection_bounds(eligible),
        };
        ChoiceBounds {
            minimum,
            maximum,
            ordered,
        }
    }
}

pub(super) fn matches_land_selector(
    definition: &CardDefinition,
    selector: Option<LandSelector>,
) -> bool {
    definition.has_type(CardType::Land)
        && match selector {
            None | Some(LandSelector::AnyLand) => true,
            Some(LandSelector::Basic) => definition.basic,
            Some(LandSelector::Forest) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "forest"),
            Some(LandSelector::Plains) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "plains"),
            Some(LandSelector::Island) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "island"),
            Some(LandSelector::Swamp) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "swamp"),
            Some(LandSelector::Mountain) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "mountain"),
        }
}

impl PrivateChoice {
    pub(crate) fn begin(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<Self, Error> {
        let operand = PrivateOperand::of(path::operation_at(catalog, entry, &path)?)
            .ok_or_else(|| invalid_state("private selection has no authored operand"))?;
        if !entry.targets_checked {
            return Err(invalid_state(
                "private selection has not passed resolution preflight",
            ));
        }
        let actor = private_actor(state, catalog, entry, &path)?
            .ok_or_else(|| invalid_state("private selection has no live authorized viewer"))?;
        let domain = state
            .inspect_private_domain(actor, actor, operand.scope())
            .map_err(|error| effect_error(entry, error))?;
        Ok(Self {
            stack: entry.id,
            path,
            operand,
            domain,
        })
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.domain.actor()
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let actual = PrivateOperand::of(path::operation_at(catalog, entry, &self.path)?);
        if !entry.targets_checked
            || actual != Some(self.operand)
            || entry.id != self.stack
            || Some(self.domain.actor()) != private_actor(state, catalog, entry, &self.path)?
            || self.domain.owner() != self.domain.actor()
            || self.domain.scope() != self.operand.scope()
        {
            return Err(invalid_state(
                "private selection changed its source, actor, or authored scope",
            ));
        }
        state
            .validate_private_selection(&self.domain, &[])
            .map_err(|error| effect_error(entry, error))
    }

    /// Scope matching is separate from the legality of picking a candidate.
    /// The full-search projection deliberately loses original library order.
    pub(crate) fn authorized_inspection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        if viewer != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "private inspection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        Ok(self.presentation_subjects())
    }

    fn presentation_subjects(&self) -> Vec<ObjectRef> {
        let mut subjects = self.domain.subjects().to_vec();
        if self.domain.scope() == PrivateZoneScope::Library {
            subjects.sort_unstable();
        }
        subjects
    }

    fn eligible(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        let selector = match self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                Some(search.selector)
            }
            PrivateOperand::Hand(HandSelection::PutLand | HandSelection::PutLandTapped) => None,
            _ => return Ok(self.presentation_subjects()),
        };
        let mut candidates = Vec::new();
        for reference in self.presentation_subjects() {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            let definition = catalog.card(&card.definition).ok_or_else(|| {
                invalid_state("private selection lacks its authorized immutable card facts")
            })?;
            if matches_land_selector(definition, selector) {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.eligible(state, catalog, entry)?;
        let bounds = self.operand.bounds(offered.len());
        let min = u16::try_from(bounds.minimum)
            .map_err(|_| invalid_state("private choice minimum exceeds the wire bound"))?;
        let max = u16::try_from(bounds.maximum)
            .map_err(|_| invalid_state("private choice maximum exceeds the wire bound"))?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min,
            max,
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(crate) fn read_selection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.eligible(state, catalog, entry)?;
        let bounds = self.operand.bounds(offered.len());
        let selected =
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?;
        state
            .validate_private_selection(&self.domain, &selected)
            .map_err(|error| effect_error(entry, error))?;
        Ok(selected)
    }

    fn plan(&self, selected: Vec<ObjectRef>) -> Result<AcceptedPrivateChoice, Error> {
        let chosen = |object, placement, reveal| ChosenMove {
            object,
            placement,
            reveal,
        };
        match self.operand {
            PrivateOperand::Library(LibrarySelection::OrderTop { .. }) => {
                Ok(AcceptedPrivateChoice::OrderedTop(selected))
            }
            PrivateOperand::Library(LibrarySelection::TopToHand { look }) => {
                let first = selected.first().copied();
                let put_bottom = if look == 3 {
                    selected.into_iter().skip(1).collect()
                } else {
                    self.domain
                        .subjects()
                        .iter()
                        .copied()
                        .filter(|object| Some(*object) != first)
                        .collect()
                };
                Ok(AcceptedPrivateChoice::SelectTop {
                    chosen: first.map(|object| chosen(object, Placement::Hand, false)),
                    put_bottom,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopToHandAndRest { take, rest, .. }) => {
                let planned = crate::game::artifacts::private_selection::plan_top_to_hand_and_rest(
                    self.domain.subjects(),
                    &selected,
                    take,
                    rest,
                )?;
                let chosen_moves = planned
                    .to_hand
                    .into_iter()
                    .map(|object| chosen(object, Placement::Hand, false))
                    .collect();
                let (put_bottom, put_graveyard) = match planned.rest_destination {
                    LibraryRestDestination::Bottom => (planned.rest, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        planned
                            .rest
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                let moves = selected
                    .into_iter()
                    .enumerate()
                    .map(|(index, object)| search_move(object, search.placement, index))
                    .collect();
                Ok(AcceptedPrivateChoice::Search(moves))
            }
            PrivateOperand::Hand(HandSelection::Discard { .. }) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::GraveyardAsDiscard, false))
                    .collect(),
            )),
            PrivateOperand::Hand(HandSelection::DiscardAll) => {
                let cards = crate::game::artifacts::private_selection::plan_discard_all(
                    self.domain.subjects(),
                    &selected,
                )?;
                Ok(AcceptedPrivateChoice::Hand(
                    cards
                        .into_iter()
                        .map(|object| chosen(object, Placement::GraveyardAsDiscard, false))
                        .collect(),
                ))
            }
            PrivateOperand::Hand(HandSelection::PutLandTapped) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::BattlefieldTapped, false))
                    .collect(),
            )),
            PrivateOperand::Hand(HandSelection::PutLand) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::Battlefield, false))
                    .collect(),
            )),
            PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { count }) => {
                let cards = crate::game::artifacts::private_selection::plan_put_to_library_top(
                    self.domain.subjects(),
                    &selected,
                    count,
                )?;
                // `selected[0]` is drawn first (top of library), and zone moves
                // push into `library` in order, so reverse before proposing.
                Ok(AcceptedPrivateChoice::Hand(
                    cards
                        .into_iter()
                        .rev()
                        .map(|object| chosen(object, Placement::LibraryTop, false))
                        .collect(),
                ))
            }
        }
    }
}

fn search_move(object: ObjectRef, placement: LandPlacement, ordinal: usize) -> ChosenMove {
    let (zone, enters_tapped, reveal) = placement.destination_for_ordinal(ordinal);
    let placement = match (zone, enters_tapped) {
        (Zone::Battlefield, true) => Placement::BattlefieldTapped,
        (Zone::Battlefield, false) => Placement::Battlefield,
        (Zone::Hand, false) => Placement::Hand,
        _ => unreachable!("LandPlacement::destination_for_ordinal only returns Hand or Battlefield"),
    };
    ChosenMove {
        object,
        placement,
        reveal,
    }
}

impl Placement {
    pub(crate) fn zone(self) -> Zone {
        match self {
            Self::Hand => Zone::Hand,
            Self::Battlefield | Self::BattlefieldTapped => Zone::Battlefield,
            Self::GraveyardAsDiscard | Self::Graveyard => Zone::Graveyard,
            Self::LibraryTop => Zone::Library,
        }
    }
}

pub(crate) struct AuthorizedPrivatePrompt {
    pub owner: SeatId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub observed: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PrivateMove {
    request: PrivateChoice,
    selected: Vec<ObjectRef>,
    approval: crate::game::scheduler::NativeDecisionReceipt,
    continuation: crate::game::events::ZoneContinuation,
}

impl PrivateChoice {
    pub(super) fn prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedPrivatePrompt, Error> {
        let observed = self.authorized_inspection(state, catalog, entry, viewer)?;
        Ok(AuthorizedPrivatePrompt {
            owner: self.domain.owner(),
            operand: self.operand,
            ordered: self
                .operand
                .bounds(self.eligible(state, catalog, entry)?.len())
                .ordered,
            observed,
        })
    }

    pub(super) fn expose_look(&self, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        if let PrivateZoneScope::LibraryTop { requested } = self.domain.scope() {
            state
                .begin_scry_knowledge(self.actor(), requested, self.domain.subjects())
                .map_err(|error| effect_error(entry, error))?;
        }
        Ok(())
    }

    pub(super) fn needs_choice(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        let options = self.eligible(state, catalog, entry)?;
        Ok(!options.is_empty() || self.domain.scope() == PrivateZoneScope::Library)
    }

    pub(super) fn commit_reply(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: crate::game::scheduler::NativeDecisionReceipt,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        let selected = self.read_selection(state, catalog, entry, selection)?;
        let plan = self.plan(selected.clone())?;
        if let AcceptedPrivateChoice::OrderedTop(order) = plan {
            let PrivateZoneScope::LibraryTop { requested } = self.domain.scope() else {
                return Err(invalid_state("ordered response has lost its looked prefix"));
            };
            state
                .finish_scry(self.actor(), requested, self.domain.subjects(), &order, &[])
                .map_err(|error| effect_error(entry, error))?;
            return Ok(super::completed(true));
        }
        let (proposals, options, revealed) =
            plan.zone_proposals(state, entry, self.domain.owner(), self.actor())?;
        events::publish_selected_library_reveal(
            state,
            self.domain.owner(),
            &revealed,
            super::cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
        let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        let approval = if matches!(progress, events::ZoneProgress::Awaiting(_)) {
            Some(grant.seal_effect_objects(state, entry, &self.path, &selected)?)
        } else {
            None
        };
        self.complete_move(state, catalog, entry, selected, plan, progress, approval)
    }

    fn complete_move(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: Vec<ObjectRef>,
        plan: AcceptedPrivateChoice,
        progress: crate::game::events::ZoneProgress,
        approval: Option<crate::game::scheduler::NativeDecisionReceipt>,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events::{self, ZoneProgress};
        let draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                return Ok(super::pending_effect(
                    entry,
                    super::PendingInstruction::PrivateMove {
                        request: PrivateMove {
                            request: self,
                            selected,
                            approval: approval.ok_or_else(|| {
                                invalid_state("held movement has no consumed private selection")
                            })?,
                            continuation,
                        },
                    },
                ));
            }
        };
        let owner = self.domain.owner();
        let parcel = match &plan {
            AcceptedPrivateChoice::SelectTop { chosen, put_bottom } => {
                let removals = chosen
                    .iter()
                    .map(|move_card| move_card.object)
                    .collect::<Vec<_>>();
                Some(
                    state
                        .prepare_library_parcel(&self.domain, &removals, &[], put_bottom)
                        .map_err(|error| effect_error(entry, error))?,
                )
            }
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                put_bottom,
                put_graveyard,
            } if put_graveyard.is_empty() => {
                let removals = chosen
                    .iter()
                    .map(|move_card| move_card.object)
                    .collect::<Vec<_>>();
                Some(
                    state
                        .prepare_library_parcel(&self.domain, &removals, &[], put_bottom)
                        .map_err(|error| effect_error(entry, error))?,
                )
            }
            _ => None,
        };
        let is_discard = matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::Discard { .. } | HandSelection::DiscardAll)
        );
        let demands = if is_discard {
            selected
                .iter()
                .map(|&object| (object, events::DepartureDemand::default()))
                .collect()
        } else {
            std::collections::BTreeMap::new()
        };
        let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
            .map_err(|error| effect_error(entry, error))?;
        if let Some(parcel) = parcel {
            let actual = arrivals
                .iter()
                .map(|arrival| arrival.object)
                .collect::<Vec<_>>();
            state
                .finish_library_parcel(parcel, &actual)
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { .. })
        ) {
            // `arrivals` is in push order; reverse so `placed[0]` matches
            // `scry_candidates` top-to-bottom order. `known_to`/`revealed_to`
            // remain empty so opponents learn nothing.
            let placed = arrivals
                .iter()
                .rev()
                .filter(|arrival| arrival.destination == Zone::Library)
                .map(|arrival| arrival.object)
                .collect::<Vec<_>>();
            if !placed.is_empty() {
                state
                    .begin_scry_knowledge(owner, placed.len(), &placed)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        if matches!(plan, AcceptedPrivateChoice::Search(_)) {
            super::library::finish_search(
                state,
                catalog,
                entry,
                self.actor(),
                owner,
                arrivals.len(),
            )?;
        }
        if is_discard {
            events::publish_effect_discard(
                state,
                catalog,
                self.actor(),
                owner,
                &arrivals,
                super::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        Ok(super::completed(true))
    }
}

impl AcceptedPrivateChoice {
    fn zone_proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        owner: SeatId,
        actor: SeatId,
    ) -> Result<
        (
            Vec<crate::game::events::ZoneProposal>,
            crate::game::events::ZoneOptions,
            Vec<ObjectRef>,
        ),
        Error,
    > {
        use crate::game::events::{ZoneOptions, ZoneProposal};
        let moves: Vec<&ChosenMove> = match self {
            Self::OrderedTop(_) => {
                return Err(invalid_state(
                    "ordered library response does not move zones",
                ));
            }
            Self::SelectTop { chosen, .. } => chosen.iter().collect(),
            Self::SelectTopAndRest {
                chosen,
                put_graveyard,
                ..
            } => chosen.iter().chain(put_graveyard.iter()).collect(),
            Self::Search(moves) | Self::Hand(moves) => moves.iter().collect(),
        };
        let mut options = ZoneOptions {
            cause: super::cause(entry),
            ..ZoneOptions::default()
        };
        let mut proposals = Vec::new();
        let mut revealed = Vec::new();
        for selection in moves {
            let destination = selection.placement.zone();
            let controller = (destination == Zone::Battlefield).then_some(owner);
            let mut proposal =
                ZoneProposal::for_object(state, selection.object, destination, controller)
                    .map_err(|error| effect_error(entry, error))?;
            if selection.placement == Placement::GraveyardAsDiscard {
                proposal = proposal
                    .with_discard_actor(actor)
                    .map_err(|error| effect_error(entry, error))?;
            }
            proposals.push(proposal);
            if selection.placement == Placement::BattlefieldTapped {
                options.enters_tapped.push(selection.object);
            }
            if selection.reveal {
                revealed.push(selection.object);
            }
        }
        Ok((proposals, options, revealed))
    }
}

impl PrivateMove {
    pub(super) fn path(&self) -> &InstructionPath {
        self.request.path()
    }

    pub(super) fn choice(&self) -> &crate::game::events::ZoneChoice {
        self.continuation.choice()
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        use crate::game::events;
        self.request.validate(state, catalog, entry)?;
        self.approval
            .validate_effect_objects(state, entry, self.request.path(), &self.selected)?;
        let offered = self.request.eligible(state, catalog, entry)?;
        let bounds = self.request.operand.bounds(offered.len());
        if !(bounds.minimum..=bounds.maximum).contains(&self.selected.len())
            || self
                .selected
                .iter()
                .any(|reference| !offered.contains(reference))
        {
            return Err(invalid_state(
                "held private movement has an invalid authorized selection",
            ));
        }
        state
            .validate_private_selection(&self.request.domain, &self.selected)
            .map_err(|error| effect_error(entry, error))?;
        let plan = self.request.plan(self.selected.clone())?;
        let (proposals, options, _) =
            plan.zone_proposals(state, entry, self.request.domain.owner(), self.request.actor())?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held private movement changed its checked proposals or entry mode",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: crate::game::events::ZoneSelection,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        let plan = self.request.plan(self.selected.clone())?;
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        self.request.complete_move(
            state,
            catalog,
            entry,
            self.selected,
            plan,
            progress,
            Some(self.approval),
        )
    }
}

fn private_actor(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    if let Operation::Library {
        instruction: LibraryInstruction::SearchTargetControllerBasic { slot },
    } = path::operation_at(catalog, entry, path)?
    {
        return super::batch::bound_player(
            state,
            catalog,
            entry,
            &crate::game::artifacts::RecipientRef::TargetController { slot: *slot },
        );
    }
    Ok(Some(entry.object.controller))
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapSeatChoice {
    pub seat: SeatId,
    pub selected: Vec<ObjectRef>,
}

/// Simultaneous / APNAP per-player selection state (CR 101.4).
///
/// Choices are gathered strictly in live APNAP order. When choices are hidden,
/// no seat's selection is mutated, published, or exposed to another viewer
/// until every participating seat has submitted; all resulting zone moves then
/// commit simultaneously in a single event batch.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapChoice {
    stack: StackId,
    path: InstructionPath,
    selection: ApnapSelection,
    order: Vec<SeatId>,
    cursor: usize,
    active: SeatId,
    chosen: Vec<ApnapSeatChoice>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapMove {
    request: ApnapChoice,
    continuation: crate::game::events::ZoneContinuation,
}

pub(crate) struct AuthorizedApnapPrompt {
    pub owner: SeatId,
    pub zone: ApnapZone,
    pub action: ApnapAction,
    pub hidden: bool,
    pub count: u16,
    pub observed: Vec<ObjectRef>,
}

pub(crate) enum ApnapStep {
    Complete(bool),
    AwaitingSeat(ApnapChoice),
    AwaitingMove(ApnapMove),
}

fn apnap_destination(action: ApnapAction) -> Zone {
    match action {
        ApnapAction::Discard | ApnapAction::Sacrifice => Zone::Graveyard,
        ApnapAction::Exile => Zone::Exile,
        ApnapAction::ReturnToHand => Zone::Hand,
    }
}

fn ordered_apnap_seats(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<Vec<SeatId>, Error> {
    let bound: BTreeSet<SeatId> = super::batch::Binding::new(state, catalog, entry)
        .bind_players(&selection.players, "APNAP selection requires player recipients")?
        .into_iter()
        .collect();
    Ok(crate::game::scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| bound.contains(seat))
        .collect())
}

fn apnap_eligible_for(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let zone = selection.zone.as_zone();
    let context = crate::game::layers::MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    let mut eligible = Vec::new();
    for &id in state.objects_in(seat, zone) {
        let card = state.card(id).ok_or_else(|| {
            invalid_state("APNAP selection zone index names an unknown object")
        })?;
        if card.zone != zone || (zone == Zone::Battlefield && card.phased_out) {
            continue;
        }
        if zone == Zone::Exile && card.face_down {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = crate::game::layers::current_characteristics(state, catalog, reference)?
        else {
            continue;
        };
        if crate::game::layers::matches(&facts, &selection.predicate, context) {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

fn apnap_bounds(selection: &ApnapSelection, eligible_len: usize) -> ChoiceBounds {
    let exact = eligible_len.min(usize::from(selection.count));
    ChoiceBounds {
        minimum: exact,
        maximum: exact,
        ordered: false,
    }
}

impl ApnapChoice {
    /// Start an APNAP per-player card selection (`Operation::ChooseCardsApnap`).
    /// Auto-skips seats with zero eligible candidates and commits immediately
    /// without suspending when no seat has a choice to make.
    pub(crate) fn begin(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error> {
        if !entry.targets_checked {
            return Err(invalid_state(
                "APNAP selection has not passed resolution preflight",
            ));
        }
        let Operation::ChooseCardsApnap { selection } = path::operation_at(catalog, entry, &path)?
        else {
            return Err(invalid_state("APNAP selection has no authored operand"));
        };
        selection.validate()?;
        let order = ordered_apnap_seats(state, catalog, entry, selection)?;
        if order.is_empty() {
            return Ok(ApnapStep::Complete(false));
        }
        let mut cursor = 0;
        let mut chosen = Vec::new();
        while let Some(&seat) = order.get(cursor) {
            if !apnap_eligible_for(state, catalog, entry, selection, seat)?.is_empty() {
                break;
            }
            chosen.push(ApnapSeatChoice {
                seat,
                selected: Vec::new(),
            });
            cursor += 1;
        }
        let Some(&active) = order.get(cursor) else {
            return Ok(ApnapStep::Complete(false));
        };
        Ok(ApnapStep::AwaitingSeat(Self {
            stack: entry.id,
            path,
            selection: selection.clone(),
            order,
            cursor,
            active,
            chosen,
        }))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.active
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    fn validate_common(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack {
            return Err(invalid_state(
                "APNAP selection no longer matches its active stack entry",
            ));
        }
        let Operation::ChooseCardsApnap { selection } =
            path::operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "APNAP selection no longer matches its authored operand",
            ));
        };
        if selection != &self.selection {
            return Err(invalid_state(
                "APNAP selection changed its authored operand",
            ));
        }
        self.selection.validate()?;
        if ordered_apnap_seats(state, catalog, entry, &self.selection)? != self.order {
            return Err(invalid_state(
                "APNAP selection seat order differs from live APNAP order",
            ));
        }
        if self.cursor > self.order.len() || self.chosen.len() > self.order.len() {
            return Err(invalid_state(
                "APNAP selection cursor exceeds its seat list",
            ));
        }
        for (index, record) in self.chosen.iter().enumerate() {
            let expected_seat = self.order[index];
            if record.seat != expected_seat {
                return Err(invalid_state(
                    "APNAP selection recorded a choice out of APNAP order",
                ));
            }
            let eligible =
                apnap_eligible_for(state, catalog, entry, &self.selection, record.seat)?;
            let bounds = apnap_bounds(&self.selection, eligible.len());
            if !(bounds.minimum..=bounds.maximum).contains(&record.selected.len()) {
                return Err(invalid_state(
                    "APNAP selection recorded an out-of-bounds choice count",
                ));
            }
            let mut seen = BTreeSet::new();
            for &object in &record.selected {
                if !eligible.contains(&object) || !seen.insert(object) {
                    return Err(invalid_state(
                        "APNAP selection recorded a duplicate or ineligible card",
                    ));
                }
            }
        }
        Ok(())
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_common(state, catalog, entry)?;
        let expected_active = self.order.get(self.cursor).copied().ok_or_else(|| {
            invalid_state("APNAP selection cursor is past the ordered seat list")
        })?;
        if self.active != expected_active || self.chosen.len() != self.cursor {
            return Err(invalid_state(
                "APNAP selection active seat does not match its pending cursor",
            ));
        }
        Ok(())
    }

    /// Viewer-scoped inspection for the single active seat. Prior seats'
    /// selections are never included here, preserving CR 101.4 secrecy.
    pub(crate) fn prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedApnapPrompt, Error> {
        if viewer != self.active {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "APNAP selection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        let observed = apnap_eligible_for(state, catalog, entry, &self.selection, viewer)?;
        Ok(AuthorizedApnapPrompt {
            owner: viewer,
            zone: self.selection.zone,
            action: self.selection.action,
            hidden: self.selection.hidden,
            count: self.selection.count,
            observed,
        })
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let offered = apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
        let bounds = apnap_bounds(&self.selection, offered.len());
        let min = u16::try_from(bounds.minimum)
            .map_err(|_| invalid_state("APNAP choice minimum exceeds the wire bound"))?;
        let max = u16::try_from(bounds.maximum)
            .map_err(|_| invalid_state("APNAP choice maximum exceeds the wire bound"))?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min,
            max,
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    /// Accept the active seat's choice without emitting or leaking it. When the
    /// final eligible seat responds, all choices commit simultaneously.
    pub(crate) fn commit_reply(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: crate::game::scheduler::NativeDecisionReceipt,
    ) -> Result<ApnapStep, Error> {
        if grant.actor() != self.active {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "APNAP selection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        let offered = apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
        let bounds = apnap_bounds(&self.selection, offered.len());
        let selected =
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?;
        self.chosen.push(ApnapSeatChoice {
            seat: self.active,
            selected,
        });
        self.cursor += 1;
        while let Some(&next_seat) = self.order.get(self.cursor) {
            if !apnap_eligible_for(state, catalog, entry, &self.selection, next_seat)?.is_empty() {
                self.active = next_seat;
                return Ok(ApnapStep::AwaitingSeat(self));
            }
            self.chosen.push(ApnapSeatChoice {
                seat: next_seat,
                selected: Vec::new(),
            });
            self.cursor += 1;
        }
        self.finish_commit(state, catalog, entry, None)
    }

    fn build_commit_batch(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<crate::game::events::ZoneProposal>,
            Vec<SeatId>,
            crate::game::events::ZoneOptions,
            std::collections::BTreeMap<ObjectRef, crate::game::events::DepartureDemand>,
        ),
        Error,
    > {
        use crate::game::events::{DepartureDemand, ZoneOptions, ZoneProposal};
        let destination = apnap_destination(self.selection.action);
        let actor = entry.object.controller;
        let retain_demands = matches!(
            self.selection.action,
            ApnapAction::Discard | ApnapAction::Sacrifice | ApnapAction::Exile
        );
        let mut proposals = Vec::new();
        let mut owners = Vec::new();
        let mut demands = std::collections::BTreeMap::new();
        for record in &self.chosen {
            for &object in &record.selected {
                let mut proposal = ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))?;
                if self.selection.action == ApnapAction::Discard {
                    proposal = proposal
                        .with_discard_actor(actor)
                        .map_err(|error| effect_error(entry, error))?;
                }
                proposals.push(proposal);
                owners.push(record.seat);
                if retain_demands {
                    demands.insert(object, DepartureDemand::default());
                }
            }
        }
        let options = ZoneOptions {
            cause: super::cause(entry),
            ..ZoneOptions::default()
        };
        Ok((proposals, owners, options, demands))
    }

    fn finish_commit(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<crate::game::events::ZoneProgress>,
    ) -> Result<ApnapStep, Error> {
        use crate::game::events::{self, ZoneProgress};
        let (proposals, proposal_owners, options, demands) = self.build_commit_batch(state, entry)?;
        if proposals.is_empty() {
            return Ok(ApnapStep::Complete(false));
        }
        let progress = match resumed {
            Some(progress) => progress,
            None => events::prepare_zone_with_options(state, catalog, proposals, options)
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                return Ok(ApnapStep::AwaitingMove(ApnapMove {
                    request: self,
                    continuation,
                }));
            }
        };
        let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
            .map_err(|error| effect_error(entry, error))?;
        if self.selection.action == ApnapAction::Discard {
            if arrivals.len() != proposal_owners.len() {
                return Err(invalid_state(
                    "APNAP discard commit returned a mismatched arrival count",
                ));
            }
            let actor = entry.object.controller;
            for &seat in &self.order {
                let seat_arrivals: Vec<_> = arrivals
                    .iter()
                    .zip(&proposal_owners)
                    .filter(|(_, owner)| **owner == seat)
                    .map(|(arrival, _)| arrival.clone())
                    .collect();
                if !seat_arrivals.is_empty() {
                    events::publish_effect_discard(
                        state,
                        catalog,
                        actor,
                        seat,
                        &seat_arrivals,
                        super::cause(entry),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        Ok(ApnapStep::Complete(true))
    }
}

impl ApnapMove {
    pub(crate) fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        self.request.path()
    }

    pub(crate) fn choice(&self) -> &crate::game::events::ZoneChoice {
        self.continuation.choice()
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.request.validate_common(state, catalog, entry)?;
        if self.request.cursor != self.request.order.len()
            || self.request.chosen.len() != self.request.order.len()
        {
            return Err(invalid_state(
                "held APNAP movement has not collected every seat choice",
            ));
        }
        let (proposals, _, options, _) = self.request.build_commit_batch(state, entry)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held APNAP movement changed its checked proposals or options",
            ));
        }
        crate::game::events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: crate::game::events::ZoneSelection,
    ) -> Result<ApnapStep, Error> {
        let progress =
            crate::game::events::resume_zone_change(state, catalog, self.continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
        self.request
            .finish_commit(state, catalog, entry, Some(progress))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    #[test]
    fn short_mandatory_hand_choice_counts_exact_available_cards() {
        let discard = PrivateOperand::Hand(HandSelection::Discard { count: 2 });
        assert_eq!(
            discard.bounds(1),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false
            }
        );
        assert_eq!(
            discard.bounds(0),
            ChoiceBounds {
                minimum: 0,
                maximum: 0,
                ordered: false
            }
        );
    }

    #[test]
    fn split_search_preserves_authored_first_role_and_reveals_only_chosen_rows() {
        let object = ObjectRef {
            id: ObjectId(11),
            incarnation: 3,
        };
        let first = search_move(object, LandPlacement::FirstTappedSecondToHand, 0);
        let second = search_move(object, LandPlacement::FirstTappedSecondToHand, 1);
        assert_eq!(
            first,
            ChosenMove {
                object,
                placement: Placement::BattlefieldTapped,
                reveal: true
            }
        );
        assert_eq!(
            second,
            ChosenMove {
                object,
                placement: Placement::Hand,
                reveal: true
            }
        );
        assert!(!search_move(object, LandPlacement::Battlefield, 0).reveal);
    }

    #[test]
    fn discard_plan_attaches_actor_and_leaves_non_discard_untagged() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let card_id = "20000000-0000-0000-0000-000000000001";
        let def = CardDefinition {
            snow: false,
            world: false,
            id: card_id.into(),
            name: "Hand Card".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        };
        let catalog = fixture_catalog_with_tokens(vec![def], vec![]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-discard-actor".into(),
                seed: 1,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let card = state
            .card(state.objects_in(owner, Zone::Hand)[0])
            .unwrap()
            .reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: opponent,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };

        let discard = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::GraveyardAsDiscard,
            reveal: false,
        }]);
        let (self_proposals, _, _) = discard.zone_proposals(&state, &entry, owner, owner).unwrap();
        assert_eq!(self_proposals[0].discard_actor, Some(owner));
        assert!(!self_proposals[0].is_opponent_discard());

        let (opp_proposals, _, _) = discard
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(opp_proposals[0].discard_actor, Some(opponent));
        assert!(opp_proposals[0].is_opponent_discard());

        let put_land = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::Battlefield,
            reveal: false,
        }]);
        let (land_proposals, _, _) = put_land
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(land_proposals[0].discard_actor, None);

        let top_rest_graveyard = AcceptedPrivateChoice::SelectTopAndRest {
            chosen: Vec::new(),
            put_bottom: Vec::new(),
            put_graveyard: vec![ChosenMove {
                object: card,
                placement: Placement::Graveyard,
                reveal: false,
            }],
        };
        let (rest_proposals, _, rest_revealed) = top_rest_graveyard
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(rest_proposals[0].discard_actor, None);
        assert!(rest_revealed.is_empty());

        let to_top = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::LibraryTop,
            reveal: false,
        }]);
        let (top_proposals, _, top_revealed) = to_top
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(top_proposals[0].destination, Zone::Library);
        assert_eq!(top_proposals[0].discard_actor, None);
        assert!(top_revealed.is_empty());

        let hand_revealed = search_move(card, LandPlacement::HandRevealed, 0);
        assert_eq!(
            hand_revealed,
            ChosenMove {
                object: card,
                placement: Placement::Hand,
                reveal: true,
            }
        );

        let apnap_discard = ApnapChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            selection: ApnapSelection {
                players: crate::game::artifacts::RecipientRef::AllPlayers,
                zone: ApnapZone::Hand,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..crate::game::artifacts::ObjectPredicate::default()
                },
                count: 1,
                hidden: true,
                action: ApnapAction::Discard,
            },
            order: vec![owner, opponent],
            cursor: 2,
            active: opponent,
            chosen: vec![
                ApnapSeatChoice {
                    seat: owner,
                    selected: vec![card],
                },
                ApnapSeatChoice {
                    seat: opponent,
                    selected: Vec::new(),
                },
            ],
        };
        let (apnap_proposals, apnap_owners, _, apnap_demands) =
            apnap_discard.build_commit_batch(&state, &entry).unwrap();
        assert_eq!(apnap_owners, vec![owner]);
        assert_eq!(apnap_proposals[0].discard_actor, Some(opponent));
        assert!(apnap_proposals[0].is_opponent_discard());
        assert!(apnap_demands.contains_key(&card));
    }
}
