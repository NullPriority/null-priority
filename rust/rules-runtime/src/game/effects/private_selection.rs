//! Scope an ordinary authored private choice without mutating game state.

pub mod hand_inspection;
pub mod target_library_inspection;
use super::{effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{
    LibraryInstruction, LibrarySelectionMax, RemainderOrder, VariableSelectedDestination,
    VariableSelectionPolicy,
};
use crate::game::artifacts::private_selection::{
    AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement,
    LandSearch,
    LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination,
    LibrarySelection,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{
    CardDefinition, CardType, Catalog, ObjectPredicate, Operation, RecipientRef,
};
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
    VariableSelection {
        look_count: AmountExpr,
        minimum: u16,
        maximum: LibrarySelectionMax,
        predicate_groups: Vec<Vec<ObjectPredicate>>,
        selection_policy: VariableSelectionPolicy,
        selected_destination: VariableSelectedDestination,
        entry_tapped: bool,
        public_reveal: bool,
        selected_reveal: bool,
        remainder_destination: LibraryRestDestination,
        remainder_order: RemainderOrder,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PrivateChoice {
    stack: StackId,
    path: InstructionPath,
    operand: PrivateOperand,
    domain: PrivateDomain,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    resolved_max_count: Option<u16>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Placement {
    Hand,
    Battlefield,
    BattlefieldTapped,
    GraveyardAsDiscard,
    Graveyard,
    Exile,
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
        keep_top: Vec<ObjectRef>,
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
                    | LibrarySelection::TopAllMatchingToHandAndRest { .. }
                    | LibrarySelection::TopOptionalSlotsToHandAndRest { .. }
                    | LibrarySelection::TopToHandAndTop { .. }
                    | LibrarySelection::TopOptionalGraveyard { .. }
                    | LibrarySelection::SearchLibrary { .. }
                    | LibrarySelection::SearchTargetedLibrary { .. }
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
            Operation::Library {
                instruction:
                    instruction @ LibraryInstruction::VariableSelection {
                        look_count,
                        minimum,
                        maximum,
                        predicate_groups,
                        selection_policy,
                        selected_destination,
                        entry_tapped,
                        public_reveal,
                        selected_reveal,
                        remainder_destination,
                        remainder_order,
                    },
            } if instruction.clone().validate().is_ok() => Some(Self::VariableSelection {
                look_count: look_count.clone(),
                minimum: *minimum,
                maximum: *maximum,
                predicate_groups: predicate_groups.clone(),
                selection_policy: *selection_policy,
                selected_destination: *selected_destination,
                entry_tapped: *entry_tapped,
                public_reveal: *public_reveal,
                selected_reveal: *selected_reveal,
                remainder_destination: *remainder_destination,
                remainder_order: *remainder_order,
            }),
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
            Self::Library(LibrarySelection::TopAllMatchingToHandAndRest { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
                look_count, ..
            }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*look_count),
            },
            Self::Library(LibrarySelection::TopToHandAndTop { look, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look),
                }
            }
            Self::Library(LibrarySelection::TopOptionalGraveyard { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(
                LibrarySelection::SearchLand { .. }
                | LibrarySelection::SearchLibrary { .. }
                | LibrarySelection::SearchTargetedLibrary { .. },
            ) => PrivateZoneScope::Library,
            Self::Hand(_) => PrivateZoneScope::Hand,
            Self::VariableSelection { .. } => PrivateZoneScope::LibraryTop { requested: 0 },
        }
    }

    fn bounds(&self, eligible: usize) -> ChoiceBounds {
        self.bounds_with_max(eligible, None)
    }

    fn bounds_with_max(&self, eligible: usize, resolved_max: Option<u16>) -> ChoiceBounds {
        let (minimum, maximum, ordered) = match self {
            // CR 701.19b: only a restricted search may fail to find.
            Self::Library(LibrarySelection::SearchLibrary {
                filter,
                max_count,
                ordered,
                ..
            }) => {
                let cap = resolved_max.unwrap_or(*max_count);
                let maximum = eligible.min(usize::from(cap));
                let minimum = if filter.is_empty() { maximum } else { 0 };
                (minimum, maximum, *ordered)
            }
            Self::Library(LibrarySelection::SearchTargetedLibrary {
                filter,
                min_count,
                max_count,
                name_target_slot,
                ..
            }) => {
                let maximum = eligible.min(usize::from(*max_count));
                let minimum = if filter.is_empty() && name_target_slot.is_none() {
                    maximum
                } else {
                    usize::from(*min_count).min(maximum)
                };
                (minimum, maximum, false)
            }
            Self::Library(selection) => selection.selection_bounds(eligible),
            Self::Hand(selection) => selection.selection_bounds(eligible),
            Self::VariableSelection {
                minimum,
                maximum,
                selection_policy,
                ..
            } => {
                let max_cap = match maximum {
                    LibrarySelectionMax::Fixed(m) => usize::from(*m).min(eligible),
                    LibrarySelectionMax::AllLooked => eligible,
                };
                match selection_policy {
                    VariableSelectionPolicy::AllMatching => (max_cap, max_cap, false),
                    VariableSelectionPolicy::FixedAny
                    | VariableSelectionPolicy::UpToAny
                    | VariableSelectionPolicy::UpToMatching
                    | VariableSelectionPolicy::OptionalSlots => {
                        (usize::from(*minimum).min(max_cap), max_cap, false)
                    }
                }
            }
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

fn filter_uses_discarded_source_mana_value(filter: &LibraryCardFilter) -> bool {
    filter.mana_value_equal_discarded_source
        || filter
            .any_of
            .iter()
            .any(filter_uses_discarded_source_mana_value)
}

fn resolve_discarded_source_mana_value(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<u32>, Error> {
    let source = entry.object.source.ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a source object")
    })?;
    let paid = entry.paid_cost.as_ref().ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a paid cost receipt")
    })?;
    let payment = paid.departure_for_source().ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a paid source departure")
    })?;
    if payment.object != source {
        return Err(invalid_state(
            "discarded-source mana value receipt names a different object",
        ));
    }
    let receipt = crate::game::events::paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        crate::game::events::PaidDepartureKind::Discard,
    )
    .map_err(|error| effect_error(entry, error))?;
    // CR 701.9c: if an unrevealed discard was redirected to a hidden zone
    // (or arrived face down without being revealed to all active seats), its
    // characteristics are undefined.
    let arrival_card = state.object(receipt.arrival).ok();
    let revealed_to_all = arrival_card.is_some_and(|card| {
        state
            .players()
            .iter()
            .filter(|player| player.in_game)
            .all(|player| card.revealed_to.contains(&player.id))
    });
    let face_down = arrival_card.is_some_and(|card| card.face_down);
    let public_arrival = receipt.destination.is_public() && !face_down;
    if !public_arrival && !revealed_to_all {
        return Ok(None);
    }
    receipt
        .effective()
        .and_then(|facts| facts.mana_value)
        .map(Some)
        .ok_or_else(|| {
            invalid_state("discarded-source departure receipt is missing its mana value")
        })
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
    discarded_mana_value: Option<u32>,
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
    if !filter.keywords_all.iter().all(|wanted| {
        definition
            .keywords
            .iter()
            .any(|actual| actual.label().eq_ignore_ascii_case(wanted))
    }) {
        return false;
    }
    if !filter.keywords_any.is_empty()
        && !filter.keywords_any.iter().any(|wanted| {
            definition
                .keywords
                .iter()
                .any(|actual| actual.label().eq_ignore_ascii_case(wanted))
        })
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
    if filter.mana_value_equal_discarded_source
        && !discarded_mana_value.is_some_and(|mv| mana_value == mv)
    {
        return false;
    }
    if !filter.any_of.is_empty()
        && !filter.any_of.iter().any(|branch| {
            matches_library_card_filter(definition, branch, announced_x, discarded_mana_value)
        })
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

fn collect_library_search_permissions(
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<super::static_permissions::StaticPermissionSource>, Error> {
    use super::static_permissions::{StaticActionPermission, StaticPermissionSource};
    let frame = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down {
            continue;
        }
        let Some(active) =
            crate::game::layers::active_source_abilities(&frame, card.reference())?
        else {
            continue;
        };
        for program in active.programs {
            if let crate::game::artifacts::AbilityKind::StaticActionPermission {
                permission: permission @ StaticActionPermission::FixedLibrarySearchRule { .. },
            } = program.kind
            {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission,
                });
            }
        }
    }
    Ok(sources)
}

fn is_library_search_operand(operand: &PrivateOperand) -> bool {
    matches!(
        operand,
        PrivateOperand::Library(
            LibrarySelection::SearchLibrary { .. }
            | LibrarySelection::SearchTargetedLibrary { .. }
            | LibrarySelection::SearchLand { .. }
        )
    )
}

fn private_library_owner(
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
    operand: &PrivateOperand,
) -> Result<SeatId, Error> {
    if let PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
        library_player_slot: Some(slot),
        ..
    }) = operand
    {
        let owners = super::bindings::bound_player_set(
            state,
            entry,
            &RecipientRef::AnnouncedTarget { slot: *slot },
        )?;
        let [owner] = owners.as_slice() else {
            return Err(invalid_state(
                "targeted library search requires exactly one live target player",
            ));
        };
        return Ok(*owner);
    }
    Ok(actor)
}

fn evaluate_search_decision(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
) -> Result<super::static_permissions::LibrarySearchDecision, Error> {
    let sources = collect_library_search_permissions(state, catalog)?;
    Ok(super::static_permissions::evaluate_library_search_permission(
        state,
        searcher,
        entry.object.controller,
        &sources,
    ))
}

fn effective_scope(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
    operand: &PrivateOperand,
) -> Result<PrivateZoneScope, Error> {
    if is_library_search_operand(operand) {
        match evaluate_search_decision(state, catalog, entry, searcher)? {
            super::static_permissions::LibrarySearchDecision::Allowed => {
                return Ok(PrivateZoneScope::Library);
            }
            super::static_permissions::LibrarySearchDecision::TopOnly { count } => {
                let requested = usize::try_from(count).map_err(|_| {
                    invalid_state("library search top_count exceeds platform usize")
                })?;
                return Ok(PrivateZoneScope::LibraryTop { requested });
            }
            super::static_permissions::LibrarySearchDecision::Prohibited => {
                return Ok(PrivateZoneScope::LibraryTop { requested: 0 });
            }
        }
    }
    if let PrivateOperand::VariableSelection { look_count, .. } = operand {
        let resolved = super::amounts::magnitude(state, catalog, entry, look_count)?;
        let requested = usize::try_from(resolved)
            .map_err(|_| invalid_state("variable library look count exceeds platform usize"))?;
        return Ok(PrivateZoneScope::LibraryTop { requested });
    }
    Ok(operand.scope())
}

fn can_assign_distinct_slots(candidate_slots: &[Vec<usize>]) -> bool {
    fn backtrack(idx: usize, candidate_slots: &[Vec<usize>], used: &mut BTreeSet<usize>) -> bool {
        if idx == candidate_slots.len() {
            return true;
        }
        for &slot in &candidate_slots[idx] {
            if used.insert(slot) {
                if backtrack(idx + 1, candidate_slots, used) {
                    return true;
                }
                used.remove(&slot);
            }
        }
        false
    }
    let mut used = BTreeSet::new();
    backtrack(0, candidate_slots, &mut used)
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
        let owner = private_library_owner(state, entry, actor, &operand)?;
        let scope = effective_scope(state, catalog, entry, owner, &operand)?;
        let resolved_max_count = match &operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                let raw = super::amounts::magnitude(state, catalog, entry, expr)?;
                Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => None,
        };
        let domain = state
            .inspect_private_domain(actor, owner, scope)
            .map_err(|error| effect_error(entry, error))?;
        Ok(Self {
            stack: entry.id,
            path,
            operand,
            domain,
            resolved_max_count,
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
        let scope_ok = if matches!(&self.operand, PrivateOperand::VariableSelection { .. }) {
            // The dynamic look count is frozen at resolution begin time; keep
            // the captured LibraryTop window unchanged across resume/replay.
            matches!(self.domain.scope(), PrivateZoneScope::LibraryTop { .. })
        } else {
            let expected_scope =
                effective_scope(state, catalog, entry, self.domain.owner(), &self.operand)?;
            self.domain.scope() == expected_scope
        };
        let expected_owner = private_library_owner(state, entry, self.domain.actor(), &self.operand)?;
        let resolved_max_ok = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                // No actions may intervene in a pending search. Restore must
                // authenticate the derived bound, including a legitimate zero.
                let raw = super::amounts::magnitude(state, catalog, entry, expr)?;
                self.resolved_max_count == Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => self.resolved_max_count.is_none(),
        };
        if !entry.targets_checked
            || actual.as_ref() != Some(&self.operand)
            || entry.id != self.stack
            || Some(self.domain.actor()) != private_actor(state, catalog, entry, &self.path)?
            || self.domain.owner() != expected_owner
            || !scope_ok
            || !resolved_max_ok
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
        if let PrivateOperand::Library(
            LibrarySelection::TopFilteredToHandAndRest { predicate, .. }
            | LibrarySelection::TopAllMatchingToHandAndRest { predicate, .. }
            | LibrarySelection::TopOptionalGraveyard { predicate, .. },
        ) = &self.operand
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
        if let PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
            slot_predicates,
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
                if slot_predicates
                    .iter()
                    .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        if let PrivateOperand::VariableSelection {
            predicate_groups,
            selection_policy,
            ..
        } = &self.operand
        {
            if matches!(
                selection_policy,
                VariableSelectionPolicy::FixedAny | VariableSelectionPolicy::UpToAny
            ) || predicate_groups.is_empty()
            {
                return Ok(self.presentation_subjects());
            }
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
                if predicate_groups.iter().any(|group| {
                    group
                        .iter()
                        .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                }) {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        let (land_selector, card_filter) = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                (Some(search.selector), None)
            }
            PrivateOperand::Library(LibrarySelection::SearchLibrary { filter, .. })
            | PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary { filter, .. }) => {
                (None, Some(filter))
            }
            PrivateOperand::Hand(HandSelection::PutCard { filter, .. }) => (None, Some(filter)),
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
        let discarded_mana_value = match card_filter {
            Some(filter) if filter_uses_discarded_source_mana_value(filter) => {
                resolve_discarded_source_mana_value(state, entry)?
            }
            _ => None,
        };
        let required_name: Option<String> = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
                name_target_slot: Some(slot),
                ..
            }) => match super::bindings::current_bound_target(state, entry, usize::from(*slot))? {
                Some(Target::Object { object }) => {
                    let target_obj = state
                        .object(object)
                        .map_err(|error| effect_error(entry, error))?;
                    let target_def = catalog.card(&target_obj.definition).ok_or_else(|| {
                        invalid_state("target-name search lacks target immutable card facts")
                    })?;
                    Some(target_def.name.clone())
                }
                _ => return Ok(Vec::new()),
            },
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
            if let Some(ref target_name) = required_name {
                if definition.name != *target_name {
                    continue;
                }
            }
            let matches = match card_filter {
                Some(filter) => matches_library_card_filter(
                    definition,
                    filter,
                    announced_x,
                    discarded_mana_value,
                ),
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
        let bounds = self.operand.bounds_with_max(offered.len(), self.resolved_max_count);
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
        let bounds = self.operand.bounds_with_max(offered.len(), self.resolved_max_count);
        let selected =
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?;
        if let PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
            slot_predicates,
            ..
        }) = &self.operand
            && !selected.is_empty()
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected slot card has no live characteristics",
                    ));
                };
                let matching: Vec<usize> = slot_predicates
                    .iter()
                    .enumerate()
                    .filter_map(|(idx, predicate)| {
                        crate::game::layers::matches(&facts, predicate, context).then_some(idx)
                    })
                    .collect();
                if matching.is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected card does not match any authored slot predicate",
                    ));
                }
                candidate_slots.push(matching);
            }
            if !can_assign_distinct_slots(&candidate_slots) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "selected cards cannot be assigned to distinct authored slots",
                ));
            }
        }
        if let PrivateOperand::VariableSelection {
            predicate_groups,
            selection_policy: VariableSelectionPolicy::OptionalSlots,
            ..
        } = &self.operand
            && !selected.is_empty()
            && !predicate_groups.is_empty()
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected slot card has no live characteristics",
                    ));
                };
                let matching: Vec<usize> = predicate_groups
                    .iter()
                    .enumerate()
                    .filter_map(|(idx, group)| {
                        group
                            .iter()
                            .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                            .then_some(idx)
                    })
                    .collect();
                if matching.is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected card does not match any authored slot predicate",
                    ));
                }
                candidate_slots.push(matching);
            }
            if !can_assign_distinct_slots(&candidate_slots) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "selected cards cannot be assigned to distinct authored slots",
                ));
            }
        }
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
                    keep_top: Vec::new(),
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
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopAllMatchingToHandAndRest {
                rest, ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected matching library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let chosen_moves = selected
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Hand, false))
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
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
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
                            "selected slot library card is duplicate or outside inspected domain",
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
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopToHandAndTop {
                take_hand, rest, ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let hand_count = selected.len().min(usize::from(*take_hand));
                let chosen_moves = selected[..hand_count]
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Hand, false))
                    .collect();
                let keep_top = selected[hand_count..].to_vec();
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
                    keep_top,
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopOptionalGraveyard {
                selected_reveal,
                ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected graveyard library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let put_graveyard = selected
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Graveyard, *selected_reveal))
                    .collect();
                let keep_top = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: Vec::new(),
                    keep_top,
                    put_bottom: Vec::new(),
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
                ordered,
                ..
            }) => {
                let placement = search_destination_placement(*destination);
                if *ordered {
                    return Err(invalid_state("ordered library search cannot produce a zone move"));
                }
                let moves = selected
                    .into_iter()
                    .map(|object| chosen(object, placement, *reveal))
                    .collect();
                Ok(AcceptedPrivateChoice::Search(moves))
            }
            PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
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
            PrivateOperand::Hand(HandSelection::PutCard { tapped, .. }) => {
                let placement = if *tapped {
                    Placement::BattlefieldTapped
                } else {
                    Placement::Battlefield
                };
                Ok(AcceptedPrivateChoice::Hand(
                    selected
                        .into_iter()
                        .map(|object| chosen(object, placement, false))
                        .collect(),
                ))
            }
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
            PrivateOperand::VariableSelection {
                selected_destination,
                entry_tapped,
                public_reveal,
                selected_reveal,
                remainder_destination,
                ..
            } => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected variable library card is duplicate or outside frozen window",
                        ));
                    }
                }
                let reveal_selected = *selected_reveal && !*public_reveal;
                let (chosen_moves, keep_top) = match selected_destination {
                    VariableSelectedDestination::LibraryTop => (Vec::new(), selected),
                    VariableSelectedDestination::Hand => (
                        selected
                            .into_iter()
                            .map(|object| chosen(object, Placement::Hand, reveal_selected))
                            .collect(),
                        Vec::new(),
                    ),
                    VariableSelectedDestination::Battlefield => {
                        let placement = if *entry_tapped {
                            Placement::BattlefieldTapped
                        } else {
                            Placement::Battlefield
                        };
                        (
                            selected
                                .into_iter()
                                .map(|object| chosen(object, placement, reveal_selected))
                                .collect(),
                            Vec::new(),
                        )
                    }
                };
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match remainder_destination {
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
                    keep_top,
                    put_bottom,
                    put_graveyard,
                })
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
        LibrarySearchDestination::Exile => Placement::Exile,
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
            Self::Exile => Zone::Exile,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approval: Option<crate::game::scheduler::NativeDecisionReceipt>,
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
                .bounds_with_max(
                    self.eligible(state, catalog, entry)?.len(),
                    self.resolved_max_count,
                )
                .ordered,
            observed,
        })
    }

    pub(super) fn expose_look(&self, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        if !is_library_search_operand(&self.operand)
            && let PrivateZoneScope::LibraryTop { requested } = self.domain.scope()
        {
            state
                .begin_scry_knowledge(self.actor(), requested, self.domain.subjects())
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(
            &self.operand,
            PrivateOperand::Library(
                LibrarySelection::TopFilteredToHandAndRest {
                    public_reveal: true,
                    ..
                } | LibrarySelection::TopAllMatchingToHandAndRest {
                    public_reveal: true,
                    ..
                } | LibrarySelection::TopOptionalSlotsToHandAndRest {
                    public_reveal: true,
                    ..
                }
            ) | PrivateOperand::VariableSelection {
                public_reveal: true,
                ..
            }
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
        if is_library_search_operand(&self.operand) {
            return Ok(
                evaluate_search_decision(state, catalog, entry, self.actor())?
                    != super::static_permissions::LibrarySearchDecision::Prohibited,
            );
        }
        let options = self.eligible(state, catalog, entry)?;
        Ok(!options.is_empty() || self.domain.scope() == PrivateZoneScope::Library)
    }

    /// These mandatory searches carry a separate shuffle instruction even
    /// when a restriction prevents looking at the library altogether.
    pub(super) fn requires_prohibited_shuffle(&self) -> bool {
        matches!(&self.operand, PrivateOperand::Library(
            LibrarySelection::SearchLibrary { max_count_expr: Some(_), .. }
            | LibrarySelection::SearchLibrary { ordered: true, .. }
            | LibrarySelection::SearchLibrary { exile_free_cast_this_turn: true, .. }
        ))
    }

    pub(super) fn commit_prohibited_shuffle(
        &self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        self.validate(state, catalog, entry)?;
        if !self.requires_prohibited_shuffle()
            || self.needs_choice(state, catalog, entry)?
            || !self.domain.subjects().is_empty()
        {
            return Err(invalid_state("shuffle-only search requires a prohibited search"));
        }
        let owner = self.domain.owner();
        let cause = super::cause(entry);
        events::shuffle_library_for_effect(state, owner, cause)
            .map_err(|error| effect_error(entry, error))?;
        events::publish_library_result(state, catalog, events::CommittedLibraryAction {
            actor: self.actor(), library_owner: owner,
            kind: events::LibraryActionKind::Search { searched: false, moved: 0, shuffled: true },
            cause,
        }).map_err(|error| effect_error(entry, error))?;
        Ok(super::completed(true))
    }

    pub(super) fn has_nonempty_variable_window(&self) -> bool {
        matches!(self.operand, PrivateOperand::VariableSelection { .. })
            && !self.domain.subjects().is_empty()
    }

    /// Commit remainder placement (bottom or graveyard) when a variable library
    /// selection inspects a non-empty prefix with zero eligible matching cards.
    pub(super) fn commit_empty_remainder(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        self.validate(state, catalog, entry)?;
        if !matches!(self.operand, PrivateOperand::VariableSelection { .. })
            || !self.eligible(state, catalog, entry)?.is_empty()
        {
            return Err(invalid_state(
                "empty remainder commit requires an unmatched variable selection window",
            ));
        }
        let plan = self.plan(Vec::new())?;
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
        self.complete_move(state, catalog, entry, Vec::new(), plan, progress, None)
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
        if is_library_search_operand(&self.operand)
            && evaluate_search_decision(state, catalog, entry, self.actor())?
                == super::static_permissions::LibrarySearchDecision::Prohibited
        {
            return Ok(super::completed(false));
        }
        let selected = self.read_selection(state, catalog, entry, selection)?;
        if let PrivateOperand::Library(LibrarySelection::SearchLibrary {
            destination: LibrarySearchDestination::LibraryTop, ordered: true, reveal, ..
        }) = &self.operand
        {
            let owner = self.domain.owner();
            let cause = super::cause(entry);
            if *reveal {
                // The chosen order remains private. Publish the set in stable
                // object order before the shuffle, not the submitted draw order.
                let mut visible = selected.clone();
                visible.sort_unstable();
                events::publish_selected_library_reveal(state, owner, &visible, cause)
                    .map_err(|error| effect_error(entry, error))?;
            }
            events::shuffle_library_below_selection(state, owner, cause, &selected)
                .map_err(|error| effect_error(entry, error))?;
            events::publish_library_result(state, catalog, events::CommittedLibraryAction {
                actor: self.actor(),
                library_owner: owner,
                kind: events::LibraryActionKind::Search {
                    searched: true,
                    moved: u32::try_from(selected.len())
                        .map_err(|_| invalid_state("ordered search exceeds its checked bound"))?,
                    shuffled: true,
                },
                cause,
            }).map_err(|error| effect_error(entry, error))?;
            return Ok(super::completed(true));
        }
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
                let resolved_approval = match approval {
                    Some(receipt) => Some(receipt),
                    None if selected.is_empty()
                        && matches!(
                            self.operand,
                            PrivateOperand::VariableSelection { .. }
                        ) =>
                    {
                        None
                    }
                    None => {
                        return Err(invalid_state(
                            "held movement has no consumed private selection",
                        ));
                    }
                };
                return Ok(super::pending_effect(
                    entry,
                    super::PendingInstruction::PrivateMove {
                        request: PrivateMove {
                            request: self,
                            selected,
                            approval: resolved_approval,
                            continuation,
                        },
                    },
                ));
            }
        };
        let owner = self.domain.owner();
        let random_remainder = matches!(
            &self.operand,
            PrivateOperand::Library(
                LibrarySelection::TopFilteredToHandAndRest {
                    random_remainder: true,
                    ..
                } | LibrarySelection::TopOptionalSlotsToHandAndRest {
                    random_remainder: true,
                    ..
                }
            ) | PrivateOperand::VariableSelection {
                remainder_order: RemainderOrder::Random,
                ..
            }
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
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                let removals = chosen
                    .iter()
                    .chain(put_graveyard.iter())
                    .map(|move_card| move_card.object)
                    .collect::<Vec<_>>();
                let mut bottom = put_bottom.clone();
                if random_remainder && bottom.len() > 1 {
                    let stream = format!("library-bottom-order:{}", owner.0);
                    shuffle_objects(state, entry, &stream, &mut bottom)?;
                }
                if !keep_top.is_empty() || !bottom.is_empty() {
                    Some(
                        state
                            .prepare_library_parcel(&self.domain, &removals, keep_top, &bottom)
                            .map_err(|error| effect_error(entry, error))?,
                    )
                } else {
                    None
                }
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
        if matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                exile_free_cast_this_turn: true,
                ..
            })
        ) {
            let exiled: Vec<_> = arrivals
                .iter()
                .filter(|arrival| arrival.destination == Zone::Exile)
                .cloned()
                .collect();
            if !exiled.is_empty() {
                let proof = events::publish_face_up_exile_with_duration(
                    state,
                    self.actor(),
                    &exiled,
                    super::cause(entry),
                    crate::game::state::PermittedPlayPrice::WithoutBaseManaCostOnly,
                    crate::game::state::PlayPermissionDuration::ThisTurn,
                )
                .map_err(|error| effect_error(entry, error))?;
                if !proof.arrivals().is_empty() {
                    state
                        .bank_play_permissions(&proof)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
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
        match &self.approval {
            Some(approval) => {
                approval.validate_effect_objects(state, entry, self.request.path(), &self.selected)?;
            }
            None if self.selected.is_empty()
                && matches!(
                    self.request.operand,
                    PrivateOperand::VariableSelection { .. }
                ) => {}
            None => {
                return Err(invalid_state(
                    "held private movement has no consumed private selection",
                ));
            }
        }
        let offered = self.request.eligible(state, catalog, entry)?;
        let bounds = self.request.operand.bounds_with_max(offered.len(), self.request.resolved_max_count);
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
            self.approval,
        )
    }
}

fn private_actor(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match path::operation_at(catalog, entry, path)? {
        Operation::Library {
            instruction: LibraryInstruction::SearchTargetControllerBasic { slot },
        } => {
            return super::batch::bound_player(
                state,
                catalog,
                entry,
                &crate::game::artifacts::RecipientRef::TargetController { slot: *slot },
            );
        }
        Operation::Library {
            instruction:
                LibraryInstruction::Selection {
                    selection:
                        LibrarySelection::SearchTargetedLibrary {
                            library_player_slot: Some(slot),
                            actor_is_library_player: true,
                            ..
                        },
                },
        } => {
            return super::batch::bound_player(
                state,
                catalog,
                entry,
                &crate::game::artifacts::RecipientRef::AnnouncedTarget { slot: *slot },
            );
        }
        _ => {}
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
    let bound: BTreeSet<SeatId> = match selection.players {
        // Annihilator (CR 702.86a): resolve the defending player from the
        // original attack declaration (CR 508.5), matching bindings.rs:383,761.
        // Fails closed when the stack entry has no valid attack trigger context.
        crate::game::artifacts::RecipientRef::DeclaredAttack => {
            super::bindings::declared_attack_defending_player(state, entry)?
                .into_iter()
                .collect()
        }
        _ => super::batch::Binding::new(state, catalog, entry)
            .bind_players(&selection.players, "APNAP selection requires player recipients")?
            .into_iter()
            .collect(),
    };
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

fn apnap_alternative_discard_sets(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    alt: &AlternativeDiscardSpec,
    seat: SeatId,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>, usize), Error> {
    let zone = selection.zone.as_zone();
    let context = crate::game::layers::MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    let mut eligible = Vec::new();
    let mut qualifying = Vec::new();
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
        if !crate::game::layers::matches_with_state(
            state,
            catalog,
            card,
            &facts,
            &selection.predicate,
            context,
        ) {
            continue;
        }
        eligible.push(reference);
        if alt.qualifying_queries.iter().any(|pred| {
            crate::game::layers::matches_with_state(state, catalog, card, &facts, pred, context)
        }) {
            qualifying.push(reference);
        }
    }
    let fallback_count = eligible.len().min(usize::from(alt.fallback_count));
    Ok((eligible, qualifying, fallback_count))
}

fn resolve_apnap_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<usize, Error> {
    match &selection.count_expr {
        Some(expr) => {
            let value = super::amounts::magnitude(state, catalog, entry, expr)?;
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        None => Ok(usize::from(selection.count)),
    }
}

fn resolve_apnap_count_for(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    eligible_len: usize,
) -> Result<usize, Error> {
    match &selection.count_expr {
        Some(expr) if super::amounts::contains_fraction_of_subject(expr) => {
            let subject = i32::try_from(eligible_len)
                .map_err(|_| invalid_state("APNAP eligible count exceeds signed i32 range"))?;
            let value =
                super::amounts::magnitude_with_subject(state, catalog, entry, expr, subject)?;
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        _ => resolve_apnap_count(state, catalog, entry, selection),
    }
}

fn apnap_bounds(selection: &ApnapSelection, count: usize, eligible_len: usize) -> ChoiceBounds {
    let maximum = eligible_len.min(count);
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
        if selection.alternative_discard.is_none()
            && !selection
                .count_expr
                .as_ref()
                .is_some_and(super::amounts::contains_fraction_of_subject)
            && resolve_apnap_count(state, catalog, entry, selection)? == 0
        {
            return Ok(ApnapStep::Complete(false));
        }
        let order = ordered_apnap_seats(state, catalog, entry, selection)?;
        if order.is_empty() {
            return Ok(ApnapStep::Complete(false));
        }
        let mut cursor = 0;
        let mut chosen = Vec::new();
        while let Some(&seat) = order.get(cursor) {
            let has_choice = if let Some(alt) = &selection.alternative_discard {
                let (eligible, _, fallback_count) =
                    apnap_alternative_discard_sets(state, catalog, entry, selection, alt, seat)?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible = apnap_eligible_for(state, catalog, entry, selection, seat)?;
                let count =
                    resolve_apnap_count_for(state, catalog, entry, selection, eligible.len())?;
                !eligible.is_empty() && count > 0
            };
            if has_choice {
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
            if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    alt,
                    record.seat,
                )?;
                let valid_len = if eligible.is_empty() {
                    record.selected.is_empty()
                } else {
                    record.selected.len() == fallback_count
                        || (record.selected.len() == 1 && qualifying.contains(&record.selected[0]))
                };
                if !valid_len {
                    return Err(invalid_state(
                        "APNAP selection recorded an invalid alternative discard subset",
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
            } else {
                let eligible =
                    apnap_eligible_for(state, catalog, entry, &self.selection, record.seat)?;
                let count = resolve_apnap_count_for(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                let bounds = apnap_bounds(&self.selection, count, eligible.len());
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
        let (observed, count) = if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                viewer,
            )?;
            let count = u16::try_from(fallback_count)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds the wire bound"))?;
            (eligible, count)
        } else {
            let observed = apnap_eligible_for(state, catalog, entry, &self.selection, viewer)?;
            let count = u16::try_from(resolve_apnap_count_for(
                state,
                catalog,
                entry,
                &self.selection,
                observed.len(),
            )?)
            .map_err(|_| invalid_state("APNAP dynamic count exceeds the wire bound"))?;
            (observed, count)
        };
        Ok(AuthorizedApnapPrompt {
            owner: viewer,
            zone: self.selection.zone,
            action: self.selection.action,
            hidden: self.selection.hidden,
            count,
            observed,
        })
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
        if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                self.active,
            )?;
            let fallback_max = u16::try_from(fallback_count)
                .map_err(|_| invalid_state("APNAP choice maximum exceeds the wire bound"))?;
            let eligible_options: Vec<ChoiceValue> = eligible
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect();
            if !qualifying.is_empty() && fallback_count > 1 {
                let qualifying_options: Vec<ChoiceValue> = qualifying
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect();
                return Ok(vec![
                    ChoiceSlot {
                        id: replies::ALTERNATIVE_DISCARD_QUALIFYING.into(),
                        min: 0,
                        max: 1,
                        options: qualifying_options,
                    },
                    ChoiceSlot {
                        id: replies::SELECTION_CARDS.into(),
                        min: 0,
                        max: fallback_max,
                        options: eligible_options,
                    },
                ]);
            }
            return Ok(vec![ChoiceSlot {
                id: replies::SELECTION_CARDS.into(),
                min: fallback_max,
                max: fallback_max,
                options: eligible_options,
            }]);
        }
        let offered = apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
        let count =
            resolve_apnap_count_for(state, catalog, entry, &self.selection, offered.len())?;
        let bounds = apnap_bounds(&self.selection, count, offered.len());
        let min = u16::try_from(bounds.minimum)
            .map_err(|_| invalid_state("APNAP choice minimum exceeds the wire bound"))?;
        let max = u16::try_from(bounds.maximum)
            .map_err(|_| invalid_state("APNAP choice maximum exceeds the wire bound"))?;
        Ok(vec![ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min,
            max,
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        }])
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let mut slots = self.slots(state, catalog, entry)?;
        if slots.len() == 1 {
            Ok(slots.remove(0))
        } else {
            Err(invalid_state(
                "APNAP alternative discard offers multiple choice slots",
            ))
        }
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
        let selected = if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                self.active,
            )?;
            if !qualifying.is_empty() && fallback_count > 1 {
                replies::decode_alternative_discard(
                    selection,
                    &qualifying,
                    &eligible,
                    fallback_count,
                )?
            } else {
                replies::decode_selection_cards(
                    selection,
                    &eligible,
                    fallback_count,
                    fallback_count,
                )?
            }
        } else {
            let offered =
                apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
            let count =
                resolve_apnap_count_for(state, catalog, entry, &self.selection, offered.len())?;
            let bounds = apnap_bounds(&self.selection, count, offered.len());
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?
        };
        self.chosen.push(ApnapSeatChoice {
            seat: self.active,
            selected,
        });
        self.cursor += 1;
        while let Some(&next_seat) = self.order.get(self.cursor) {
            let has_choice = if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    alt,
                    next_seat,
                )?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible =
                    apnap_eligible_for(state, catalog, entry, &self.selection, next_seat)?;
                let next_count = resolve_apnap_count_for(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                !eligible.is_empty() && next_count > 0
            };
            if has_choice {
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
    use crate::game::artifacts::{
        ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        ManaCost, ManaOutput,
    };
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
            layout: Default::default(),
            secondary_face: None,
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
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
            triggered_damage_shares: Vec::new(),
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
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
            keep_top: Vec::new(),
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
                count_expr: None,
                alternative_discard: None,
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
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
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
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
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

        // Dynamic max_count_expr clamps bounds to the resolved value (including 0).
        let dynamic = PrivateOperand::Library(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Land],
                ..LibraryCardFilter::default()
            },
            max_count: u16::MAX,
            max_count_expr: Some(crate::game::artifacts::quantity::AmountExpr::Fixed(2)),
            destination: LibrarySearchDestination::BattlefieldTapped,
            reveal: false,
            ordered: false,
            exile_free_cast_this_turn: false,
        });
        assert_eq!(
            dynamic.bounds_with_max(5, Some(0)),
            ChoiceBounds { minimum: 0, maximum: 0, ordered: false }
        );
        assert_eq!(
            dynamic.bounds_with_max(5, Some(2)),
            ChoiceBounds { minimum: 0, maximum: 2, ordered: false }
        );
        assert_eq!(
            dynamic.bounds_with_max(1, Some(4)),
            ChoiceBounds { minimum: 0, maximum: 1, ordered: false }
        );

        // Ordered LibraryTop search (Dwarven Recruiter / Goblin Recruiter).
        let ordered_top = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                subtypes_any: vec!["goblin".to_string()],
                ..LibraryCardFilter::default()
            },
            max_count: u16::MAX,
            max_count_expr: None,
            destination: LibrarySearchDestination::LibraryTop,
            reveal: true,
            ordered: true,
            exile_free_cast_this_turn: false,
        };
        assert!(ordered_top.validate().is_ok());
        assert_eq!(
            PrivateOperand::Library(ordered_top).bounds(3),
            ChoiceBounds { minimum: 0, maximum: 3, ordered: true }
        );

        // Reject ordered=true on non-library_top destinations and exile_free_cast on non-exile.
        assert!(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            max_count_expr: None,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
            ordered: true,
            exile_free_cast_this_turn: false,
        }
        .validate()
        .is_err());
        assert!(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            max_count_expr: None,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
            ordered: false,
            exile_free_cast_this_turn: true,
        }
        .validate()
        .is_err());
    }

    #[test]
    fn library_card_filter_evaluates_all_fields_and_announced_x() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;
        use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost};

        let pin = "1".repeat(64);
        let creature = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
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
            abilities: vec![AbilityDefinition {
                id: "20000000-0000-0000-0000-000000000010:spell".into(),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
        assert!(matches_library_card_filter(&creature, &filter, Some(3), None));
        assert!(!matches_library_card_filter(&creature, &filter, Some(2), None));
        assert!(!matches_library_card_filter(&creature, &filter, None, None));
        let excluded_type = LibraryCardFilter {
            excluded_types: vec![CardType::Creature],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(&creature, &excluded_type, None, None));
        let excluded_supertype = LibraryCardFilter {
            excluded_supertypes: vec!["legendary".into()],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(
            &creature,
            &excluded_supertype,
            None,
            None
        ));
        let discarded_filter = LibraryCardFilter {
            mana_value_equal_discarded_source: true,
            ..LibraryCardFilter::default()
        };
        assert!(matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            Some(3)
        ));
        assert!(!matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            Some(2)
        ));
        assert!(!matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            None
        ));
    }


    #[test]
    fn transmute_discarded_source_mana_value_filters_library_and_respects_cr_701_9c() {
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::cost::{
            CostDeclaration, CostSlotId, PaidCostReceipt, PaidObjectCost,
        };
        use crate::game::artifacts::{
            AbilityKind, CardProvenance, ManaColor, fixture_ability,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::events::{
            DepartureCause, DepartureDemand, PaidDepartureKind, ZoneProposal, move_zone_for_cost,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let transmute_two_id = "20000000-0000-0000-0000-000000000101";
        let transmute_zero_id = "20000000-0000-0000-0000-000000000102";
        let land_id = "20000000-0000-0000-0000-000000000103";
        let mv2_id = "20000000-0000-0000-0000-000000000104";
        let mv3_id = "20000000-0000-0000-0000-000000000105";

        let make_search_op = || Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        mana_value_equal_discarded_source: true,
                        ..LibraryCardFilter::default()
                    },
                    max_count: 1,
                    destination: LibrarySearchDestination::Hand,
                    reveal: true,
                    max_count_expr: None,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        };
        let make_transmute_ability = |id: &str| {
            fixture_ability(
                format!("{id}:transmute"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::HandOwner,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0, 2, 0, 0, 0, 0],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: true,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![make_search_op()],
            )
        };
        let make_card = |id: &str,
                         name: &str,
                         card_types: Vec<CardType>,
                         mana_cost: Option<ManaCost>,
                         extra_ab| {
            let mut abilities = if card_types == vec![CardType::Land] {
                vec![fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec::from_v1(
                            ManaColor::Colorless,
                        ),
                    },
                    vec![],
                    vec![],
                )]
            } else {
                let spell_instructions = if card_types
                    .iter()
                    .any(|t| matches!(t, CardType::Instant | CardType::Sorcery))
                {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    vec![]
                };
                vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    spell_instructions,
                )]
            };
            if let Some(ab) = extra_ab {
                abilities.push(ab);
            }
            let is_land = card_types.contains(&CardType::Land);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types,
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: if is_land {
                    vec![]
                } else {
                    vec![ManaColor::Blue]
                },
                color_identity: vec![ManaColor::Blue],
                mana_cost,
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };

        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                make_card(
                    transmute_two_id,
                    "Muddle Fixture",
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 0,
                        colored: [0, 2, 0, 0, 0, 0],
                    }),
                    Some(make_transmute_ability(transmute_two_id)),
                ),
                make_card(
                    transmute_zero_id,
                    "Tolaria Fixture",
                    vec![CardType::Land],
                    None,
                    Some(make_transmute_ability(transmute_zero_id)),
                ),
                make_card(land_id, "Zero Land", vec![CardType::Land], None, None),
                make_card(
                    mv2_id,
                    "Two Drop",
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    }),
                    None,
                ),
                make_card(
                    mv3_id,
                    "Three Drop",
                    vec![CardType::Sorcery],
                    Some(ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    }),
                    None,
                ),
            ],
            vec![],
        )
        .expect("v6 catalog with transmute fixtures");

        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "transmute-mv-filter".into(),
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
                cards: vec![
                    FixtureCard {
                        definition: transmute_two_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: transmute_zero_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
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
                        definition: mv2_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: mv3_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");

        let find_ref = |state: &State, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .into_iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let land_ref = find_ref(&state, Zone::Library, land_id);
        let mv2_ref = find_ref(&state, Zone::Library, mv2_id);
        let src_two = find_ref(&state, Zone::Hand, transmute_two_id);
        let src_zero = find_ref(&state, Zone::Hand, transmute_zero_id);

        let discard_and_entry =
            |state: &mut State, source: ObjectRef, card_id: &str, stack_id: u64| {
                let ability_id = format!("{card_id}:transmute");
                let proposal =
                    ZoneProposal::for_object(state, source, Zone::Graveyard, None).unwrap();
                let arrival = move_zone_for_cost(
                    state,
                    &catalog,
                    proposal,
                    DepartureCause::PaidCost {
                        payer: owner,
                        ability: ability_id.clone(),
                        cost_slot: CostSlotId::SOURCE,
                        operation: PaidDepartureKind::Discard,
                    },
                    DepartureDemand {
                        effective: true,
                        ..DepartureDemand::default()
                    },
                )
                .unwrap();
                let entry = StackEntry {
                    id: StackId(stack_id),
                    note: None,
                    public_announcement: None,
                    paid_cost: Some(PaidCostReceipt {
                        payer: owner,
                        announced_source: source,
                        ability: ability_id.clone(),
                        declaration: CostDeclaration::default(),
                        mana_spent: [0, 2, 0, 0, 0, 1],
                        spent_sources: Vec::new(),
                        default_destination: None,
                        intrinsic_counter_prohibition: false,
                        objects: Vec::new(),
                        source_damage: None,
                        source_payment: Some(PaidObjectCost {
                            slot: CostSlotId::SOURCE,
                            occurrence: 0,
                            object: source,
                            departure_event: arrival.event,
                            tap_paid: false,
                        }),
                        counter: None,
                        activation_price: None,
                        granted_play: None,
                    }),
                    counter_target_snapshot: None,
                    is_copy: false,
                    ward_payment: None,
                    previous_effect_result: None,
                    action_announcement: None,
                    trigger_context: Default::default(),
                    trigger_source_damage: None,
                    triggered_modes: Vec::new(),
                    triggered_target_groups: Vec::new(),
                    triggered_damage_shares: Vec::new(),
                    trigger_declaration: None,
                    trigger_occurrence: None,
                    object: StackObject {
                        controller: owner,
                        kind: StackKind::ActivatedAbility,
                        source: Some(source),
                        program: ProgramRef {
                            card: card_id.into(),
                            ability: Some(ability_id),
                        },
                        targets: vec![],
                    },
                    instruction: 0,
                    targets_checked: true,
                    reflexive_body: Vec::new(),
                    reflexive_paid_x: None,
                };
                (entry, arrival.object)
            };

        let (entry_two, arrival_two) =
            discard_and_entry(&mut state, src_two, transmute_two_id, 1);
        let (entry_zero, _arrival_zero) =
            discard_and_entry(&mut state, src_zero, transmute_zero_id, 2);
        let domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::Library)
            .unwrap();
        let operand = PrivateOperand::Library(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                mana_value_equal_discarded_source: true,
                ..LibraryCardFilter::default()
            },
            max_count: 1,
            destination: LibrarySearchDestination::Hand,
            reveal: true,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        });
        let choice_two = PrivateChoice {
            stack: entry_two.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: operand.clone(),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        assert_eq!(
            choice_two.eligible(&state, &catalog, &entry_two).unwrap(),
            vec![mv2_ref]
        );
        // CR 701.19b / 702.53a: restricted search may fail to find.
        assert_eq!(
            choice_two.operand.bounds(1),
            ChoiceBounds {
                minimum: 0,
                maximum: 1,
                ordered: false,
            }
        );

        let choice_zero = PrivateChoice {
            stack: entry_zero.id,
            path: InstructionPath::flat(0).unwrap(),
            operand,
            domain,
            resolved_max_count: None,
        };
        assert_eq!(
            choice_zero.eligible(&state, &catalog, &entry_zero).unwrap(),
            vec![land_ref]
        );

        // CR 701.9c: face-down arrival without revelation to all seats yields undefined MV.
        state.object_mut(arrival_two).unwrap().face_down = true;
        state.object_mut(arrival_two).unwrap().revealed_to.clear();
        assert!(
            choice_two
                .eligible(&state, &catalog, &entry_two)
                .unwrap()
                .is_empty()
        );

        // Revealed to all in-game seats restores the discarded MV.
        state.object_mut(arrival_two).unwrap().revealed_to.insert(owner);
        state
            .object_mut(arrival_two)
            .unwrap()
            .revealed_to
            .insert(opponent);
        assert_eq!(
            choice_two.eligible(&state, &catalog, &entry_two).unwrap(),
            vec![mv2_ref]
        );

        // Missing paid_cost fails closed.
        let mut missing_receipt = entry_two.clone();
        missing_receipt.paid_cost = None;
        assert!(
            choice_two
                .eligible(&state, &catalog, &missing_receipt)
                .is_err()
        );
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
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::ReturnToHand,
        };
        assert_eq!(
            apnap_bounds(&base, 3, 2),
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
            apnap_bounds(&optional, 3, 5),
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
            apnap_bounds(&partial, 3, 1),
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
            layout: Default::default(),
            secondary_face: None,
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
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
            layout: Default::default(),
            secondary_face: None,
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
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
            triggered_damage_shares: Vec::new(),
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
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
            resolved_max_count: None,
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
                keep_top,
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
                assert!(keep_top.is_empty());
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
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert!(keep_top.is_empty());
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

    #[test]
    fn annihilator_declared_attack_resolves_defending_player_and_fails_closed() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ObjectPredicate, RecipientRef,
            fixture_catalog_with_tokens,
        };
        use crate::game::combat::{self, AttackAssignment, AttackRecipient};
        use crate::game::events::TriggerContext;
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let eldrazi_id = "20000000-0000-0000-0000-000000000031";
        let eldrazi_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: eldrazi_id.into(),
            name: "Eldrazi Attacker".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["Eldrazi".into()],
            power: Some(5),
            toughness: Some(5),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 6,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{eldrazi_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
        let catalog = fixture_catalog_with_tokens(vec![eldrazi_def], vec![]).unwrap();
        let attacker_seat = SeatId(0);
        let defender_seat = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "annihilator-declared-attack".into(),
                seed: 31,
                first_player: attacker_seat,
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
                    definition: eldrazi_id.into(),
                    owner: attacker_seat,
                    controller: attacker_seat,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let attacker_id = state.objects_in(attacker_seat, Zone::Battlefield)[0];
        let attacker = state.card(attacker_id).unwrap().reference();

        let make_selection = |count| ApnapSelection {
            players: RecipientRef::DeclaredAttack,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            count,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Sacrifice,
        };
        let annihilator_1 = make_selection(1);
        let annihilator_2 = make_selection(2);

        let mut entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: attacker_seat,
                kind: StackKind::TriggeredAbility,
                source: Some(attacker),
                program: ProgramRef {
                    card: eldrazi_id.into(),
                    ability: Some(format!("{eldrazi_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        // Fail closed when no attack trigger context exists.
        assert!(ordered_apnap_seats(&state, &catalog, &entry, &annihilator_1).is_err());

        // With a live attack declaration, both Annihilator 1 and 2 resolve the
        // defending player only.
        state.begin_player_turn(attacker_seat).unwrap();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            attacker_seat,
            &[AttackAssignment {
                attacker,
                defender: defender_seat,
                permanent: None,
            }],
        )
        .unwrap();
        let declaration = combat::attack_scope_receipt(&state).unwrap();
        entry.trigger_context = TriggerContext::Attack {
            declaration,
            member: 0,
            attacker,
            recipient: AttackRecipient::Player(defender_seat),
        };
        assert_eq!(
            ordered_apnap_seats(&state, &catalog, &entry, &annihilator_1).unwrap(),
            vec![defender_seat]
        );
        assert_eq!(
            ordered_apnap_seats(&state, &catalog, &entry, &annihilator_2).unwrap(),
            vec![defender_seat]
        );
        assert_eq!(
            apnap_bounds(&annihilator_1, 1, 3),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
        assert_eq!(
            apnap_bounds(&annihilator_2, 2, 3),
            ChoiceBounds {
                minimum: 2,
                maximum: 2,
                ordered: false,
            }
        );
    }

    #[test]
    fn fixed_library_search_rule_gates_scope_needs_choice_and_validate() {
        use super::super::static_permissions::{
            LibrarySearchPlayerScope, LibrarySearchRuleMode, StaticActionPermission,
        };
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let tutor_id = "20000000-0000-0000-0000-000000000041";
        let orb_id = "20000000-0000-0000-0000-000000000042";
        let ashiok_id = "20000000-0000-0000-0000-000000000043";
        let mindcensor_id = "20000000-0000-0000-0000-000000000044";
        let card_id = "20000000-0000-0000-0000-000000000045";

        let search_op = Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter::default(),
                    max_count: 1,
                    destination: LibrarySearchDestination::Hand,
                    reveal: false,
                    max_count_expr: None,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        };
        let make_perm_card = |id: &str, name: &str, permission: StaticActionPermission| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: vec![CardType::Artifact],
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
                    generic: 3,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![
                    AbilityDefinition {
                        id: format!("{id}:spell"),
                        kind: AbilityKind::Spell,
                        targets: vec![],
                        instructions: vec![],
                        costs: None,
                        modes: vec![],
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: vec![],
                    },
                    AbilityDefinition {
                        id: format!("{id}:perm"),
                        kind: AbilityKind::StaticActionPermission { permission },
                        targets: vec![],
                        instructions: vec![],
                        costs: None,
                        modes: vec![],
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: vec![],
                    },
                ],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let tutor_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: tutor_id.into(),
            name: "Tutor".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{tutor_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![search_op],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
        let filler_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: card_id.into(),
            name: "Filler".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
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
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
        let orb_def = make_perm_card(
            orb_id,
            "Mindlock Orb",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Prohibit,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: None,
            },
        );
        let ashiok_def = make_perm_card(
            ashiok_id,
            "Ashiok, Dream Render",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::ProhibitControllerEffect,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: None,
            },
        );
        let mindcensor_def = make_perm_card(
            mindcensor_id,
            "Aven Mindcensor",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: Some(4),
            },
        );
        let mut capped = tutor_def.clone();
        capped.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature], ..Default::default()
                    },
                    max_count: u16::MAX, max_count_expr: Some(AmountExpr::Fixed(2)),
                    destination: LibrarySearchDestination::Hand,
                    reveal: true, ordered: false, exile_free_cast_this_turn: false,
                },
            },
        }];
        let capped_catalog = fixture_catalog_v6_with_tokens(
            vec![capped, orb_def.clone(), ashiok_def.clone(), mindcensor_def.clone(), filler_def.clone()],
            vec![],
        ).unwrap();
        let catalog = fixture_catalog_v6_with_tokens(
            vec![tutor_def, orb_def, ashiok_def, mindcensor_def, filler_def],
            vec![],
        )
        .unwrap();
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let make_entry = |controller| StackEntry {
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
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: tutor_id.into(),
                    ability: Some(format!("{tutor_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let library_cards = |owner: SeatId, count: usize| {
            (0..count)
                .map(|_| FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                })
                .collect::<Vec<_>>()
        };

        // Mindlock Orb prohibits even its own controller from searching.
        let mut orb_cards = library_cards(p0, 6);
        orb_cards.push(FixtureCard {
            definition: orb_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let orb_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-orb".into(),
                seed: 1,
                first_player: p0,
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
                cards: orb_cards,
            },
        )
        .unwrap();
        let orb_entry = make_entry(p0);
        let orb_choice =
            PrivateChoice::begin(&orb_state, &catalog, &orb_entry, InstructionPath::flat(0).unwrap())
                .unwrap();
        assert_eq!(
            orb_choice.domain.scope(),
            PrivateZoneScope::LibraryTop { requested: 0 }
        );
        assert!(orb_choice.domain.subjects().is_empty());
        assert!(!orb_choice.needs_choice(&orb_state, &catalog, &orb_entry).unwrap());
        orb_choice.validate(&orb_state, &catalog, &orb_entry).unwrap();
        let mut prohibited = orb_state;
        let capped_choice = PrivateChoice::begin(
            &prohibited, &capped_catalog, &orb_entry, InstructionPath::flat(0).unwrap(),
        ).unwrap();
        assert!(capped_choice.domain.subjects().is_empty());
        assert!(!capped_choice.needs_choice(&prohibited, &capped_catalog, &orb_entry).unwrap());
        let before = crate::game::events::tail(&prohibited);
        capped_choice.commit_prohibited_shuffle(&mut prohibited, &capped_catalog, &orb_entry).unwrap();
        let rows = crate::game::events::events_after(&prohibited, before);
        assert_eq!(rows.iter().filter(|e| matches!(e.kind,
            crate::game::events::EventKind::LibraryShuffled { owner } if owner == p0
        )).count(), 1);
        assert!(rows.iter().any(|e| matches!(e.kind,
            crate::game::events::EventKind::LibraryAction {
                action: crate::game::events::LibraryActionKind::Search {
                    searched: false, moved: 0, shuffled: true
                }, ..
            }
        )));

        // Ashiok allows its controller to search, and prohibits opponents searching due to Ashiok's controller.
        let mut ashiok_cards = library_cards(p0, 6);
        ashiok_cards.extend(library_cards(p1, 6));
        ashiok_cards.push(FixtureCard {
            definition: ashiok_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let ashiok_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-ashiok".into(),
                seed: 2,
                first_player: p0,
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
                cards: ashiok_cards,
            },
        )
        .unwrap();
        let p0_entry = make_entry(p0);
        let p0_choice = PrivateChoice::begin(
            &ashiok_state,
            &catalog,
            &p0_entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap();
        assert_eq!(p0_choice.domain.scope(), PrivateZoneScope::Library);
        assert_eq!(p0_choice.domain.subjects().len(), 6);
        assert!(p0_choice.needs_choice(&ashiok_state, &catalog, &p0_entry).unwrap());

        // Aven Mindcensor restricts opponent's search to top 4 cards of a 6-card library.
        let mut mc_cards = library_cards(p1, 6);
        mc_cards.push(FixtureCard {
            definition: mindcensor_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let mut mc_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-mindcensor".into(),
                seed: 3,
                first_player: p0,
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
                cards: mc_cards,
            },
        )
        .unwrap();
        let p1_entry = make_entry(p1);
        let mc_choice = PrivateChoice::begin(
            &mc_state,
            &catalog,
            &p1_entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap();
        assert_eq!(
            mc_choice.domain.scope(),
            PrivateZoneScope::LibraryTop { requested: 4 }
        );
        assert_eq!(mc_choice.domain.subjects().len(), 4);
        assert!(mc_choice.needs_choice(&mc_state, &catalog, &p1_entry).unwrap());
        mc_choice.expose_look(&mut mc_state, &p1_entry).unwrap();
        mc_choice.validate(&mc_state, &catalog, &p1_entry).unwrap();
    }

    #[test]
    fn wave3_library_selection_variants_execute_and_plan_cleanly() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ObjectPredicate,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        assert!(can_assign_distinct_slots(&[vec![0], vec![1]]));
        assert!(can_assign_distinct_slots(&[vec![0, 1], vec![0]]));
        assert!(!can_assign_distinct_slots(&[vec![0], vec![0]]));

        let pin = "1".repeat(64);
        let make_card = |id: &str, name: &str, types: Vec<CardType>| {
            let abilities = if types.contains(&CardType::Land) {
                vec![AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            };
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: types.clone(),
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: types.contains(&CardType::Creature).then_some(1),
                toughness: types.contains(&CardType::Creature).then_some(1),
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: None,
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let land_id = "20000000-0000-0000-0000-000000000051";
        let creature_id = "20000000-0000-0000-0000-000000000052";
        let ench_id = "20000000-0000-0000-0000-000000000053";
        let var_spell_id = "20000000-0000-0000-0000-000000000054";
        let mut var_spell = make_card(var_spell_id, "Var Spell", vec![CardType::Sorcery]);
        var_spell.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(2),
                minimum: 1,
                maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: Vec::new(),
                selection_policy: VariableSelectionPolicy::FixedAny,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false,
                public_reveal: false,
                selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Chosen,
            },
        }];
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                make_card(land_id, "Land", vec![CardType::Land]),
                make_card(creature_id, "Creature", vec![CardType::Creature]),
                make_card(ench_id, "Enchantment", vec![CardType::Enchantment]),
                var_spell,
            ],
            vec![],
        )
        .unwrap();
        let owner = SeatId(0);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "wave3-lib-selection".into(),
                seed: 9,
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
                        definition: ench_id.into(),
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
                    FixtureCard {
                        definition: land_id.into(),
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
            triggered_damage_shares: Vec::new(),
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 4 })
            .unwrap();
        let subjects = domain.subjects().to_vec();
        assert_eq!(subjects.len(), 4);

        // 1. TopAllMatchingToHandAndRest (Mulch)
        let mulch = LibrarySelection::TopAllMatchingToHandAndRest {
            look_count: 4,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            rest: LibraryRestDestination::Graveyard,
            public_reveal: true,
        };
        assert!(is_executable_library_selection(&mulch));
        let mulch_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(mulch),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let mulch_eligible = mulch_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(mulch_eligible.len(), 2);
        match mulch_choice.plan(mulch_eligible).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 2);
                assert!(chosen.iter().all(|m| m.placement == Placement::Hand && !m.reveal));
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
            }
            other => panic!("unexpected mulch plan: {other:?}"),
        }

        // 2. TopOptionalSlotsToHandAndRest (Benefaction of Rhonas)
        let benefaction = LibrarySelection::TopOptionalSlotsToHandAndRest {
            look_count: 4,
            slot_predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Enchantment],
                    ..ObjectPredicate::default()
                },
            ],
            rest: LibraryRestDestination::Graveyard,
            random_remainder: false,
            public_reveal: true,
            selected_reveal: false,
        };
        assert!(is_executable_library_selection(&benefaction));
        let ben_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(benefaction),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let ben_eligible = ben_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(ben_eligible.len(), 2);
        match ben_choice.plan(ben_eligible).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 2);
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
            }
            other => panic!("unexpected benefaction plan: {other:?}"),
        }

        // 3. TopToHandAndTop (Telling Time)
        let telling = LibrarySelection::TopToHandAndTop {
            look: 4,
            take_hand: 1,
            take_top: 2,
            rest: LibraryRestDestination::Bottom,
        };
        assert!(is_executable_library_selection(&telling));
        let telling_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(telling),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        match telling_choice
            .plan(vec![subjects[0], subjects[1], subjects[2]])
            .unwrap()
        {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 1);
                assert_eq!(chosen[0].object, subjects[0]);
                assert_eq!(keep_top, vec![subjects[1], subjects[2]]);
                assert_eq!(put_bottom, vec![subjects[3]]);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected telling time plan: {other:?}"),
        }

        // 4. TopOptionalGraveyard (Sarinth Steelseeker)
        let steelseeker = LibrarySelection::TopOptionalGraveyard {
            look_count: 4,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            selected_reveal: true,
        };
        assert!(is_executable_library_selection(&steelseeker));
        let steel_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(steelseeker),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let steel_eligible = steel_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(steel_eligible.len(), 2);
        match steel_choice.plan(vec![steel_eligible[0]]).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert_eq!(keep_top.len(), 3);
                assert!(put_bottom.is_empty());
                assert_eq!(
                    put_graveyard,
                    vec![ChosenMove {
                        object: steel_eligible[0],
                        placement: Placement::Graveyard,
                        reveal: true,
                    }]
                );
            }
            other => panic!("unexpected steelseeker plan: {other:?}"),
        }

        // 5. VariableSelection freezes window, preserves private look, and rejects out-of-window / duplicate picks.
        let var_operand = PrivateOperand::VariableSelection {
            look_count: AmountExpr::Fixed(2),
            minimum: 1,
            maximum: LibrarySelectionMax::Fixed(1),
            predicate_groups: Vec::new(),
            selection_policy: VariableSelectionPolicy::FixedAny,
            selected_destination: VariableSelectedDestination::Hand,
            entry_tapped: false,
            public_reveal: false,
            selected_reveal: false,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Chosen,
        };
        let var_domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 2 })
            .unwrap();
        let var_subjects = var_domain.subjects().to_vec();
        assert_eq!(var_subjects.len(), 2);
        let outside = subjects
            .iter()
            .copied()
            .find(|r| !var_subjects.contains(r))
            .expect("card outside top-2 window");
        let var_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: var_operand,
            domain: var_domain,
            resolved_max_count: None,
        };
        assert_eq!(var_choice.actor(), owner);
        assert_eq!(
            var_choice.plan(vec![outside]).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            var_choice
                .plan(vec![var_subjects[0], var_subjects[0]])
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        match var_choice.plan(vec![var_subjects[0]]).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(
                    chosen,
                    vec![ChosenMove {
                        object: var_subjects[0],
                        placement: Placement::Hand,
                        reveal: false,
                    }]
                );
                assert!(keep_top.is_empty());
                assert_eq!(put_bottom, vec![var_subjects[1]]);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected variable selection plan: {other:?}"),
        }
        let empty_bounds = var_choice.operand.bounds(0);
        assert_eq!((empty_bounds.minimum, empty_bounds.maximum), (0, 0));

        // 5b. Strict hidden-info: opponent cannot inspect looked variable library prefix.
        let mut var_entry = entry.clone();
        var_entry.object.program = ProgramRef {
            card: var_spell_id.into(),
            ability: Some(format!("{var_spell_id}:spell")),
        };
        assert_eq!(
            var_choice
                .authorized_inspection(&state, &catalog, &var_entry, SeatId(1))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            var_choice
                .authorized_inspection(&state, &catalog, &var_entry, owner)
                .unwrap(),
            var_subjects
        );

        // 5c. Zero-match filtered window preserves deterministic bottom order for all looked cards.
        let filtered_var = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::VariableSelection {
                look_count: AmountExpr::Fixed(2),
                minimum: 1,
                maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatching,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false,
                public_reveal: true,
                selected_reveal: true,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Chosen,
            },
            domain: var_choice.domain.clone(),
            resolved_max_count: None,
        };
        assert!(filtered_var.has_nonempty_variable_window());
        match filtered_var.plan(Vec::new()).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert!(keep_top.is_empty());
                assert_eq!(put_bottom, var_subjects);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected zero-match variable plan: {other:?}"),
        }

        // 5d. Empty library returns empty inspected domain and does not claim a nonempty window.
        let empty_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "wave7-empty-lib-selection".into(),
                seed: 9,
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
                cards: Vec::new(),
            },
        )
        .unwrap();
        let empty_domain = empty_state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 3 })
            .unwrap();
        assert!(empty_domain.subjects().is_empty());
        let empty_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: filtered_var.operand.clone(),
            domain: empty_domain,
            resolved_max_count: None,
        };
        assert!(!empty_choice.has_nonempty_variable_window());
    }

    #[test]
    fn apnap_fraction_of_subject_rounds_per_seat_and_skips_zero() {
        use crate::game::artifacts::quantity::RoundingMode;
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let spell_id = "00000000-0000-0000-0000-000000000a01";
        let creature_id = "00000000-0000-0000-0000-000000000a02";
        let selection_down = ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: Some(AmountExpr::FractionOfSubject {
                divisor: 2,
                rounding: RoundingMode::Down,
            }),
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Sacrifice,
        };
        let selection_up = ApnapSelection {
            count_expr: Some(AmountExpr::FractionOfSubject {
                divisor: 2,
                rounding: RoundingMode::Up,
            }),
            ..selection_down.clone()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: spell_id.into(),
            name: "Half Sac".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::ChooseCardsApnap {
                    selection: selection_down.clone(),
                }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: creature_id.into(),
            name: "Bear".into(),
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
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{creature_id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![spell_def, creature_def], vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-apnap-fraction".into(),
                seed: 17,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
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
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        for (eligible_len, expected_up, expected_down) in [
            (0usize, 0usize, 0usize),
            (1, 1, 0),
            (2, 1, 1),
            (3, 2, 1),
            (4, 2, 2),
            (5, 3, 2),
        ] {
            assert_eq!(
                resolve_apnap_count_for(&state, &catalog, &entry, &selection_up, eligible_len)
                    .unwrap(),
                expected_up
            );
            assert_eq!(
                resolve_apnap_count_for(&state, &catalog, &entry, &selection_down, eligible_len)
                    .unwrap(),
                expected_down
            );
        }

        // Alice has 1 creature (rounds down to 0 -> skipped); Bob has 3 (rounds down to 1).
        match ApnapChoice::begin(&state, &catalog, &entry, InstructionPath::flat(0).unwrap())
            .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => {
                assert_eq!(choice.actor(), SeatId(1));
                let slot = choice.slot(&state, &catalog, &entry).unwrap();
                assert_eq!(slot.min, 1);
                assert_eq!(slot.max, 1);
                assert_eq!(slot.options.len(), 3);
            }
            _ => panic!("expected Bob to be prompted after Alice is skipped"),
        }
    }

    #[test]
    fn apnap_alternative_discard_offers_separate_qualifying_and_fallback_slots() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "2".repeat(64);
        let spell_id = "00000000-0000-0000-0000-000000000b01";
        let basic_land_id = "00000000-0000-0000-0000-000000000b02";
        let nonbasic_id = "00000000-0000-0000-0000-000000000b03";
        let selection = ApnapSelection {
            players: RecipientRef::Controller,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: Some(AlternativeDiscardSpec {
                fallback_count: 2,
                qualifying_queries: vec![ObjectPredicate {
                    zones: vec![Zone::Hand],
                    supertypes_all: vec!["basic".into()],
                    types_any: vec![CardType::Land],
                    token: Some(false),
                    ..ObjectPredicate::default()
                }],
            }),
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };
        let make_def = |id: &str, name: &str, card_types: Vec<CardType>, basic: bool| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types,
                legendary: false,
                basic,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: None,
                aura_enchant: None,
                abilities: vec![],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let mut spell_def = make_def(spell_id, "Thirst Test", vec![CardType::Instant], false);
        spell_def.colors = vec![ManaColor::Blue];
        spell_def.color_identity = vec![ManaColor::Blue];
        spell_def.mana_cost = Some(ManaCost {
            generic: 2,
            colored: [0; 6],
        });
        spell_def.abilities = vec![AbilityDefinition {
            id: format!("{spell_id}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![Operation::ChooseCardsApnap {
                selection: selection.clone(),
            }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }];
        let make_land = |id: &str, name: &str, basic: bool, output: ManaColor| {
            let mut land = make_def(id, name, vec![CardType::Land], basic);
            if output != ManaColor::Colorless {
                land.color_identity.push(output);
            }
            land.abilities.push(crate::game::artifacts::fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec::from_v1(output),
                },
                vec![],
                vec![],
            ));
            land
        };
        let mut basic_def = make_land(basic_land_id, "Island", true, ManaColor::Blue);
        basic_def.subtypes.push("island".into());
        let nonbasic_def = make_land(nonbasic_id, "Reliquary Tower", false, ManaColor::Colorless);
        let catalog =
            fixture_catalog_v6_with_tokens(vec![spell_def, basic_def, nonbasic_def], vec![])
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
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-alt-discard".into(),
                seed: 23,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: basic_land_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let choice = match ApnapChoice::begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => choice,
            _ => panic!("expected Alice to be prompted for alternative discard"),
        };
        let slots = choice.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(slots.len(), 2);
        assert_eq!(slots[0].id, replies::ALTERNATIVE_DISCARD_QUALIFYING);
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 1);
        assert_eq!(slots[0].options.len(), 1);
        assert_eq!(slots[1].id, replies::SELECTION_CARDS);
        assert_eq!(slots[1].min, 0);
        assert_eq!(slots[1].max, 2);
        assert_eq!(slots[1].options.len(), 3);
        let prompt = choice.prompt(&state, &catalog, &entry, SeatId(0)).unwrap();
        assert_eq!(prompt.count, 2);
        assert_eq!(prompt.observed.len(), 3);
        // Without a qualifying basic land, only the 2-card fallback slot is offered.
        let no_qual_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-alt-discard-fallback".into(),
                seed: 24,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let fallback_choice = match ApnapChoice::begin(
            &no_qual_state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => choice,
            _ => panic!("expected Alice to be prompted for fallback discard"),
        };
        let fallback_slots = fallback_choice
            .slots(&no_qual_state, &catalog, &entry)
            .unwrap();
        assert_eq!(fallback_slots.len(), 1);
        assert_eq!(fallback_slots[0].id, replies::SELECTION_CARDS);
        assert_eq!(fallback_slots[0].min, 2);
        assert_eq!(fallback_slots[0].max, 2);
    }
}
