//! Scope an ordinary authored private choice without mutating game state.

use super::{effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::private_selection::{
    ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement, LandSearch,
    LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination,
    LibrarySelection,
};
use crate::game::artifacts::{CardDefinition, CardType, Catalog, Operation};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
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
    LibraryThird,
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

fn is_executable_library_selection(selection: &LibrarySelection) -> bool {
    selection.validate().is_ok()
        && (selection.is_closed()
            || matches!(
                selection,
                LibrarySelection::TopToHandAndRest { .. }
                    | LibrarySelection::TopFilteredToHandAndRest { .. }
                    | LibrarySelection::SearchLibrary { .. }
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
            } if is_executable_library_selection(selection) => {
                Some(Self::Library(selection.clone()))
            }
            Operation::Library {
                instruction: instruction @ LibraryInstruction::SearchTargetControllerBasic { .. },
            } => instruction.clone().selection().map(Self::Library),
            Operation::SelectFromHand { instruction }
                if is_executable_hand_selection(instruction.clone()) =>
            {
                Some(Self::Hand(instruction.clone()))
            }
            _ => None,
        }
    }

    fn scope(&self) -> PrivateZoneScope {
        match self {
            Self::Library(LibrarySelection::OrderTop { count }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*count),
            },
            Self::Library(LibrarySelection::TopToHand { look }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*look),
            },
            Self::Library(LibrarySelection::TopToHandAndRest { look, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look),
                }
            }
            Self::Library(LibrarySelection::TopFilteredToHandAndRest { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(
                LibrarySelection::SearchLand { .. } | LibrarySelection::SearchLibrary { .. },
            ) => PrivateZoneScope::Library,
            Self::Hand(_) => PrivateZoneScope::Hand,
        }
    }

    fn bounds(&self, eligible: usize) -> ChoiceBounds {
        let (minimum, maximum, ordered) = match self {
            // CR 701.19b: only a restricted search may fail to find.
            Self::Library(LibrarySelection::SearchLibrary {
                filter, max_count, ..
            }) => {
                let maximum = eligible.min(usize::from(*max_count));
                let minimum = if filter.is_empty() { maximum } else { 0 };
                (minimum, maximum, false)
            }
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

fn filter_uses_announced_x(filter: &LibraryCardFilter) -> bool {
    filter.mana_value_at_most_announced_x || filter.any_of.iter().any(filter_uses_announced_x)
}

fn matches_supertype(definition: &CardDefinition, supertype: &str) -> bool {
    if supertype.eq_ignore_ascii_case("legendary") {
        definition.legendary
    } else if supertype.eq_ignore_ascii_case("basic") {
        definition.basic
    } else if supertype.eq_ignore_ascii_case("snow") {
        definition.snow
    } else if supertype.eq_ignore_ascii_case("world") {
        definition.world
    } else {
        false
    }
}

pub(super) fn matches_library_card_filter(
    definition: &CardDefinition,
    filter: &LibraryCardFilter,
    announced_x: Option<u32>,
) -> bool {
    if !filter
        .types_all
        .iter()
        .all(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if !filter.types_any.is_empty()
        && !filter
            .types_any
            .iter()
            .any(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if !filter.subtypes_all.iter().all(|wanted| {
        definition
            .subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(wanted))
    }) {
        return false;
    }
    if !filter.subtypes_any.is_empty()
        && !filter.subtypes_any.iter().any(|wanted| {
            definition
                .subtypes
                .iter()
                .any(|actual| actual.eq_ignore_ascii_case(wanted))
        })
    {
        return false;
    }
    if !filter
        .supertypes_all
        .iter()
        .all(|supertype| matches_supertype(definition, supertype))
    {
        return false;
    }
    if filter
        .excluded_types
        .iter()
        .any(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if filter
        .excluded_supertypes
        .iter()
        .any(|supertype| matches_supertype(definition, supertype))
    {
        return false;
    }
    if !filter.colors_any.is_empty()
        && !filter
            .colors_any
            .iter()
            .any(|color| definition.colors.contains(color))
    {
        return false;
    }
    if let Some(want_colorless) = filter.colorless
        && definition.colors.is_empty() != want_colorless
    {
        return false;
    }
    if !filter.names.is_empty()
        && !filter
            .names
            .iter()
            .any(|name| definition.name.eq_ignore_ascii_case(name))
    {
        return false;
    }
    let mana_value = definition.mana_cost.map_or(0, |cost| {
        u32::from(cost.generic) + cost.colored.iter().copied().map(u32::from).sum::<u32>()
    });
    if let Some(mv_filter) = filter.mana_value
        && !mv_filter.matches(mana_value)
    {
        return false;
    }
    if filter.mana_value_at_most_announced_x && !announced_x.is_some_and(|x| mana_value <= x) {
        return false;
    }
    if !filter.any_of.is_empty()
        && !filter
            .any_of
            .iter()
            .any(|branch| matches_library_card_filter(definition, branch, announced_x))
    {
        return false;
    }
    true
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
            || actual.as_ref() != Some(&self.operand)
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
        if let PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
            predicate,
            ..
        }) = &self.operand
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if crate::game::layers::matches(&facts, predicate, context) {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        let (land_selector, card_filter) = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                (Some(search.selector), None)
            }
            PrivateOperand::Library(LibrarySelection::SearchLibrary { filter, .. }) => {
                (None, Some(filter))
            }
            PrivateOperand::Hand(HandSelection::PutLand | HandSelection::PutLandTapped) => {
                (None, None)
            }
            _ => return Ok(self.presentation_subjects()),
        };
        let announced_x = match card_filter {
            Some(filter) if filter_uses_announced_x(filter) => Some(
                super::bindings::paid_spell_declaration(catalog, entry)?
                    .1
                    .announced_x
                    .ok_or_else(|| {
                        invalid_state("library search X filter is missing its announced value")
                    })?,
            ),
            _ => None,
        };
        let mut candidates = Vec::new();
        for reference in self.presentation_subjects() {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            let definition = catalog.card(&card.definition).ok_or_else(|| {
                invalid_state("private selection lacks its authorized immutable card facts")
            })?;
            let matches = match card_filter {
                Some(filter) => matches_library_card_filter(definition, filter, announced_x),
                None => matches_land_selector(definition, land_selector),
            };
            if matches {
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
        match &self.operand {
            PrivateOperand::Library(LibrarySelection::OrderTop { .. }) => {
                Ok(AcceptedPrivateChoice::OrderedTop(selected))
            }
            PrivateOperand::Library(LibrarySelection::TopToHand { look }) => {
                let first = selected.first().copied();
                let put_bottom = if *look == 3 {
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
                    *take,
                    *rest,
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
            PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
                rest,
                selected_reveal,
                public_reveal,
                ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected filtered library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let chosen_moves = selected
                    .iter()
                    .copied()
                    .map(|object| {
                        chosen(object, Placement::Hand, *selected_reveal && !*public_reveal)
                    })
                    .collect();
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match *rest {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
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
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                destination,
                reveal,
                ..
            }) => {
                let placement = search_destination_placement(*destination);
                let moves = selected
                    .into_iter()
                    .map(|object| chosen(object, placement, *reveal))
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
                    *count,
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

fn shuffle_objects(
    state: &mut State,
    entry: &StackEntry,
    stream: &str,
    objects: &mut [ObjectRef],
) -> Result<(), Error> {
    if objects.len() <= 1 {
        return Ok(());
    }
    for i in (1..objects.len()).rev() {
        let upper = u64::try_from(i + 1)
            .map_err(|_| invalid_state("library remainder shuffle range exceeds u64"))?;
        let j = state
            .random_below(Some(stream), upper)
            .map_err(|error| effect_error(entry, error))?;
        let j = usize::try_from(j)
            .map_err(|_| invalid_state("library remainder shuffle index exceeds usize"))?;
        objects.swap(i, j);
    }
    Ok(())
}

fn search_destination_placement(destination: LibrarySearchDestination) -> Placement {
    match destination {
        LibrarySearchDestination::Hand => Placement::Hand,
        LibrarySearchDestination::Battlefield => Placement::Battlefield,
        LibrarySearchDestination::BattlefieldTapped => Placement::BattlefieldTapped,
        LibrarySearchDestination::Graveyard => Placement::Graveyard,
        LibrarySearchDestination::LibraryTop => Placement::LibraryTop,
        LibrarySearchDestination::LibraryThird => Placement::LibraryThird,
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
            Self::LibraryTop | Self::LibraryThird => Zone::Library,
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
            operand: self.operand.clone(),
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
        if matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
                public_reveal: true,
                ..
            })
        ) {
            crate::game::events::publish_selected_library_reveal(
                state,
                self.domain.owner(),
                self.domain.subjects(),
                super::cause(entry),
            )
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
        let shuffle_before_placement = matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::SearchLibrary { destination, .. })
                if destination.shuffles_before_placement()
        );
        if shuffle_before_placement {
            if catalog.schema_version() >= 5 {
                events::shuffle_library_for_effect(state, self.domain.owner(), super::cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
            } else {
                state
                    .shuffle_library(self.domain.owner())
                    .map_err(|error| effect_error(entry, error))?;
            }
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
        let random_remainder = matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
                random_remainder: true,
                ..
            })
        );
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
                let mut bottom = put_bottom.clone();
                if random_remainder && bottom.len() > 1 {
                    let stream = format!("library-bottom-order:{}", owner.0);
                    shuffle_objects(state, entry, &stream, &mut bottom)?;
                }
                Some(
                    state
                        .prepare_library_parcel(&self.domain, &removals, &[], &bottom)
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
            let shuffle_before_placement = matches!(
                &self.operand,
                PrivateOperand::Library(LibrarySelection::SearchLibrary { destination, .. })
                    if destination.shuffles_before_placement()
            );
            if shuffle_before_placement {
                events::publish_library_result(
                    state,
                    catalog,
                    events::CommittedLibraryAction {
                        actor: self.actor(),
                        library_owner: owner,
                        kind: events::LibraryActionKind::Search {
                            searched: true,
                            moved: u32::try_from(arrivals.len()).map_err(|_| {
                                invalid_state("search result exceeds its checked bound")
                            })?,
                            shuffled: true,
                        },
                        cause: super::cause(entry),
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            } else {
                super::library::finish_search(
                    state,
                    catalog,
                    entry,
                    self.actor(),
                    owner,
                    arrivals.len(),
                )?;
            }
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
            if selection.placement == Placement::LibraryThird {
                options
                    .library_positions
                    .push(crate::game::events::LibraryPlacement {
                        object: selection.object,
                        position: crate::game::state::LibraryPosition::FromTop(3),
                    });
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
    let maximum = eligible_len.min(usize::from(selection.count));
    let minimum = match selection.minimum {
        Some(min) => eligible_len.min(usize::from(min)),
        None => maximum,
    };
    ChoiceBounds {
        minimum,
        maximum,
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
    use crate::game::artifacts::ManaCost;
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
                saga_final_chapter: None,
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
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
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
                minimum: None,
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

    #[test]
    fn search_library_bounds_follow_fail_to_find_and_destination_mapping() {
        let unrestricted = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
        };
        assert!(is_executable_library_selection(&unrestricted));
        let op = PrivateOperand::Library(unrestricted);
        assert_eq!(op.scope(), PrivateZoneScope::Library);
        assert_eq!(
            op.bounds(3),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
        assert_eq!(
            op.bounds(0),
            ChoiceBounds {
                minimum: 0,
                maximum: 0,
                ordered: false,
            }
        );

        let restricted = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Creature],
                ..LibraryCardFilter::default()
            },
            max_count: 2,
            destination: LibrarySearchDestination::BattlefieldTapped,
            reveal: true,
        };
        assert!(is_executable_library_selection(&restricted));
        assert_eq!(
            PrivateOperand::Library(restricted).bounds(5),
            ChoiceBounds {
                minimum: 0,
                maximum: 2,
                ordered: false,
            }
        );

        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Hand),
            Placement::Hand
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Battlefield),
            Placement::Battlefield
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::BattlefieldTapped),
            Placement::BattlefieldTapped
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Graveyard),
            Placement::Graveyard
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::LibraryTop),
            Placement::LibraryTop
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::LibraryThird),
            Placement::LibraryThird
        );
        assert!(LibrarySearchDestination::LibraryTop.shuffles_before_placement());
        assert!(LibrarySearchDestination::LibraryThird.shuffles_before_placement());
        assert!(!LibrarySearchDestination::Hand.shuffles_before_placement());
    }

    #[test]
    fn library_card_filter_evaluates_all_fields_and_announced_x() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;
        use crate::game::artifacts::{CardProvenance, ManaColor, ManaCost};

        let pin = "1".repeat(64);
        let creature = CardDefinition {
            snow: true,
            world: false,
            id: "20000000-0000-0000-0000-000000000010".into(),
            name: "Snow Elf".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            token: false,
            subtypes: vec!["Elf".into(), "Scout".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let filter = LibraryCardFilter {
            types_all: vec![CardType::Creature],
            types_any: vec![CardType::Artifact, CardType::Creature],
            subtypes_all: vec!["elf".into()],
            subtypes_any: vec!["wizard".into(), "scout".into()],
            supertypes_all: vec!["legendary".into(), "snow".into()],
            colors_any: vec![ManaColor::Green],
            colorless: Some(false),
            names: vec!["snow elf".into()],
            mana_value: Some(ManaValueFilter::AtMost(3)),
            mana_value_at_most_announced_x: true,
            any_of: vec![LibraryCardFilter {
                subtypes_all: vec!["scout".into()],
                ..LibraryCardFilter::default()
            }],
            ..LibraryCardFilter::default()
        };
        assert!(matches_library_card_filter(&creature, &filter, Some(3)));
        assert!(!matches_library_card_filter(&creature, &filter, Some(2)));
        assert!(!matches_library_card_filter(&creature, &filter, None));
        let excluded_type = LibraryCardFilter {
            excluded_types: vec![CardType::Creature],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(&creature, &excluded_type, None));
        let excluded_supertype = LibraryCardFilter {
            excluded_supertypes: vec!["legendary".into()],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(
            &creature,
            &excluded_supertype,
            None
        ));
    }

    #[test]
    fn apnap_bounds_honors_optional_minimum() {
        let base = ApnapSelection {
            players: crate::game::artifacts::RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..crate::game::artifacts::ObjectPredicate::default()
            },
            count: 3,
            minimum: None,
            hidden: false,
            action: ApnapAction::ReturnToHand,
        };
        assert_eq!(
            apnap_bounds(&base, 2),
            ChoiceBounds {
                minimum: 2,
                maximum: 2,
                ordered: false,
            }
        );
        let optional = ApnapSelection {
            minimum: Some(0),
            ..base.clone()
        };
        assert_eq!(
            apnap_bounds(&optional, 5),
            ChoiceBounds {
                minimum: 0,
                maximum: 3,
                ordered: false,
            }
        );
        let partial = ApnapSelection {
            minimum: Some(2),
            ..base
        };
        assert_eq!(
            apnap_bounds(&partial, 1),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
    }

    #[test]
    fn top_filtered_to_hand_and_rest_filters_plans_shuffles_and_sends_rest_to_graveyard() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, ActivationSpec, CardProvenance, ManaColor,
            ObjectPredicate, fixture_catalog_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let land_id = "20000000-0000-0000-0000-000000000021";
        let creature_id = "20000000-0000-0000-0000-000000000022";
        let land_def = CardDefinition {
            snow: false,
            world: false,
            id: land_id.into(),
            name: "Forest".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["forest".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![ManaColor::Green],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{land_id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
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
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let creature_def = CardDefinition {
            snow: false,
            world: false,
            id: creature_id.into(),
            name: "Grizzly Bears".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{creature_id}:spell"),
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
                saga_final_chapter: None,
        };
        let catalog = fixture_catalog_with_tokens(vec![land_def, creature_def], vec![]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "top-filtered-test".into(),
                seed: 7,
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
                cards: vec![
                    FixtureCard {
                        definition: creature_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: owner,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: creature_id.into(),
                    ability: Some(format!("{creature_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };

        let selection = LibrarySelection::TopFilteredToHandAndRest {
            look_count: 3,
            minimum: 0,
            maximum: 2,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            rest: LibraryRestDestination::Graveyard,
            random_remainder: false,
            selected_reveal: true,
            public_reveal: false,
        };
        assert!(is_executable_library_selection(&selection));
        let operand = PrivateOperand::Library(selection);
        assert_eq!(
            operand.scope(),
            PrivateZoneScope::LibraryTop { requested: 3 }
        );
        assert_eq!(
            operand.bounds(1),
            ChoiceBounds {
                minimum: 0,
                maximum: 1,
                ordered: false,
            }
        );

        let domain = state
            .inspect_private_domain(owner, owner, operand.scope())
            .unwrap();
        let choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand,
            domain,
        };

        let eligible = choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(eligible.len(), 1);
        let land_ref = eligible[0];

        // Choosing the matching land moves it to hand (revealed) and sends the
        // two non-matching creatures to the graveyard.
        let plan = choice.plan(vec![land_ref]).unwrap();
        match plan {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(
                    chosen,
                    vec![ChosenMove {
                        object: land_ref,
                        placement: Placement::Hand,
                        reveal: true,
                    }]
                );
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
                assert!(put_graveyard
                    .iter()
                    .all(|m| m.placement == Placement::Graveyard && !m.reveal));
            }
            other => panic!("unexpected plan: {other:?}"),
        }

        // Fail-to-find (`minimum == 0`): empty selection sends all 3 to graveyard.
        let fail_to_find = choice.plan(Vec::new()).unwrap();
        match fail_to_find {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 3);
            }
            other => panic!("unexpected plan: {other:?}"),
        }

        // Random remainder shuffle uses `state.random_below` and preserves the set.
        let mut to_shuffle = choice.domain.subjects().to_vec();
        let original_set: BTreeSet<ObjectRef> = to_shuffle.iter().copied().collect();
        let stream = format!("library-bottom-order:{}", owner.0);
        let rng_before = state.rng_position(Some(&stream));
        shuffle_objects(&mut state, &entry, &stream, &mut to_shuffle).unwrap();
        let rng_after = state.rng_position(Some(&stream));
        assert!(rng_after > rng_before);
        let shuffled_set: BTreeSet<ObjectRef> = to_shuffle.iter().copied().collect();
        assert_eq!(shuffled_set, original_set);
    }
}
