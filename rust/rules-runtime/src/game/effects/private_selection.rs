//! Scope an ordinary authored private choice without mutating game state.

use super::{effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::private_selection::{
    HandSelection, LandPlacement, LandSelector, LibrarySelection,
};
use crate::game::artifacts::{CardDefinition, CardType, Catalog, Operation};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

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
    Search(Vec<ChosenMove>),
    Hand(Vec<ChosenMove>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ChoiceBounds {
    pub minimum: usize,
    pub maximum: usize,
    pub ordered: bool,
}

impl PrivateOperand {
    fn of(operation: &Operation) -> Option<Self> {
        match operation {
            Operation::Library {
                instruction: LibraryInstruction::Selection { selection },
            } if selection.is_closed() => Some(Self::Library(*selection)),
            Operation::Library {
                instruction: instruction @ LibraryInstruction::SearchTargetControllerBasic { .. },
            } => instruction.selection().map(Self::Library),
            Operation::SelectFromHand { instruction } if instruction.is_closed() => {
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
            Self::Library(LibrarySelection::SearchLand { .. }) => PrivateZoneScope::Library,
            Self::Hand(_) => PrivateZoneScope::Hand,
        }
    }

    fn bounds(self, eligible: usize) -> ChoiceBounds {
        match self {
            Self::Library(LibrarySelection::OrderTop { .. }) => ChoiceBounds {
                minimum: eligible,
                maximum: eligible,
                ordered: true,
            },
            Self::Library(LibrarySelection::TopToHand { look: 3 }) => ChoiceBounds {
                minimum: eligible,
                maximum: eligible,
                ordered: true,
            },
            Self::Library(LibrarySelection::TopToHand { .. }) => ChoiceBounds {
                minimum: eligible.min(1),
                maximum: eligible.min(1),
                ordered: false,
            },
            Self::Library(LibrarySelection::SearchLand { search }) => ChoiceBounds {
                minimum: 0,
                maximum: eligible.min(search.maximum()),
                ordered: search.maximum() > 1,
            },
            Self::Hand(HandSelection::PutLand | HandSelection::PutLandTapped) => ChoiceBounds {
                minimum: 0,
                maximum: eligible.min(1),
                ordered: false,
            },
            Self::Hand(HandSelection::Discard { count }) => {
                let exact = eligible.min(usize::from(count));
                ChoiceBounds {
                    minimum: exact,
                    maximum: exact,
                    ordered: false,
                }
            }
        }
    }
}

pub(super) fn matches_land_selector(
    definition: &CardDefinition,
    selector: Option<LandSelector>,
) -> bool {
    definition.has_type(CardType::Land)
        && match selector {
            None => true,
            Some(LandSelector::Basic) => definition.basic,
            Some(LandSelector::Forest) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "forest"),
            Some(LandSelector::Plains) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "plains"),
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

    fn plan(&self, selected: Vec<ObjectRef>) -> AcceptedPrivateChoice {
        let chosen = |object, placement, reveal| ChosenMove {
            object,
            placement,
            reveal,
        };
        match self.operand {
            PrivateOperand::Library(LibrarySelection::OrderTop { .. }) => {
                AcceptedPrivateChoice::OrderedTop(selected)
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
                AcceptedPrivateChoice::SelectTop {
                    chosen: first.map(|object| chosen(object, Placement::Hand, false)),
                    put_bottom,
                }
            }
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                let moves = selected
                    .into_iter()
                    .enumerate()
                    .map(|(index, object)| search_move(object, search.placement, index))
                    .collect();
                AcceptedPrivateChoice::Search(moves)
            }
            PrivateOperand::Hand(HandSelection::Discard { .. }) => AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::GraveyardAsDiscard, false))
                    .collect(),
            ),
            PrivateOperand::Hand(HandSelection::PutLandTapped) => AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::BattlefieldTapped, false))
                    .collect(),
            ),
            PrivateOperand::Hand(HandSelection::PutLand) => AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::Battlefield, false))
                    .collect(),
            ),
        }
    }
}

fn search_move(object: ObjectRef, placement: LandPlacement, ordinal: usize) -> ChosenMove {
    let (placement, reveal) = match (placement, ordinal) {
        (LandPlacement::Battlefield, _) => (Placement::Battlefield, false),
        (LandPlacement::BattlefieldTapped, _) => (Placement::BattlefieldTapped, false),
        (LandPlacement::FirstTappedSecondToHand, 0) => (Placement::BattlefieldTapped, true),
        (LandPlacement::FirstTappedSecondToHand, _) => (Placement::Hand, true),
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
            Self::GraveyardAsDiscard => Zone::Graveyard,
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
        let plan = self.plan(selected.clone());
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
            plan.zone_proposals(state, entry, self.domain.owner())?;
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
        let parcel = if let AcceptedPrivateChoice::SelectTop { chosen, put_bottom } = &plan {
            let removals = chosen
                .iter()
                .map(|move_card| move_card.object)
                .collect::<Vec<_>>();
            Some(
                state
                    .prepare_library_parcel(&self.domain, &removals, &[], put_bottom)
                    .map_err(|error| effect_error(entry, error))?,
            )
        } else {
            None
        };
        let demands = if matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::Discard { .. })
        ) {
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
        if matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::Discard { .. })
        ) {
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
    ) -> Result<
        (
            Vec<crate::game::events::ZoneProposal>,
            crate::game::events::ZoneOptions,
            Vec<ObjectRef>,
        ),
        Error,
    > {
        use crate::game::events::{ZoneOptions, ZoneProposal};
        let moves = match self {
            Self::OrderedTop(_) => {
                return Err(invalid_state(
                    "ordered library response does not move zones",
                ));
            }
            Self::SelectTop { chosen, .. } => chosen.as_slice(),
            Self::Search(moves) | Self::Hand(moves) => moves.as_slice(),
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
            proposals.push(
                ZoneProposal::for_object(state, selection.object, destination, controller)
                    .map_err(|error| effect_error(entry, error))?,
            );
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
        let plan = self.request.plan(self.selected.clone());
        let (proposals, options, _) =
            plan.zone_proposals(state, entry, self.request.domain.owner())?;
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
        let plan = self.request.plan(self.selected.clone());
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
}
